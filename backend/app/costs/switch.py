"""What it costs to move from regular to direct plans, and what is left after tax in the end.

Four choices are compared over the same years and with the same growth: keep the regular plans,
switch everything today, switch today only the funds where it pays, or switch in steps that stay
inside the yearly tax exemption. All units are sold at the end, so a tax that was only delayed is
still counted.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from itertools import combinations

from app.costs.tax import EXEMPTION, Gains, classify, held_beyond, tax_due, tax_year
from app.market.cache import ExitLoad

# Securities transaction tax on redeeming equity fund units, and stamp duty on buying any units.
# Both from Taxmann's guide to mutual fund taxation, law as of 16 November 2026.
STT = 0.00001
STAMP_DUTY = 0.00005
NO_GAINS = Gains()


class Strategy(StrEnum):
    KEEP = "keep"
    NOW = "switch_now"
    SELECTED = "switch_selected"
    STAGED = "switch_in_steps"


@dataclass(frozen=True)
class Fund:
    equity: bool
    commission: float  # a year, as a fraction of the value
    growth: float  # a year, in the direct plan
    loads: tuple[ExitLoad, ...]


@dataclass(frozen=True)
class UnitLot:
    fund: str
    bought: date
    cost: float
    value: float
    direct: bool = False


@dataclass(frozen=True)
class Sale:
    """One fund's share of a step."""

    fund: str
    sold: float
    share: float  # of the regular units held just before
    reinvested: float


@dataclass(frozen=True)
class Step:
    day: date
    exit_load: float
    levies: float
    tax: float
    sales: tuple[Sale, ...]

    @property
    def sold(self) -> float:
        return sum(s.sold for s in self.sales)

    @property
    def reinvested(self) -> float:
        return sum(s.reinvested for s in self.sales)


@dataclass(frozen=True)
class Outcome:
    steps: list[Step]
    final: float  # after every charge and tax


def exit_load(
    loads: Sequence[ExitLoad], bought: date, sold: date, value: float, *, plan_switch: bool
) -> float:
    rules = [r for r in loads if r.start <= bought]
    if not rules:
        return 0.0
    rule = rules[-1]
    if held_beyond(bought, sold, rule.months) or (plan_switch and not rule.on_plan_switch):
        return 0.0
    return value * (1 - rule.free_share) * rule.rate


def _grow(lots: list[UnitLot], funds: Mapping[str, Fund], days: int) -> list[UnitLot]:
    years = days / 365.25
    grown = []
    for lot in lots:
        fund = funds[lot.fund]
        factor = (1 + fund.growth) ** years
        if not lot.direct:
            factor /= (1 + fund.commission) ** years
        grown.append(replace(lot, value=lot.value * factor))
    return grown


def charges(lot: UnitLot, fund: Fund, day: date, *, plan_switch: bool) -> tuple[float, float]:
    load = exit_load(fund.loads, lot.bought, day, lot.value, plan_switch=plan_switch)
    return load, lot.value * STT if fund.equity else 0.0


def gain_on(lot: UnitLot, fund: Fund, day: date, charges: float) -> Gains:
    return classify(fund.equity, lot.bought, day, lot.value - charges - lot.cost)


def _tax_free(
    lots: list[UnitLot], funds: Mapping[str, Fund], day: date, room: float
) -> list[float]:
    """The share of each lot to sell now without tax or load, dearest commission first.

    Units leave a folio in the order they were bought, so a fund stops at its first unsuitable lot.
    """
    shares = [0.0] * len(lots)
    names = {lot.fund for lot in lots if not lot.direct and funds[lot.fund].equity}
    for name in sorted(names, key=lambda n: (-funds[n].commission, n)):
        fund = funds[name]
        for i, lot in enumerate(lots):
            if lot.fund != name or lot.direct:
                continue
            load, stt = charges(lot, fund, day, plan_switch=True)
            if load or not held_beyond(lot.bought, day, 12):
                break
            gain = gain_on(lot, fund, day, stt).equity_long
            shares[i] = 1.0 if gain <= room else room / gain
            room -= max(gain, 0.0) * shares[i]
            if shares[i] < 1:
                return shares
    return shares


