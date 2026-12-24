"""The review against a scripted model. Nothing here calls a real API."""

import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.agent.model import AgentUnavailableError, Reply, ToolReply, ToolRequest, ToolSpec, Turn
from app.agent.review.engine import advance, run_to_stop
from app.agent.review.models import Request, Run
from app.agent.review.store import ReviewStore
from app.agent.tools import Context
from app.compliance.audit import AuditLog
from app.compliance.profile import Profile
from app.core.models import Portfolio
from app.market.cache import MarketCache

type Say = Callable[["Talk"], Reply]


def _call(name: str, **arguments: object) -> Reply:
    return Reply("complete", "", [ToolRequest("c", name, arguments)], 10)


def _text(text: str) -> Reply:
    return Reply("complete", text, [], 10)


def _review(*problems: tuple[int, str], missing: list[dict[str, str]] | None = None) -> Say:
    """Checks every task it was shown and sends back the ones in ``problems``."""

    def say(talk: "Talk") -> Reply:
        shown = [int(n) for n in re.findall(r"^Task (\d+), ", talk.prompts[0], re.MULTILINE)]
        checks = [
            {
                "task_id": n,
                "claim": "The figure",
                "evidence": "commission_inr",
                "verdict": "send_back" if n in dict(problems) else "sound",
                "problem": dict(problems).get(n, ""),
            }
            for n in shown
        ]
        return _call(
            "submit_review", comment="Checked.", checks=checks, missing_tasks=missing or []
        )

    return say


class Talk:
    """One conversation. ``job`` is recognised by the tools it was given."""

    def __init__(self, team: "Team", system: str, tools: Sequence[ToolSpec]) -> None:
        self.team, self.system = team, system
        self.tools = {t.name for t in tools}
        self.prompts: list[str] = []
        self.replies: list[ToolReply] = []

    def add_user(self, text: str) -> None:
        self.prompts.append(text)

    def add_tool_replies(self, replies: Sequence[ToolReply]) -> None:
        self.replies.extend(replies)

    def ask(self) -> Reply:
        self.team.talks.append(self)
        for job, script in self.team.scripts.items():
            if job in self.tools:
                reply = script.pop(0) if len(script) > 1 else script[0]
                if isinstance(reply, Exception):
                    raise reply
                return reply if isinstance(reply, Reply) else reply(self)
        raise AssertionError(self.tools)

    @property
    def citation(self) -> int:
        return int(self.replies[-1].content["citation"])


class Team:
    def __init__(self, **scripts: list[Any]) -> None:
        self.scripts = scripts
        self.talks: list[Talk] = []

    def start(
        self,
        system: str,
        tools: Sequence[ToolSpec],
        history: Sequence[Turn],
        careful: bool = False,
    ) -> Talk:
        return Talk(self, system, tools)


def _plan(*specialists: str) -> Reply:
    tasks = [{"specialist": s, "instruction": f"Look at {s}"} for s in specialists]
    return _call("submit_plan", reasoning="These cover the goal.", tasks=tasks)


def _cited(text: str) -> Say:
    return lambda talk: _text(f"{text} [{talk.citation}].")


COSTS = [_call("get_fund_costs"), _cited("Commission is \u20b979,015 a year")]
SWITCH = [
    _call("propose_fund_switch", profile="moderate", years=10),
    _cited("Moving three funds comes out ahead"),
]


@pytest.fixture
def context(demo_portfolio: Portfolio, cache: MarketCache, tmp_path: Path) -> Context:
    def no_signals() -> Any:  # noqa: ANN401
        raise AssertionError("not used here")

    return Context(demo_portfolio, cache, AuditLog(tmp_path / "a.db"), no_signals)


@pytest.fixture
def store(tmp_path: Path) -> ReviewStore:
    return ReviewStore(tmp_path / "r.db")


def _run() -> Run:
    request = Request(goal="Are we overpaying?", profile=Profile.MODERATE, years=10)
    return Run(id="r1", portfolio_id="demo", request=request, created_at=datetime.now(UTC))


