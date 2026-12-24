"""The market data and the family as they were known on an earlier day.

Everything the watcher sees passes through here, so a later price, rule or purchase can't reach it.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

import pandas as pd

from app.core.models import AssetClass, Holding, Lot, Portfolio, Source
from app.costs.switch import Fund, UnitLot, charges, gain_on
from app.costs.tax import Gains, tax_due, tax_year
from app.costs.tool import Assumptions, Move
from app.market.cache import FundDisclosure, FundPlan, Instrument, MarketCache

CENT = Decimal("0.01")
SMALLEST = Decimal("0.001")  # fund units are quoted to three decimals


class History(MarketCache):
    """The same cache with every dataset kept in memory. A year's replay reads it many times."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self._kept: dict[object, Any] = {}

    def _keep[T](self, key: object, read: Callable[[], T]) -> T:
        if key not in self._kept:
            self._kept[key] = read()
        kept: T = self._kept[key]
        return kept

    def _entry(self, dataset: str) -> dict[str, str]:
        return self._keep(("entry", dataset), lambda: super(History, self)._entry(dataset))

    def version(self) -> str:
        return self._keep("version", super().version)

    def instruments(self) -> dict[str, Instrument]:
        return self._keep("instruments", super().instruments)

    def sectors(self) -> dict[str, str]:
        return self._keep("sectors", super().sectors)

    def fund_holdings(self) -> dict[str, FundDisclosure]:
        return self._keep("fund_holdings", super().fund_holdings)

    def fund_plans(self) -> dict[str, FundPlan]:
        return self._keep("fund_plans", super().fund_plans)

    def index_valuation(self) -> pd.DataFrame:
        return self._keep("index_valuation", super().index_valuation)

    def _wide(self, dataset: str, key: str, wanted: list[str], field: str) -> pd.DataFrame:
        read = partial(super()._wide, dataset, key, wanted, field)
        return self._keep((dataset, field, *wanted), read)


class AsOfCache(MarketCache):
    """The same cache, blind to anything after ``day``."""

    def __init__(self, full: MarketCache, day: date) -> None:
        super().__init__(full.root)
        self._full = full
        self.day = day

    def version(self) -> str:
        return f"{self._full.version()[:12]} as of {self.day}"

    def source(self, dataset: str) -> Source:
        source = self._full.source(dataset)
        return source.model_copy(update={"as_of": min(source.as_of, self.day)})

    def instruments(self) -> dict[str, Instrument]:
        return self._full.instruments()

    def sectors(self) -> dict[str, str]:
        return self._full.sectors()

    def fund_holdings(self) -> dict[str, FundDisclosure]:
        return {i: f for i, f in self._full.fund_holdings().items() if f.as_of <= self.day}

    def fund_plans(self) -> dict[str, FundPlan]:
        return {
            isin: plan.model_copy(
                update={"loads": tuple(r for r in plan.loads if r.start <= self.day)}
            )
            for isin, plan in self._full.fund_plans().items()
        }

    def index_valuation(self) -> pd.DataFrame:
        return self._full.index_valuation().loc[: pd.Timestamp(self.day)]

    def _wide(self, dataset: str, key: str, wanted: list[str], field: str) -> pd.DataFrame:
        return self._full._wide(dataset, key, wanted, field).loc[: pd.Timestamp(self.day)]


