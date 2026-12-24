"""Send future monthly instalments to the direct plan. Nothing is sold, so there is no tax."""

from app.core.models import Frozen, Portfolio, ToolResult
from app.costs.tool import Assumptions, measured_rate, monthly_sip
from app.market.cache import MarketCache


class Instalment(Frozen):
    owner: str
    from_fund: str
    from_isin: str
    to_fund: str
    to_isin: str
    monthly: float
    commission_rate: float
    gain: float  # at the end, before tax


class RedirectPlan(Frozen):
    years: int
    monthly_total: float
    gain_over_keeping: float  # before tax
    instalments: list[Instalment]


def future_value(monthly: float, growth: float, months: int) -> float:
    """Value after ``months`` equal instalments, each paid at the start of its month."""
    step = (1 + growth) ** (1 / 12)
    return sum(monthly * step ** (months - m) for m in range(months))


def redirect_gain(monthly: float, commission: float, growth: float, years: int) -> float:
    regular = (1 + growth) / (1 + commission) - 1
    months = years * 12
    return future_value(monthly, growth, months) - future_value(monthly, regular, months)


def redirect_tool(
    portfolio: Portfolio, cache: MarketCache, years: int
) -> ToolResult[RedirectPlan | None]:
    """None when no instalment goes into a regular plan that has a known direct twin."""
    assumed, plans, known = Assumptions(), cache.fund_plans(), cache.instruments()
    found = []
    for h in portfolio.holdings:
        monthly = monthly_sip(portfolio, h.owner, h.isin)
        if h.isin not in plans or not monthly:
            continue
        rate = measured_rate(h.isin, cache, h.as_of) or 0.0
        growth = assumed.debt_growth if h.asset_class == "debt" else assumed.equity_growth
        direct = plans[h.isin].direct
        found.append(
            Instalment(
                owner=h.owner,
                from_fund=h.name,
                from_isin=h.isin,
                to_fund=known[direct].name + " (Direct)",
                to_isin=direct,
                monthly=monthly,
                commission_rate=rate,
                gain=round(redirect_gain(monthly, rate, growth, years), 2),
            )
        )
    plan = RedirectPlan(
        years=years,
        monthly_total=sum(i.monthly for i in found),
        gain_over_keeping=round(sum(i.gain for i in found), 2),
        instalments=found,
    )
    return ToolResult[RedirectPlan | None](
        tool="costs.redirect",
        data=plan if found else None,
        sources=[*portfolio.sources, *(cache.source(s) for s in ("navs", "fund_plans"))],
        warnings=[
            f"Assumes direct plans grow {assumed.equity_growth:.0%} a year for equity and"
            f" {assumed.debt_growth:.0%} for debt. The gain is before tax.",
            "Only new instalments move. Units already held stay where they are, so nothing is"
            " sold and no tax or exit load is due now.",
            "Simulation only. No instruction is sent anywhere.",
        ],
    )
