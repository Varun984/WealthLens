"""The recorded year is not a story: the same model replies must still give the same year."""

from pathlib import Path

from app.agent.tape import Tape
from app.agent.watch.models import WatchYear
from app.config import Settings
from scripts.record_watch import record


def _decisions(year: WatchYear) -> list[object]:
    return [
        [w.day, w.action, w.reason, w.run and w.run.report, w.run and len(w.run.proposals)]
        for w in year.wakes
    ]


def test_the_recorded_year_plays_back_the_same(settings: Settings, tmp_path: Path) -> None:
    saved = WatchYear.model_validate_json((settings.watch_dir / "year.json").read_bytes())
    tape = Tape.load(settings.watch_dir / "tape.json")
    played = record(tape, settings, tmp_path, (saved.end - saved.start).days, live=False)
    assert _decisions(played) == _decisions(saved)
    assert played.points == saved.points
    assert played.effects == saved.effects
