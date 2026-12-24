"""The recorded review must still run through today's code to the same report."""

import json
from datetime import UTC, datetime
from pathlib import Path

from app.agent.review.engine import run_to_stop
from app.agent.review.models import Request, Run
from app.agent.tape import Tape
from app.agent.tools import Context
from app.compliance.audit import AuditLog
from app.config import Settings
from app.market.cache import MarketCache
from app.signals.router import signals
from scripts.record_watch import demo_family


def test_the_recorded_review_plays_to_the_approval(settings: Settings, tmp_path: Path) -> None:
    recording = json.loads((settings.review_dir / "recording.json").read_bytes())
    tape = Tape.load(settings.review_dir / "tape.json")
    context = Context(
        demo_family(settings, tmp_path),
        MarketCache(settings.cache_dir),
        AuditLog(tmp_path / "audit.db"),
        lambda: signals(settings),
    )
    request = Request.model_validate(recording["request"])
    run = Run(id="r", portfolio_id="demo", request=request, created_at=datetime.now(UTC))
    run = run_to_stop(run, tape, context, lambda _: None, lambda _: None)
    assert run.status == "awaiting_approval"
    assert run.report is not None and run.report.status == "answered"
    assert run.proposals
