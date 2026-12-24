"""The instalment redirect with its audit entry."""

from app.compliance.audit import AuditLog
from app.core.models import Frozen, Portfolio, Source, ToolResult
from app.costs.redirect import RedirectPlan, redirect_tool
from app.market.cache import MarketCache


class RedirectProposal(Frozen):
    plan: RedirectPlan | None  # None when there is nothing to redirect
    audit_id: int | None


def sip_redirect_tool(
    portfolio: Portfolio, cache: MarketCache, log: AuditLog, years: int
) -> ToolResult[RedirectProposal]:
    """Both plans own the same portfolio, so the family's risk stays as it is."""
    result = redirect_tool(portfolio, cache, years)
    plan = result.data
    if plan is None:
        return ToolResult[RedirectProposal](
            tool="agent.redirect",
            data=RedirectProposal(plan=None, audit_id=None),
            sources=result.sources,
            warnings=["No monthly instalment goes into a regular plan"],
        )
    entry = log.append(
        portfolio.id,
        "redirect_proposed",
        {
            "years": years,
            "market_data": cache.version()[:12],
            "reasons": [
                f"{i.from_fund}: {i.monthly:,.0f} rupees a month to the direct plan"
                for i in plan.instalments
            ],
        },
    )
    audit = Source(id="audit_log", ref=f"audit entry {entry.id}", as_of=entry.at.date())
    return ToolResult[RedirectProposal](
        tool="agent.redirect",
        data=RedirectProposal(plan=plan, audit_id=entry.id),
        sources=[*result.sources, audit],
        warnings=result.warnings,
    )
