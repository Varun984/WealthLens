from pathlib import Path

import pytest

from app.agent.model import AgentUnavailableError, Reply, ToolReply, ToolRequest, ToolSpec
from app.agent.tape import StaleTapeError, Tape
from tests.agent.review.test_engine import Team, _call, _text

ANY = ToolSpec("any", "", {})


def _talk(tape: Tape, question: str, amount: int) -> list[Reply]:
    talk = tape.start("Be brief.", [], [])
    talk.add_user(question)
    first = talk.ask()
    content = {"amount": amount, "sources": ["written today"]}
    talk.add_tool_replies([ToolReply(first.requests[0], content)])
    return [first, talk.ask()]


def test_a_failed_call_fails_again_on_playback(tmp_path: Path) -> None:
    class Busy:
        def start(self, system, tools, history, careful=False):  # noqa: ANN001, ANN202
            return Team(any=[AgentUnavailableError("overloaded")]).start(system, [ANY], history)

    recorder = Tape(Busy())
    with pytest.raises(AgentUnavailableError):
        recorder.start("", [], []).ask()
    recorder.save(tmp_path / "tape.json")
    with pytest.raises(AgentUnavailableError, match="overloaded"):
        Tape.load(tmp_path / "tape.json").start("", [], []).ask()


def test_playback_repeats_the_recording_and_notices_changes(tmp_path: Path) -> None:
    class Any(Team):
        def start(self, system, tools, history, careful=False):  # noqa: ANN001, ANN202
            return super().start(system, [ANY], history)

    recorder = Tape(Any(any=[_call("look"), _text("It is 5.")]))
    said = _talk(recorder, "How much?", 5)
    recorder.save(tmp_path / "tape.json")
    assert isinstance(said[0].requests[0], ToolRequest)
    assert _talk(Tape.load(tmp_path / "tape.json"), "How much?", 5) == said
    with pytest.raises(StaleTapeError):
        _talk(Tape.load(tmp_path / "tape.json"), "How little?", 5)
    with pytest.raises(StaleTapeError):  # a tool now returns something else
        _talk(Tape.load(tmp_path / "tape.json"), "How much?", 6)
