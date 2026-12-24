"""Agent tools: what the family's funds cost, and how best to stop paying commission."""

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from itertools import combinations

import pandas as pd

from app.core.models import AssetClass, Frozen, Portfolio, Source, ToolResult
from app.costs.findings import commission_rate, duplicated_value
from app.costs.switch import (
    NO_GAINS,
    Fund,
    Outcome,
    Strategy,
    UnitLot,
    best_funds_to_switch,
    simulate,
)
from app.costs.tax import EXEMPTION, Gains, anniversary
from app.market.cache import MarketCache

MAX_YEARS = 20
GRACE = timedelta(days=5)  # an instalment moves to the next working day
SENSITIVITY = (-0.04, 0.0, 0.04)

LABELS = {
    Strategy.KEEP: "Keep the regular plans",
    Strategy.NOW: "Switch every fund today",
    Strategy.SELECTED: "Switch only the funds where it pays",
    Strategy.STAGED: "Switch in tax-free steps each year",
}
TAX_RULES = Source(
    id="tax_rules",
    ref="Income-tax Act, 2025; ICICI Prudential AMC tax snapshot 2026-27; Taxmann guide",
    as_of=date(2026, 11, 16),
)


class FundCost(Frozen):
    name: str
    owner: str
    isin: str
    plan: str  # regular, direct or unknown
    value: float
    commission_rate: float | None  # a year; None when it can't be measured
    commission_inr: float | None
    monthly_sip: float


class Duplicate(Frozen):
    fund_a: str
    fund_b: str
    value: float  # rupees of the same shares held through both
    commission_inr: float  # a year, on that amount, at the lower of the two rates


class CostReport(Frozen):
    commission_inr: float  # a year, on today's value
    commission_rate: float  # of all fund money
    fund_value: float
    monthly_sip_in_regular_plans: float
    funds: list[FundCost]  # dearest first
    duplicates: list[Duplicate]  # largest first


class Assumptions(Frozen):
    equity_growth: float = 0.10  # a year, for direct plans
    debt_growth: float = 0.07
    slab_rate: float = 0.30
    yearly_exemption: float = EXEMPTION


class Move(Frozen):
    owner: str
    from_fund: str
    from_isin: str
    to_fund: str
    to_isin: str
    share: float  # of the regular units then held
    sold: float
    reinvested: float


class SwitchStep(Frozen):
    day: date
    tax: float
    exit_load: float
    levies: float  # securities transaction tax and stamp duty
    moves: list[Move]


class Option(Frozen):
    strategy: Strategy
    label: str
    funds: list[str]
    tax: float  # paid along the way, not at the end
    exit_load: float
    levies: float
    final_value: float  # after selling everything at the end and paying all tax
    gain_over_keeping: float


class Sensitivity(Frozen):
    equity_growth: float
    gain_over_keeping: float


class SwitchPlan(Frozen):
    years: int
    assumptions: Assumptions
    options: list[Option]
    best: Strategy
    break_even_years: int | None  # first full year the best choice is ahead; None if never
    sensitivity: list[Sensitivity]  # the best choice again, with other growth rates
    steps: list[SwitchStep]


def measured_rate(isin: str, cache: MarketCache, on: date) -> float | None:
    """0 for a direct plan, None when the direct twin of a regular plan is not known."""
    known = cache.instruments().get(isin)
    if known is not None and known.plan == "direct":
        return 0.0
    plan = cache.fund_plans().get(isin)
    if plan is None:
        return None
    navs = cache.navs([plan.regular, plan.direct])
    return commission_rate(navs[plan.regular], navs[plan.direct], pd.Timestamp(on))


def _is_fund(isin: str, cache: MarketCache) -> bool:
    known = cache.instruments().get(isin)
    return known.kind == "fund" if known else isin.startswith("INF")


def monthly_sip(portfolio: Portfolio, owner: str, isin: str) -> float:
    """The amount, when the same sum went in during each of the last three months."""
    lots = [x for x in portfolio.lots if (x.owner, x.isin) == (owner, isin)]
    if not lots:
        return 0.0
    # Early in a month this month's instalment is not due yet, so count back from the last one.
    last = pd.Period(max(x.bought for x in lots), "M")
    late = portfolio.as_of > anniversary(max(x.bought for x in lots), 1) + GRACE
    months = [{x.cost for x in lots if pd.Period(x.bought, "M") == last - n} for n in range(3)]
    common = set.intersection(*months)
    return float(max(common)) if common and not late else 0.0


