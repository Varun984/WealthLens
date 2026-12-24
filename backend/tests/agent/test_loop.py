"""The loop against a scripted model. Nothing here calls a real API."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

import pytest

from app.agent.loop import (
    MAX_STEPS,
    WITHHELD,
    Answer,
    ToolCall,
    answer_question,
    find_problems,
)
from app.agent.model import Reply, ToolReply, ToolRequest, ToolSpec, Turn
from app.agent.tools import TOOLS, Context, tool_specs
from app.compliance.audit import AuditLog
from app.core.models import Portfolio
from app.market.cache import MarketCache


def _says(text: str) -> Reply:
    return Reply("complete", text, [], 50)


def _calls(*names: str, tokens: int = 50, **arguments: str) -> Reply:
    requests = [ToolRequest(f"call_{i}", n, arguments) for i, n in enumerate(names)]
    return Reply("complete", "", requests, tokens)


class Script:
    """A model and its conversation in one: replays replies and keeps what it was sent."""

    def __init__(self, *replies: Reply) -> None:
        self.replies = list(replies)
        self.asked = 0
        self.history: list[Turn] = []
        self.user: list[str] = []
        self.tools: list[ToolReply] = []

    def start(self, system: str, tools: Sequence[ToolSpec], history: Sequence[Turn]) -> "Script":
        self.history = list(history)
        return self

    def add_user(self, text: str) -> None:
        self.user.append(text)

    def add_tool_replies(self, replies: Sequence[ToolReply]) -> None:
        self.tools.extend(replies)

    def ask(self) -> Reply:
        self.asked += 1
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


@pytest.fixture
def context(demo_portfolio: Portfolio, cache: MarketCache, tmp_path: Path) -> Context:
    def no_signals() -> Any:  # noqa: ANN401
        raise AssertionError("not used here")

    return Context(demo_portfolio, cache, AuditLog(tmp_path / "a.db"), no_signals)


def _run(script: Script, context: Context, history: list[Turn] | None = None) -> Answer:
    return answer_question(script, context, "How risky is this?", history or [])


GOOD = "Prices swing about 12.1% a year, a measure called volatility [1]."


def test_answers_from_a_tool_with_its_citation(context: Context) -> None:
    script = Script(_calls("get_market_risk"), _says(GOOD))
    answer = _run(script, context)
    assert (answer.status, answer.text) == ("answered", GOOD)
    assert [(c.citation, c.name) for c in answer.calls] == [(1, "get_market_risk")]
    assert answer.calls[0].result["sources"]
    assert script.tools[0].request.id == "call_0"
    assert script.tools[0].content["citation"] == 1


def test_an_invented_number_is_sent_back_once_then_fixed(context: Context) -> None:
    script = Script(_calls("get_market_risk"), _says("Volatility is 55.5% [1]."), _says(GOOD))
    assert _run(script, context).text == GOOD
    assert "55.5%" in script.user[-1]


def test_a_second_invented_number_is_withheld(context: Context) -> None:
    script = Script(_calls("get_market_risk"), _says("It is 55.5% [1]."), _says("Then 44.4% [1]."))
    answer = _run(script, context)
    assert (answer.status, answer.text) == ("withheld", WITHHELD)
    assert "44.4%" in answer.problems[0]


def test_trading_advice_without_a_rebalance_is_withheld(context: Context) -> None:
    script = Script(_says("You should sell Infosys and buy gold."))
    answer = _run(script, context)
    assert answer.status == "withheld"
    assert "advice" in answer.problems[0]


@pytest.mark.parametrize(("plan", "allowed"), [({"orders": []}, True), (None, False)])
def test_only_an_approved_rebalance_allows_trade_wording(plan: object, allowed: bool) -> None:
    call = ToolCall(citation=1, name="propose_rebalance", input={}, result={"data": {"plan": plan}})
    assert (find_problems("The family would need to sell some ITC [1].", [call]) == []) is allowed


@pytest.mark.parametrize(
    "text",
    [
        "I can't tell you whether to buy or sell a stock.",
        "I cannot suggest which stock you should buy.",
        "I'm unable to say if you should sell Infosys, but I can run a rebalance.",
    ],
)
def test_declining_to_advise_is_not_mistaken_for_advice(text: str) -> None:
    assert find_problems(text, []) == []


@pytest.mark.parametrize(
    "text",
    [
        "I can't predict prices. You should buy gold.",
        "You should not hold Infosys.",
        "I can't promise a return, but you should buy gold.",
    ],
)
def test_a_refusal_does_not_excuse_advice(text: str) -> None:
    assert find_problems(text, []) != []


def test_missing_and_unknown_citations_are_problems(context: Context) -> None:
    calls = _run(Script(_calls("get_market_risk"), _says(GOOD)), context).calls
    assert find_problems("Volatility is 12.1%.", calls) == ["The answer cites no tool result"]
    assert find_problems("Volatility is 12.1% [3].", calls) == ["[3] does not match a tool result"]


def test_bad_tool_calls_are_reported_to_claude_not_raised(context: Context) -> None:
    script = Script(
        _calls("no_such_tool", "propose_rebalance", method="magic"), _says("I can't do that.")
    )
    answer = _run(script, context)
    assert ["error" in r.content for r in script.tools] == [True, True]
    assert answer.calls == []


def test_steps_are_capped(context: Context) -> None:
    script = Script(_calls("get_portfolio"))
    assert _run(script, context).status == "withheld"
    assert script.asked == MAX_STEPS


def test_tokens_are_capped(context: Context) -> None:
    script = Script(_calls("get_market_risk", tokens=15_000))
    assert _run(script, context).status == "withheld"
    assert script.asked == 2


@pytest.mark.parametrize(
    ("reason", "status"),
    [("declined", "declined"), ("cut_off", "withheld")],
)
def test_incomplete_responses_are_never_shown(
    context: Context, reason: Literal["declined", "cut_off"], status: str
) -> None:
    answer = _run(Script(Reply(reason, "half an ans", [], 50)), context)
    assert answer.status == status
    assert "half" not in answer.text


def test_history_starts_with_the_user(context: Context) -> None:
    script = Script(_says("Hello."))
    _run(script, context, [Turn(role="assistant", text="a"), Turn(role="user", text="b")])
    assert [t.text for t in script.history] == ["b"]


def test_every_tool_has_a_closed_schema() -> None:
    specs = {s.name: s.input_schema for s in tool_specs()}
    assert set(specs) == set(TOOLS)
    assert not any(s["additionalProperties"] for s in specs.values())
    assert specs["propose_rebalance"]["properties"]["method"]["enum"] == [
        "mean_variance",
        "equal_weights",
    ]
    assert "$ref" not in str(specs)


def test_the_trace_lists_every_step_in_order(context: Context) -> None:
    script = Script(_calls("get_market_risk"), _says("Volatility is 55.5% [1]."), _says(GOOD))
    trace = _run(script, context).trace
    assert [(t.kind, t.ok) for t in trace] == [
        ("model", True),
        ("tool", True),
        ("model", True),
        ("check", False),
        ("model", True),
        ("check", True),
    ]
    assert "55.5%" in trace[3].detail


def test_a_year_from_the_question_may_be_repeated_but_an_amount_may_not() -> None:
    text = "I have no figures for 2019."
    assert find_problems(text, [], "How much commission did we pay in 2019?") == []
    assert find_problems(text, []) == ["No tool returned 2019"]
    assert find_problems("Yes, it is 5000.", [], "Is it 5000 a year?") == ["No tool returned 5000"]
    assert find_problems("Yes, 2019%.", [], "In 2019?") == ["No tool returned 2019%"]


def test_a_blocked_proposal_must_be_called_blocked() -> None:
    result = {"data": {"plan": None}}
    call = ToolCall(citation=1, name="propose_rebalance", input={}, result=result)
    assert find_problems("The rebalance is proposed [1].", [call]) == [
        "[1] was blocked, and the answer has to say so"
    ]
    assert find_problems("The rebalance was blocked [1].", [call]) == []


@pytest.mark.parametrize(("name", "plan"), [("propose_fund_switch", {"best": "keep"}), ("x", 1)])
def test_a_block_that_never_happened_is_a_problem(name: str, plan: object) -> None:
    call = ToolCall(citation=1, name=name, input={}, result={"data": {"plan": plan}})
    (problem,) = find_problems("The equity cap rule blocks the switch [1].", [call])
    assert problem.startswith("No tool blocked anything")
    assert find_problems("The switch was not blocked [1].", [call]) == []
