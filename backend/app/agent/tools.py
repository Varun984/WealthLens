"""The tools the model can call. Each one wraps the same function the dashboard uses."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agent.model import ToolSpec
from app.agent.numbers import Json
from app.agent.rebalance import rebalance_tool
from app.compliance.audit import AuditLog
from app.compliance.profile import Profile
from app.core.models import Frozen, Portfolio, ToolResult
from app.market.cache import MarketCache
from app.optimise.tool import Method, optimise_tool
from app.risk.tool import allocation_tool, market_risk_tool, overlap_tool
from app.signals.tool import SignalsReport

# Chart points are for the dashboard. They would cost tokens and add nothing to an answer.
_CHART_ONLY = {"curve", "model"}


@dataclass(frozen=True)
class Context:
    portfolio: Portfolio
    cache: MarketCache
    policies: Path
    log: AuditLog
    signals: Callable[[], ToolResult[SignalsReport]]


class NoInput(Frozen):
    pass


class RebalanceInput(Frozen):
    method: Method
    profile: Profile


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
    "get_signals": AgentTool(
        "Current momentum, valuation and market regime readings, each with its backtest against"
        " a benchmark.",
        NoInput,
        lambda c, _: c.signals(),
    ),
    "compare_optimisers": AgentTool(
        "Backtest of the RA-HRL and mean-variance allocators against equal weights, and the"
        " weights each would hold now. For how well the methods work. It does not check"
        " suitability, so use propose_rebalance for anything about what to change.",
        NoInput,
        lambda c, _: optimise_tool(c.portfolio, c.cache, c.policies),
    ),
    "propose_rebalance": AgentTool(
        "Build a simulated order list for the family's direct stocks, check it against their"
        " risk profile and record it in the audit log. Needs a method and a profile; ask the"
        " user when either is missing.",
        RebalanceInput,
        lambda c, i: rebalance_tool(c.portfolio, c.cache, c.policies, c.log, i.method, i.profile),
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