def simulate(
    lots: Sequence[UnitLot],
    funds: Mapping[str, Fund],
    strategy: Strategy,
    start: date,
    years: int,
    slab_rate: float,
    only: Collection[str] | None = None,
    already: Gains = NO_GAINS,
) -> Outcome:
    """Follow one person's lots, given oldest first, until ``years`` after ``start``.

    ``only`` names the funds to switch; None means all of them. ``already`` holds gains taken
    earlier in the same tax year, which have used up some of the exemption.
    """
    end = date(start.year + years, start.month, min(start.day, 28))
    decisions = [start]
    if strategy is Strategy.STAGED:
        april = date(tax_year(start) + 1, 4, 1)
        decisions += [d for n in range(years + 1) if (d := date(april.year + n, 4, 1)) < end]
    held, today = list(lots), start
    by_year: dict[int, Gains] = {tax_year(start): already}
    steps: list[Step] = []

    def tax_on(gains: Gains, day: date) -> float:
        """The extra tax these gains add to what the year already owes."""
        before = by_year.get(tax_year(day), Gains())
        by_year[tax_year(day)] = before + gains
        return tax_due(before + gains, slab_rate) - tax_due(before, slab_rate)

    for day in decisions if strategy is not Strategy.KEEP else []:
        held, today = _grow(held, funds, (day - today).days), day
        if strategy is not Strategy.STAGED:
            chosen = funds if only is None else only
            shares = [float(lot.fund in chosen and not lot.direct) for lot in held]
        else:
            used = by_year.get(tax_year(day), Gains()).equity_long
            shares = _tax_free(held, funds, day, max(EXEMPTION - used, 0.0))
        if not any(shares):
            continue
        gains = Gains()
        load = levies = 0.0
        sold: dict[str, float] = {}
        net: dict[str, float] = {}
        before: dict[str, float] = {}
        kept: list[UnitLot] = []
        for lot, share in zip(held, shares, strict=True):
            if not lot.direct:
                before[lot.fund] = before.get(lot.fund, 0.0) + lot.value
            if share:
                part = replace(lot, value=lot.value * share, cost=lot.cost * share)
                lot_load, stt = charges(part, funds[lot.fund], day, plan_switch=True)
                gains += gain_on(part, funds[lot.fund], day, lot_load + stt)
                load, levies = load + lot_load, levies + stt
                sold[lot.fund] = sold.get(lot.fund, 0.0) + part.value
                net[lot.fund] = net.get(lot.fund, 0.0) + part.value - lot_load - stt
            if share < 1:
                kept.append(
                    replace(lot, value=lot.value * (1 - share), cost=lot.cost * (1 - share))
                )
        tax = max(tax_on(gains, day), 0.0)
        total = sum(net.values())
        sales = []
        for name, amount in net.items():
            # The tax is set aside from the proceeds, so every choice is judged on the same money.
            invested = (amount - tax * amount / total) * (1 - STAMP_DUTY)
            levies += (amount - tax * amount / total) * STAMP_DUTY
            kept.append(UnitLot(fund=name, bought=day, cost=invested, value=invested, direct=True))
            sales.append(Sale(name, sold[name], sold[name] / before[name], invested))
        held = kept
        steps.append(Step(day, load, levies, tax, tuple(sales)))

    held = _grow(held, funds, (end - today).days)
    gains, received = Gains(), 0.0
    for lot in held:
        lot_load, stt = charges(lot, funds[lot.fund], end, plan_switch=False)
        gains += gain_on(lot, funds[lot.fund], end, lot_load + stt)
        received += lot.value - lot_load - stt
    return Outcome(steps, received - tax_on(gains, end))


def best_funds_to_switch(
    lots: Sequence[UnitLot],
    funds: Mapping[str, Fund],
    start: date,
    years: int,
    slab_rate: float,
    already: Gains = NO_GAINS,
) -> tuple[str, ...]:
    """The set of funds that leaves the most money at the end, trying every set.

    The funds can't be judged one at a time, because they share one tax exemption.
    """
    names = sorted({lot.fund for lot in lots})
    sets = [c for n in range(len(names) + 1) for c in combinations(names, n)]
    return max(
        sets,
        key=lambda only: (
            simulate(lots, funds, Strategy.SELECTED, start, years, slab_rate, only, already).final
        ),
    )
