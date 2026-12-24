"""How the portfolio measures against a risk profile, today or after a fund switch."""

from app.agent.rebalance import EQUITY
from app.compliance.profile import Profile
from app.compliance.rules import Exposure, Suitability, check_suitability
from app.core.models import Portfolio, ToolResult
from app.costs.tool import SwitchStep
from app.market.cache import MarketCache


def exposure(portfolio: Portfolio, cache: MarketCache, step: SwitchStep | None = None) -> Exposure:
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


def limits_tool(
    portfolio: Portfolio, cache: MarketCache, profile: Profile
) -> ToolResult[Suitability]:
    return ToolResult[Suitability](
        tool="agent.limits",
        data=check_suitability(exposure(portfolio, cache), profile),
        sources=[*portfolio.sources, cache.source("instruments")],
        warnings=["The suitability limits are assumptions made for this demo, not regulation."],
    )