def costs_tool(portfolio: Portfolio, cache: MarketCache) -> ToolResult[CostReport]:
    known = cache.instruments()
    held = [h for h in portfolio.holdings if _is_fund(h.isin, cache)]
    rates = {h.isin: measured_rate(h.isin, cache, h.as_of) for h in held}
    funds = []
    for h in held:
        rate, value = rates[h.isin], float(h.value)
        plan = known[h.isin].plan if h.isin in known else None
        funds.append(
            FundCost(
                name=h.name,
                owner=h.owner,
                isin=h.isin,
                plan=plan or "unknown",
                value=value,
                commission_rate=rate,
                commission_inr=None if rate is None else round(rate * value, 2),
                monthly_sip=monthly_sip(portfolio, h.owner, h.isin),
            )
        )
    disclosed = cache.fund_holdings()
    values: dict[str, float] = {}
    for h in held:
        values[h.isin] = values.get(h.isin, 0.0) + float(h.value)
    duplicates = []
    for a, b in combinations([i for i in values if i in disclosed], 2):
        same = duplicated_value(disclosed[a].weights, values[a], disclosed[b].weights, values[b])
        lower = min(rates[a] or 0.0, rates[b] or 0.0)
        names = {h.isin: h.name for h in held}
        duplicates.append(
            Duplicate(
                fund_a=names[a],
                fund_b=names[b],
                value=round(same, 2),
                commission_inr=round(same * lower, 2),
            )
        )
    total = sum(f.commission_inr or 0.0 for f in funds)
    fund_value = sum(f.value for f in funds)
    unknown = [f.name for f in funds if f.commission_rate is None]
    return ToolResult[CostReport](
        tool="costs.audit",
        data=CostReport(
            commission_inr=round(total, 2),
            commission_rate=total / fund_value if fund_value else 0.0,
            fund_value=fund_value,
            monthly_sip_in_regular_plans=sum(f.monthly_sip for f in funds if f.plan == "regular"),
            funds=sorted(funds, key=lambda f: -(f.commission_inr or 0.0)),
            duplicates=sorted(duplicates, key=lambda d: -d.value),
        ),
        sources=[
            *portfolio.sources,
            *(cache.source(s) for s in ("navs", "fund_plans", "fund_holdings")),
        ],
        warnings=[
            "Commission is measured: it is how much more the direct plan of the same fund grew"
            " over the past year, so it includes any other extra cost of the regular plan.",
            "Management fees, which direct plans also charge, are not included.",
            *(f"The commission in {name} could not be measured" for name in unknown),
        ],
    )


def _outcomes(
    by_owner: dict[str, list[UnitLot]],
    funds: dict[str, Fund],
    strategy: Strategy,
    start: date,
    years: int,
    slab_rate: float,
    chosen: dict[str, tuple[str, ...]],
    taken: dict[str, Gains],
) -> dict[str, Outcome]:
    return {
        owner: simulate(
            lots,
            funds,
            strategy,
            start,
            years,
            slab_rate,
            chosen[owner] if strategy is Strategy.SELECTED else None,
            taken[owner],
        )
        for owner, lots in by_owner.items()
    }


def _ahead_for_good(by_year: list[float]) -> int | None:
    """The first year after which the advantage never goes away again."""
    first = None
    for year, gain in enumerate(by_year, start=1):
        if gain <= 0:
            first = None
        elif first is None:
            first = year
    return first


def _total(outcomes: dict[str, Outcome]) -> float:
    return sum(o.final for o in outcomes.values())