def _finish(team: Team, context: Context, store: ReviewStore, run: Run | None = None) -> Run:
    waits: list[float] = []
    return run_to_stop(run or _run(), team, context, store.save, waits.append)


def test_a_review_stops_for_approval_with_simulated_orders(
    context: Context, store: ReviewStore
) -> None:
    team = Team(
        submit_plan=[_plan("costs", "switching")],
        propose_fund_switch=[*SWITCH],
        get_fund_costs=[*COSTS],
        submit_review=[_review()],
        submit_report=[_call("submit_report", text="You pay \u20b979,015 a year [1].")],
    )
    run = _finish(team, context, store)
    assert run.status == "awaiting_approval"
    assert run.report is not None
    assert run.report.status == "answered"
    assert [c.citation for c in run.calls] == [1, 2]
    (proposal,) = run.proposals
    assert {o.side for o in proposal.orders} == {"buy", "sell"}
    assert store.load("demo", "r1") == run


def test_the_reviewer_can_send_work_back_and_add_a_task(
    context: Context, store: ReviewStore
) -> None:
    sent_back = _review(
        (1, "The SIPs are missing"),
        missing=[{"specialist": "risk", "instruction": "Measure the risk"}],
    )
    team = Team(
        submit_plan=[_plan("costs")],
        get_fund_costs=[*COSTS, _call("get_fund_costs"), _cited("SIPs of \u20b965,000 a month")],
        get_market_risk=[_call("get_market_risk"), _cited("Prices swing 12.1% a year")],
        submit_review=[
            sent_back,
            _review(),
        ],
        submit_report=[_call("submit_report", text="SIPs are \u20b965,000 a month [2].")],
    )
    run = _finish(team, context, store)
    assert run.status == "finished"  # nothing was proposed
    assert [len(t.findings) for t in run.tasks] == [2, 1]
    assert [r.sent_back for r in run.rounds] == [True, False]
    redo = next(t for t in team.talks if any("sent back" in p for p in t.prompts))
    assert "The SIPs are missing" in redo.prompts[0]


def test_a_second_challenge_is_left_for_the_person(context: Context, store: ReviewStore) -> None:
    team = Team(
        submit_plan=[_plan("costs")],
        get_fund_costs=[*COSTS, *COSTS],
        submit_review=[_review((1, "Still thin"))],
        submit_report=[_call("submit_report", text="You pay \u20b979,015 a year [2].")],
    )
    run = _finish(team, context, store)
    assert len(run.rounds) == 2
    assert run.rounds[-1].challenges[0].problem == "Still thin"
    assert len(run.tasks[0].findings) == 2


def test_a_finding_without_a_tool_is_sent_back_by_rule(
    context: Context, store: ReviewStore
) -> None:
    team = Team(
        submit_plan=[_plan("costs")],
        get_fund_costs=[_text("Costs look fine."), *COSTS],
        submit_review=[_review()],
        submit_report=[_call("submit_report", text="You pay \u20b979,015 a year [1].")],
    )
    run = _finish(team, context, store)
    assert run.rounds[0].challenges[0].by == "rule"
    assert run.tasks[0].findings[-1].status == "answered"


def test_no_agent_can_change_what_the_person_chose(context: Context, store: ReviewStore) -> None:
    team = Team(
        submit_plan=[_plan("switching")],
        propose_fund_switch=[
            _call("propose_fund_switch", profile="aggressive", years=20),
            *SWITCH,
        ],
        submit_review=[_review()],
        submit_report=[_call("submit_report", text="Three funds are worth moving [1].")],
    )
    run = _finish(team, context, store)
    assert [c.input for c in run.calls] == [{"profile": "moderate", "years": 10}]
    assert any(not e.ok and "profile must be moderate" in e.detail for e in run.events)
    assert len(context.log.entries("demo")) == 1


