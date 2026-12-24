"""The fund switch from start to finish: the plan, the suitability check and the audit entry."""

from app.agent.rebalance import EQUITY
from app.compliance.audit import AuditLog
from app.compliance.profile import Profile
from app.compliance.rules import Exposure, Suitability, check_suitability
from app.core.models import Frozen, Portfolio, Source, ToolResult
from app.costs.tool import SwitchPlan, SwitchStep, switch_tool
from app.market.cache import MarketCache

WORSE = 0.001


class SwitchProposal(Frozen):
    plan: SwitchPlan | None  # None when the proposal is blocked
    suitability: Suitability
    audit_id: int


def _exposure(portfolio: Portfolio, cache: MarketCache, step: SwitchStep | None) -> Exposure:
    """Shares of the portfolio by value, after ``step`` when one is given."""
    known, total = cache.instruments(), float(portfolio.total_value)
    equity = float(sum(h.value for h in portfolio.holdings if h.asset_class in EQUITY))
    for move in step.moves if step else []:
        spent = move.sold - move.reinvested
        total -= spent
        if known[move.from_isin].asset_class in EQUITY:
            equity -= spent
    stocks: dict[str, float] = {}
    for h in portfolio.holdings:
        if h.isin in known and known[h.isin].kind == "stock":
            stocks[h.name] = stocks.get(h.name, 0.0) + float(h.value)
    return Exposure(equity=equity / total, stocks={n: v / total for n, v in stocks.items()})


def fund_switch_tool(
    portfolio: Portfolio, cache: MarketCache, log: AuditLog, profile: Profile, years: int
) -> ToolResult[SwitchProposal]:
    """A switch stays in the same funds, so it is blocked only if it makes a broken limit worse."""
    result = switch_tool(portfolio, cache, years)
    plan = result.data
    before = check_suitability(_exposure(portfolio, cache, None), profile)
    after = check_suitability(
        _exposure(portfolio, cache, plan.steps[0] if plan.steps else None), profile
    )
    worse = any(
        not new.passed and new.actual > old.actual + WORSE
        for old, new in zip(before.rules, after.rules, strict=True)
    )
    entry = log.append(
        portfolio.id,
        "switch_blocked" if worse else "switch_proposed",
        {
            "profile": profile,
            "years": years,
            "market_data": cache.version()[:12],
            "assumptions": plan.assumptions.model_dump(),
            "best": plan.best,
            "reasons": [
                *(f"{o.label}: {o.gain_over_keeping:+,.0f} rupees" for o in plan.options[1:]),
                *(r.reason for r in after.rules),
            ],
            "steps": [s.model_dump(mode="json") for s in plan.steps],
        },
    )
    already = [] if after.suitable or worse else [
        f"The portfolio is already outside the {profile} limits. Switching plans doesn't change"
        " what it is invested in, so it neither causes nor fixes that."
    ]  # fmt: skip
    return ToolResult[SwitchProposal](
        tool="agent.fund_switch",
        data=SwitchProposal(plan=None if worse else plan, suitability=after, audit_id=entry.id),
        sources=[
            *result.sources,
            Source(id="audit_log", ref=f"audit entry {entry.id}", as_of=entry.at.date()),
        ],
        warnings=[
            *already,
            "The suitability limits are assumptions made for this demo, not regulation.",
            *result.warnings,
        ],
    )
