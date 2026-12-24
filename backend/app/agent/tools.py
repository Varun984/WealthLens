"""The tools the model can call. Each one wraps the same function the dashboard uses."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from pydantic import Field

from app.agent.model import ToolSpec
from app.agent.numbers import Json
from app.agent.rebalance import rebalance_tool
from app.agent.switch import fund_switch_tool
from app.compliance.audit import AuditLog
from app.compliance.profile import Profile
from app.core.models import Frozen, Portfolio, ToolResult
from app.costs.tool import MAX_YEARS, costs_tool
from app.market.cache import MarketCache
from app.optimise.tool import Method, optimise_tool
from app.risk.tool import allocation_tool, market_risk_tool, overlap_tool
from app.signals.tool import SignalsReport

# For the dashboard and the planner only. In an answer they would cost tokens and add nothing.
_CHART_ONLY = {"curve", "model", "lots"}


@dataclass(frozen=True)
class Context:
    portfolio: Portfolio
    cache: MarketCache
    log: AuditLog
    signals: Callable[[], ToolResult[SignalsReport]]


class NoInput(Frozen):
    pass


class RebalanceInput(Frozen):
    method: Method
    profile: Profile


class SwitchInput(Frozen):
    profile: Profile
    years: Annotated[int, Field(ge=1, le=MAX_YEARS)]


@dataclass(frozen=True)
class AgentTool:
    description: str
    input_model: type[Frozen]
    run: Callable[[Context, Any], ToolResult[Any]]


TOOLS: dict[str, AgentTool] = {
    "get_portfolio": AgentTool(
        "Every holding: owner, name, asset class, units and value, with the total value.",
        NoInput,
        lambda c, _: ToolResult[Portfolio](
            tool="ingest.portfolio",
            data=c.portfolio,
            sources=c.portfolio.sources,
            warnings=c.portfolio.warnings,
        ),
    ),
    "get_allocation": AgentTool(
        "Split by asset class and owner, largest holdings, concentration (HHI), and the sectors"
        " inside Indian equity after looking through funds.",
        NoInput,
        lambda c, _: allocation_tool(c.portfolio, c.cache),
    ),
    "get_market_risk": AgentTool(
        "Annual volatility, one-day 95% VaR and CVaR, and the largest past fall.",
        NoInput,
        lambda c, _: market_risk_tool(c.portfolio, c.cache),
    ),
    "get_fund_overlap": AgentTool(
        "How much each pair of equity funds invests in the same companies.",
        NoInput,
        lambda c, _: overlap_tool(c.portfolio, c.cache),
    ),
    "get_fund_costs": AgentTool(
        "Commission paid each year on regular mutual fund plans, fund by fund in rupees, and how"
        " much money is in the same shares through two funds. For any question about fees,"
        " commission, costs or regular and direct plans.",
        NoInput,
        lambda c, _: costs_tool(c.portfolio, c.cache),
    ),
    "propose_fund_switch": AgentTool(
        "Compare keeping regular plans with ways of switching to direct plans, after exit load"
        " and capital gains tax, check it against the risk profile and record it in the audit"
        " log. Needs a profile and the number of years (1 to 20) the money stays invested; ask"
        " the user when either is missing.",
        SwitchInput,
        lambda c, i: fund_switch_tool(c.portfolio, c.cache, c.log, i.profile, i.years),
    ),
    "get_signals": AgentTool(
        "Current momentum, valuation and market regime readings, each with its backtest against"
        " a benchmark.",
        NoInput,
        lambda c, _: c.signals(),
    ),
    "compare_optimisers": AgentTool(
        "Backtest of the mean-variance allocator against equal weights, and the"
        " weights each would hold now. For how well each method works. It does not check"
        " suitability, so use propose_rebalance for anything about what to change.",
        NoInput,
        lambda c, _: optimise_tool(c.portfolio, c.cache),
    ),
    "propose_rebalance": AgentTool(
        "Build a simulated order list for the family's direct stocks, check it against their"
        " risk profile and record it in the audit log. Needs a method and a profile; ask the"
        " user when either is missing.",
        RebalanceInput,
        lambda c, i: rebalance_tool(c.portfolio, c.cache, c.log, i.method, i.profile),
    ),
}


def _schema(model: type[Frozen]) -> dict[str, Any]:
    """The input schema with enum references written out, which every provider accepts."""
    schema = model.model_json_schema()
    shared = schema.get("$defs", {})
    properties = {}
    for name, field in schema.get("properties", {}).items():
        target = shared[field["$ref"].rsplit("/", 1)[-1]] if "$ref" in field else field
        properties[name] = {k: v for k, v in target.items() if k in ("type", "enum")}
    return {
        "type": "object",
        "properties": properties,
        "required": schema.get("required", []),
        "additionalProperties": False,
    }


def tool_specs() -> list[ToolSpec]:
    return [ToolSpec(n, t.description, _schema(t.input_model)) for n, t in TOOLS.items()]


def without_charts(value: Json) -> Json:
    if isinstance(value, dict):
        return {k: without_charts(v) for k, v in value.items() if k not in _CHART_ONLY}
    if isinstance(value, list):
        return [without_charts(v) for v in value]
    return value


def run_tool(name: str, arguments: object, context: Context) -> dict[str, Json]:
    """Validate the input, run the tool and return its JSON envelope."""
    tool = TOOLS[name]
    result = tool.run(context, tool.input_model.model_validate(arguments))
    trimmed = without_charts(result.model_dump(mode="json"))
    assert isinstance(trimmed, dict)
    return trimmed
