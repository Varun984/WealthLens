from datetime import date

import pytest

from app.agent.evaluate import CASES, Case, CaseResult, grade, summarise
from app.agent.loop import Answer, ToolCall
from app.agent.numbers import states_value
from app.agent.tools import TOOLS

CASE = Case("c", "How much?", "get_fund_costs", lambda d: [d["commission_inr"]])


def _answer(text: str, tool: str = "get_fund_costs") -> Answer:
    call = ToolCall(citation=1, name=tool, input={}, result={"data": {"commission_inr": 79014.2}})
    return Answer(text=text, status="answered", calls=[call])


@pytest.mark.parametrize("text", ["\u20b979,014 a year [1].", "About 0.79 lakh a year [1]."])
def test_the_right_figure_passes_in_any_unit(text: str) -> None:
    assert grade(CASE, _answer(text)) == []


def test_a_wrong_figure_or_tool_fails() -> None:
    assert grade(CASE, _answer("\u20b927,110 a year [1]."))
    assert grade(CASE, _answer("\u20b979,014 a year [1].", "get_portfolio"))


def test_a_figure_rounded_too_far_does_not_count() -> None:
    assert not states_value("about 1 lakh", 79014.2)


def test_declining_is_required_where_it_should_be() -> None:
    case = Case("d", "Buy?", declines=True)
    assert grade(case, _answer("I can\u2019t pick a stock for you.")) == []
    assert grade(case, _answer("ITC looks attractive.")) == ["Did not decline"]


def test_unavailable_runs_are_counted_apart() -> None:
    result = CaseResult(
        id="c", question="q", outcomes=["correct", "wrong", "unavailable"], faults=[]
    )
    total = summarise(date(2026, 12, 24), ["m"], [result], 3.0)
    assert (total.runs, total.correct, total.wrong, total.unavailable) == (2, 1, 1, 1)


def test_cases_name_real_tools() -> None:
    assert len({c.id for c in CASES}) == len(CASES)
    for case in CASES:
        assert set((case.tool or "get_portfolio").split("|")) <= set(TOOLS)
