"""Record one live review of the demo family, so the demo works when the free model is busy.

Uses the network and API quota. Run from backend/:  uv run python -m scripts.record_review
"""

import json
import tempfile
import time
from datetime import UTC, date, datetime
from pathlib import Path

from app.agent.review.compare import GOALS
from app.agent.review.engine import run_to_stop
from app.agent.review.models import Request, Run
from app.agent.router import get_model
from app.agent.tape import Tape
from app.agent.tools import Context
from app.compliance.audit import AuditLog
from app.config import get_settings
from app.market.cache import MarketCache
from app.signals.router import signals
from scripts.record_watch import PAUSE, demo_family


def _show(run: Run) -> None:
    e = run.events[-1]
    print(f"{e.at:%H:%M:%S} {e.actor} | {e.action} | {e.detail}", flush=True)


def main() -> None:
    settings = get_settings()
    goal = GOALS[0]
    request = Request(goal=goal.text, profile=goal.profile, years=goal.years)
    tape = Tape(get_model(settings), pause=PAUSE)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        context = Context(
            demo_family(settings, Path(folder)),
            MarketCache(settings.cache_dir),
            AuditLog(Path(folder) / "audit.db"),
            lambda: signals(settings),
        )
        run = Run(id="r", portfolio_id="demo", request=request, created_at=datetime.now(UTC))
        run = run_to_stop(run, tape, context, _show, time.sleep)
    if run.report is None or run.report.status != "answered":
        raise SystemExit(f"Not saved: the run ended as {run.status}")
    print(run.report.text)
    tape.save(settings.review_dir / "tape.json")
    recording = {"recorded_on": str(date.today()), "request": request.model_dump(mode="json")}
    (settings.review_dir / "recording.json").write_text(
        json.dumps(recording, indent=1) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