@dataclass(frozen=True)
class Ledger:
    """What the family owns. Approved changes return a new ledger."""

    base: Portfolio  # the statement: owners, names, shares held and every purchase
    lots: tuple[Lot, ...]
    redirected: Mapping[str, str] = field(default_factory=dict)  # regular ISIN to direct ISIN
    taken: Mapping[tuple[str, int], Gains] = field(default_factory=dict)  # by owner and tax year

    @classmethod
    def opening(cls, base: Portfolio, day: date) -> "Ledger":
        return cls(base=base, lots=tuple(x for x in base.lots if x.bought <= day))

    def after_instalments(self, day: date, cache: MarketCache) -> "Ledger":
        """The same rupees go in. A redirected instalment buys units of the direct plan."""
        bought = []
        for x in (x for x in self.base.lots if x.bought == day):
            direct = self.redirected.get(x.isin)
            if direct:
                ratio = price(cache, x.isin) / price(cache, direct)
                units = (x.units * Decimal(ratio)).quantize(SMALLEST)
                x = x.model_copy(update={"isin": direct, "units": units})
            bought.append(x)
        return replace(self, lots=(*self.lots, *bought))

    def portfolio(self, day: date, cache: MarketCache) -> Portfolio:
        known = cache.instruments()
        units: dict[tuple[str, str, str], Decimal] = {}
        for x in self.lots:
            key = (x.owner, x.isin, x.account)
            units[key] = units.get(key, Decimal(0)) + x.units
        with_lots = {(x.owner, x.isin) for x in self.base.lots}
        names = {h.isin: h.name for h in self.base.holdings}
        holdings = [
            _priced(h.model_copy(update={"as_of": day}), cache)
            for h in self.base.holdings
            if (h.owner, h.isin) not in with_lots
        ]
        for (owner, isin, account), held in units.items():
            holdings.append(
                _priced(
                    Holding(
                        isin=isin,
                        name=names.get(isin, known[isin].name + " (Direct)"),
                        asset_class=known[isin].asset_class,
                        units=held,
                        value=Decimal(1),
                        owner=owner,
                        account=account,
                        as_of=day,
                    ),
                    cache,
                )
            )
        return Portfolio(
            id=self.base.id,
            holdings=holdings,
            lots=list(self.lots),
            sources=[s.model_copy(update={"as_of": day}) for s in self.base.sources],
        )

    def taken_in(self, year: int) -> dict[str, Gains]:
        return {owner: g for (owner, y), g in self.taken.items() if y == year}

    def redirect(self, instalments: list[dict[str, str]]) -> "Ledger":
        moved = {i["from_isin"]: i["to_isin"] for i in instalments}
        return replace(self, redirected={**self.redirected, **moved})

    def switch(self, moves: list[Move], day: date, cache: MarketCache) -> "Ledger":
        """Sell the oldest units first and buy the direct plan with what is left after tax."""
        lots, taken = list(self.lots), dict(self.taken)
        for m in moves:
            nav = price(cache, m.from_isin)
            fund = _fund(m.from_isin, cache)
            mine = [x for x in lots if (x.owner, x.isin) == (m.owner, m.from_isin)]
            left = sum((x.units for x in mine), Decimal(0)) * Decimal(m.share)
            for x in sorted(mine, key=lambda x: x.bought):
                sold = min(left, x.units)
                if sold <= 0:
                    break
                left -= sold
                lots.remove(x)
                cost = x.cost * sold / x.units
                if x.units - sold >= SMALLEST:
                    rest = {"units": x.units - sold, "cost": x.cost - cost}
                    lots.append(x.model_copy(update=rest))
                part = UnitLot(x.isin, x.bought, float(cost), float(sold) * nav)
                gains = gain_on(part, fund, day, sum(charges(part, fund, day, plan_switch=True)))
                key = (x.owner, tax_year(day))
                taken[key] = taken.get(key, Gains()) + gains
            lots.append(
                Lot(
                    owner=m.owner,
                    isin=m.to_isin,
                    account=mine[0].account,
                    bought=day,
                    units=Decimal(m.reinvested / price(cache, m.to_isin)).quantize(SMALLEST),
                    cost=Decimal(m.reinvested).quantize(CENT),
                )
            )
        return replace(self, lots=tuple(sorted(lots, key=lambda x: x.bought)), taken=taken)

    def after_tax(self, day: date, cache: MarketCache) -> float:
        """What the funds would bring in if every unit were sold on ``day``."""
        slab = Assumptions().slab_rate
        received, gains = 0.0, dict[str, Gains]()
        for x in self.lots:
            fund = _fund(x.isin, cache)
            lot = UnitLot(x.isin, x.bought, float(x.cost), float(x.units) * price(cache, x.isin))
            cost = sum(charges(lot, fund, day, plan_switch=False))
            received += lot.value - cost
            gains[x.owner] = gains.get(x.owner, Gains()) + gain_on(lot, fund, day, cost)
        for owner, g in gains.items():
            before = self.taken.get((owner, tax_year(day)), Gains())
            received -= tax_due(before + g, slab) - tax_due(before, slab)
        return received


def _fund(isin: str, cache: MarketCache) -> Fund:
    """Exit loads are listed under the regular plan and hold for both plans."""
    plans = cache.fund_plans()
    loads = next((p.loads for p in plans.values() if isin in (p.regular, p.direct)), ())
    equity = cache.instruments()[isin].asset_class is AssetClass.EQUITY
    return Fund(equity=equity, commission=0.0, growth=0.0, loads=loads)


def price(cache: MarketCache, isin: str) -> float:
    """The last price or NAV on or before the cache's day."""
    known = cache.instruments()[isin]
    if known.kind == "fund":
        series = cache.navs([isin])[isin]
    else:
        assert known.symbol is not None
        series = cache.prices([known.symbol])[known.symbol]
    return float(series.dropna().iloc[-1])


def _priced(holding: Holding, cache: MarketCache) -> Holding:
    value = holding.units * Decimal(str(price(cache, holding.isin)))
    return holding.model_copy(update={"value": value.quantize(CENT)})