def test_an_unsupported_report_is_withheld(context: Context, store: ReviewStore) -> None:
    team = Team(
        submit_plan=[_plan("costs")],
        get_fund_costs=[*COSTS],
        submit_review=[_review()],
        submit_report=[_call("submit_report", text="You pay \u20b999,999 a year [1].")],
    )
    run = _finish(team, context, store)
    assert run.report is not None
    assert run.report.status == "withheld"
    assert "99,999" not in run.report.text


def test_a_busy_model_pauses_the_run_and_nothing_is_done_twice(
    context: Context, store: ReviewStore
) -> None:
    busy = AgentUnavailableError("overloaded")
    team = Team(
        submit_plan=[_plan("costs")],
        get_fund_costs=[*COSTS],
        submit_review=[busy, busy, busy, _review()],
        submit_report=[_call("submit_report", text="You pay \u20b979,015 a year [1].")],
    )
    paused = _finish(team, context, store)
    assert (paused.status, paused.paused_because) == ("paused", "overloaded")
    saved = store.load("demo", "r1").model_copy(update={"status": "running"})
    run = _finish(team, context, store, saved)
    assert run.status == "finished"
    assert len(run.calls) == 1


def test_a_crash_in_the_middle_of_a_task_repeats_only_that_task(
    context: Context, store: ReviewStore
) -> None:
    team = Team(
        submit_plan=[_plan("costs", "risk")],
        get_fund_costs=[*COSTS],
        get_market_risk=[
            _call("get_market_risk"),
            KeyboardInterrupt(),
            _call("get_market_risk"),
            _cited("Prices swing 12.1% a year"),
        ],
        submit_review=[_review()],
        submit_report=[_call("submit_report", text="You pay \u20b979,015 a year [1].")],
    )
    team.scripts["get_market_risk"][1] = lambda _: (_ for _ in ()).throw(KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        _finish(team, context, store)
    saved = store.load("demo", "r1")
    assert [len(t.findings) for t in saved.tasks] == [1, 0]
    run = _finish(team, context, store, saved)
    assert [len(t.findings) for t in run.tasks] == [1, 1]
    assert [c.name for c in run.calls] == ["get_fund_costs", "get_market_risk"]


def test_a_bad_plan_gets_corrected(context: Context) -> None:
    team = Team(submit_plan=[_plan("costs", "costs"), _plan("costs")])
    run = advance(_run(), team, context, lambda _: None)
    assert [t.specialist for t in run.tasks] == ["costs"]
    assert "at most once" in team.talks[-1].replies[0].content["error"]


def test_only_one_decision_can_win(store: ReviewStore) -> None:
    run = _run().model_copy(update={"status": "awaiting_approval"})
    store.save(run)
    done = run.model_copy(update={"status": "finished"})
    assert store.claim(done, "awaiting_approval")
    assert not store.claim(done, "awaiting_approval")


def test_a_review_that_skips_a_task_goes_back(context: Context, store: ReviewStore) -> None:
    lazy = _call("submit_review", comment="Fine.", checks=[], missing_tasks=[])
    team = Team(
        submit_plan=[_plan("costs")],
        get_fund_costs=[*COSTS],
        submit_review=[lazy, _review()],
        submit_report=[_call("submit_report", text="You pay \u20b979,015 a year [1].")],
    )
    run = _finish(team, context, store)
    assert [c.task_id for c in run.rounds[0].checks] == [1]
    assert next(e for e in run.events if e.actor == "Reviewer").model_calls == 2


def test_the_report_may_not_invent_an_open_challenge(context: Context, store: ReviewStore) -> None:
    invented = "You pay \u20b979,015 a year [1]. The reviewer still has an open challenge."
    team = Team(
        submit_plan=[_plan("costs")],
        get_fund_costs=[*COSTS],
        submit_review=[_review()],
        submit_report=[_call("submit_report", text=invented)],
    )
    run = _finish(team, context, store)
    assert run.report is not None
    assert run.report.status == "withheld"
