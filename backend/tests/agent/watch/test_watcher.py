"""A short replay with a scripted model."""

from datetime import date
from pathlib import Path

import pytest

from app.agent.model import AgentUnavailableError
from app.agent.watch.models import WatchYear
from app.agent.watch.watcher import UNAVAILABLE, Setting, watch
from app.compliance.audit import AuditLog
from app.compliance.profile import Profile
from app.core.models import Portfolio
from app.market.cache import MarketCache
from tests.agent.review.test_engine import Team, _call, _cited, _plan, _review

QUIET = _call("submit_decision", action="stay_quiet", reason="This is routine.", goal="")
LOOK = _call(
    "submit_decision",
    action="investigate",
    reason="Commission is being paid on new money.",
    goal="Should the instalments go to direct plans?",
)


def _team(*decisions: object) -> Team:
    return Team(
        submit_decision=list(decisions),
        submit_plan=[_plan("switching")],
        propose_sip_redirect=[
            _call("propose_sip_redirect", years=10),
            _cited("New instalments can go to direct plans"),
        ],
        submit_review=[_review()],
        submit_report=[_call("submit_report", text="Send new instalments to direct plans [1].")],
    )


@pytest.fixture
def replay(demo_portfolio: Portfolio, cache: MarketCache, tmp_path: Path):  # noqa: ANN201
    def run(team: Team, end: date = date(2026, 3, 12)) -> tuple[WatchYear, AuditLog]:
        log = AuditLog(tmp_path / "a.db")
        setting = Setting(Profile.MODERATE, 10)
        year = watch(
            demo_portfolio, cache, team, log, setting, date(2026, 3, 2), end, lambda _: None, ["x"]
        )
        return year, log

    return run


def test_quiet_decisions_are_logged_and_change_nothing(replay) -> None:  # noqa: ANN001
    year, log = replay(_team(QUIET))
    assert year.wakes
    assert {w.action for w in year.wakes} == {"stay_quiet"}
    assert {e.event for e in log.entries("demo")} == {"watcher_stayed_quiet"}
    assert (year.value_effect, year.after_tax_effect, year.effects) == (0, 0, [])


def test_an_investigation_leads_to_a_change_that_is_measured(replay) -> None:  # noqa: ANN001
    team = _team(LOOK, QUIET)
    year, _ = replay(team, date(2026, 6, 30))
    first = year.wakes[0]
    assert first.run is not None
    assert first.approved == [p.audit_id for p in first.run.proposals]
    (effect,) = year.effects
    assert effect.expected is not None
    assert effect.expected > 0
    assert effect.value == pytest.approx(year.value_effect, abs=1)
    later = [e for w in year.wakes[1:] for e in w.events if e.kind == "instalment"]
    assert later == []  # nothing goes into a regular plan any more
    history = [t for t in team.talks if "submit_decision" in t.tools][1].prompts[0]
    assert "(approved)" in history


def test_hindsight_tools_are_not_offered(replay) -> None:  # noqa: ANN001
    team = _team(LOOK, QUIET)
    team.scripts["submit_plan"] = [_plan("suitability")]
    team.scripts["check_limits"] = [
        _call("propose_rebalance", method="hrp", profile="moderate"),
        _call("check_limits", profile="moderate"),
        _cited("Equity is above the limit"),
    ]
    year, _ = replay(team)
    assert not any(t.tools & UNAVAILABLE for t in team.talks)
    assert year.wakes[0].run is not None
    assert [c.name for c in year.wakes[0].run.calls] == ["check_limits"]


def test_an_unavailable_model_is_never_silent(replay) -> None:  # noqa: ANN001
    year, _ = replay(_team(AgentUnavailableError("overloaded")))
    assert all(w.failed for w in year.wakes)
    assert "left for a person" in year.wakes[0].reason


def test_a_decision_with_an_invented_figure_goes_back(replay) -> None:  # noqa: ANN001
    invented = _call("submit_decision", action="stay_quiet", reason="Only 77,777 rupees.", goal="")
    team = _team(invented, QUIET)
    year, _ = replay(team, date(2026, 3, 4))
    assert "77,777" not in year.wakes[0].reason
