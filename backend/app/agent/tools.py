"""The tools the model can call. Each one wraps the same function the dashboard uses."""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from typing import Annotated, Any

from pydantic import Field

from app.agent.limits import limits_tool
from app.agent.model import ToolSpec
from app.agent.numbers import Json
from app.agent.rebalance import rebalance_tool
from app.agent.redirect import sip_redirect_tool
from app.agent.switch import fund_switch_tool
from app.compliance.audit import AuditLog
from app.compliance.profile import Profile
from app.core.models import Frozen, Portfolio, ToolResult
from app.costs.tax import Gains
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
    # Gains each owner has already taken this tax year, and tools that can't be used here.
    taken: Mapping[str, Gains] = field(default_factory=dict)
    unavailable: frozenset[str] = frozenset()


class NoInput(Frozen):
    pass


class RebalanceInput(Frozen):
    method: Method
    profile: Profile


class ProfileInput(Frozen):
    profile: Profile


class YearsInput(Frozen):
    years: Annotated[int, Field(ge=1, le=MAX_YEARS)]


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
        lambda c, i: fund_switch_tool(c.portfolio, c.cache, c.log, i.profile, i.years, c.taken),
    ),
    "propose_sip_redirect": AgentTool(
        "Send future monthly instalments (SIPs) from regular plans to the direct plans of the"
        " same funds, and record it in the audit log. Nothing is sold, so there is no tax. Needs"
        " the number of years the money stays invested; ask the user when it is missing.",
        YearsInput,
        lambda c, i: sip_redirect_tool(c.portfolio, c.cache, c.log, i.years),
    ),
    "check_limits": AgentTool(
        "Check the portfolio as it stands today against the limits of a risk profile: total"
        " equity and the largest single stock. Needs a profile; ask the user when it is missing.",
        ProfileInput,
        lambda c, i: limits_tool(c.portfolio, c.cache, i.profile),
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
    for name, entry in schema.get("properties", {}).items():
        target = shared[entry["$ref"].rsplit("/", 1)[-1]] if "$ref" in entry else entry
        properties[name] = {k: v for k, v in target.items() if k in ("type", "enum")}
    return {
        "type": "object",
        "properties": properties,
        "required": schema.get("required", []),
        "additionalProperties": False,
    }


def tool_specs(names: Collection[str] | None = None) -> list[ToolSpec]:
    """All tools, or only the named ones."""
    return [
        ToolSpec(n, t.description, _schema(t.input_model))
        for n, t in TOOLS.items()
        if names is None or n in names
    ]


def without_charts(value: Json) -> Json:
    if isinstance(value, dict):
        return {k: without_charts(v) for k, v in value.items() if k not in _CHART_ONLY}
    if isinstance(value, list):
        return [without_charts(v) for v in value]
    return value


def for_model(result: Mapping[str, Json]) -> dict[str, Json]:
    """A tool result without its audit entry number, which the app tracks and a model needs not."""
    data, sources = result["data"], result["sources"]
    shown = dict(result)
    if isinstance(data, dict):
        shown["data"] = {k: v for k, v in data.items() if k != "audit_id"}
    if isinstance(sources, list):
        shown["sources"] = [s for s in sources if isinstance(s, dict) and s["id"] != "audit_log"]
    return shown


def run_tool(name: str, arguments: object, context: Context) -> dict[str, Json]:
    """Validate the input, run the tool and return its JSON envelope."""
    tool = TOOLS[name]
    result = tool.run(context, tool.input_model.model_validate(arguments))
    trimmed = without_charts(result.model_dump(mode="json"))
    assert isinstance(trimmed, dict)
    return trimmed