def switch_tool(
    portfolio: Portfolio,
    cache: MarketCache,
    years: int,
    already: Mapping[str, Gains] | None = None,
) -> ToolResult[SwitchPlan]:
    """Compare the ways out of regular plans for this family over ``years``.

    ``already`` holds the gains each owner has taken earlier in this tax year.
    """
    assumed = Assumptions()
    known, plans = cache.instruments(), cache.fund_plans()
    held = [h for h in portfolio.holdings if h.isin in plans]
    start = portfolio.as_of
    funds: dict[str, Fund] = {}
    by_owner: dict[str, list[UnitLot]] = {}
    left_out: list[str] = []
    for h in held:
        lots = [x for x in portfolio.lots if (x.owner, x.isin) == (h.owner, h.isin)]
        # A second folio from a broker file has no purchase dates, so it can't be taxed properly.
        if sum(x.units for x in lots) != h.units:
            left_out.append(h.name)
            continue
        equity = h.asset_class is AssetClass.EQUITY
        funds[h.isin] = Fund(
            equity=equity,
            commission=measured_rate(h.isin, cache, h.as_of) or 0.0,
            growth=assumed.equity_growth if equity else assumed.debt_growth,
            loads=plans[h.isin].loads,
        )
        price = float(h.value / h.units)
        by_owner.setdefault(h.owner, []).extend(
            UnitLot(h.isin, x.bought, float(x.cost), float(x.units) * price)
            for x in sorted(lots, key=lambda x: x.bought)
        )

    slab = assumed.slab_rate
    taken = {owner: (already or {}).get(owner, NO_GAINS) for owner in by_owner}
    chosen = {
        owner: best_funds_to_switch(lots, funds, start, years, slab, taken[owner])
        for owner, lots in by_owner.items()
    }

    def run(strategy: Strategy, horizon: int, given: dict[str, Fund]) -> dict[str, Outcome]:
        return _outcomes(by_owner, given, strategy, start, horizon, slab, chosen, taken)

    results = {s: run(s, years, funds) for s in Strategy}
    keeping = _total(results[Strategy.KEEP])
    options = []
    for strategy, outcomes in results.items():
        steps = [s for o in outcomes.values() for s in o.steps]
        moved = {sale.fund for s in steps for sale in s.sales}
        options.append(
            Option(
                strategy=strategy,
                label=LABELS[strategy],
                funds=sorted(known[i].name for i in moved),
                tax=round(sum(s.tax for s in steps), 2),
                exit_load=round(sum(s.exit_load for s in steps), 2),
                levies=round(sum(s.levies for s in steps), 2),
                final_value=round(_total(outcomes), 2),
                gain_over_keeping=round(_total(outcomes) - keeping, 2),
            )
        )
    best = max(options, key=lambda o: o.gain_over_keeping).strategy

    def advantage(horizon: int, given: dict[str, Fund]) -> float:
        return _total(run(best, horizon, given)) - _total(run(Strategy.KEEP, horizon, given))

    def with_growth(change: float) -> dict[str, Fund]:
        return {
            i: Fund(f.equity, f.commission, f.growth + (change if f.equity else 0.0), f.loads)
            for i, f in funds.items()
        }

    return ToolResult[SwitchPlan](
        tool="costs.switch",
        data=SwitchPlan(
            years=years,
            assumptions=assumed,
            options=options,
            best=best,
            break_even_years=None
            if best is Strategy.KEEP
            else _ahead_for_good([advantage(y, funds) for y in range(1, years + 1)]),
            sensitivity=[
                Sensitivity(
                    equity_growth=round(assumed.equity_growth + change, 4),
                    gain_over_keeping=round(advantage(years, with_growth(change)), 2),
                )
                for change in SENSITIVITY
            ],
            steps=_steps(results[best], cache),
        ),
        sources=[
            *portfolio.sources,
            *(cache.source(s) for s in ("navs", "fund_plans")),
            TAX_RULES,
        ],
        warnings=[
            f"Assumes direct plans grow {assumed.equity_growth:.0%} a year for equity and"
            f" {assumed.debt_growth:.0%} for debt, a {slab:.0%} tax slab, and no other gains"
            " in the family. Surcharge is left out.",
            "Tax rules are those of tax year 2026-27, assumed to stay the same. Check with a tax"
            " adviser before acting.",
            "Simulation only. No order is sent anywhere.",
            *(f"{name} is left out: its purchase dates are not known" for name in left_out),
        ],
    )


def _steps(outcomes: dict[str, Outcome], cache: MarketCache) -> list[SwitchStep]:
    known, plans = cache.instruments(), cache.fund_plans()

    def moves(owner: str, outcome: Outcome, day: date) -> Sequence[Move]:
        return [
            Move(
                owner=owner,
                from_fund=known[sale.fund].name,
                from_isin=sale.fund,
                to_fund=known[plans[sale.fund].direct].name + " (Direct)",
                to_isin=plans[sale.fund].direct,
                share=sale.share,
                sold=round(sale.sold, 2),
                reinvested=round(sale.reinvested, 2),
            )
            for step in outcome.steps
            if step.day == day
            for sale in step.sales
        ]

    days = sorted({s.day for o in outcomes.values() for s in o.steps})
    out = []
    for day in days:
        same_day = [s for o in outcomes.values() for s in o.steps if s.day == day]
        out.append(
            SwitchStep(
                day=day,
                tax=round(sum(s.tax for s in same_day), 2),
                exit_load=round(sum(s.exit_load for s in same_day), 2),
                levies=round(sum(s.levies for s in same_day), 2),
                moves=[m for owner, o in outcomes.items() for m in moves(owner, o, day)],
            )
        )
    return out
