"""Record the watcher's year for the demo family with the live model.

Uses the network and API quota. Writes the finished year and every model reply, so tests can play
the same year back through the code and check that it still comes out the same.
"""

import argparse
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

from app.agent.router import get_model
from app.agent.tape import Tape
from app.agent.watch.models import Wake, WatchYear
from app.agent.watch.watcher import Setting, watch
from app.compliance.audit import AuditLog
from app.compliance.profile import Profile
from app.config import Settings, get_settings
from app.core.models import Portfolio
from app.core.store import PortfolioStore
from app.ingest.demo import DEMO_BROKER, DEMO_CAS, DEMO_PASSWORD
from app.ingest.tool import ingest_files
from app.market.cache import MarketCache

PAUSE = 4.0  # seconds between calls, to stay inside the free limit per minute
SETTING = Setting(Profile.MODERATE, 10)


def demo_family(settings: Settings, folder: Path) -> Portfolio:
    return ingest_files(
        portfolio_id="demo",
        cache=MarketCache(settings.cache_dir),
        store=PortfolioStore(folder / "portfolios.db"),
        cas_pdf=(settings.demo_dir / DEMO_CAS).read_bytes(),
        cas_password=DEMO_PASSWORD,
        broker_csv=(settings.demo_dir / DEMO_BROKER).read_bytes(),
    ).data


def _show(wake: Wake) -> None:
    print(f"{wake.day} {[e.kind for e in wake.events]} {wake.action}: {wake.reason}", flush=True)
    if wake.run:
        print(f"  goal: {wake.run.request.goal}")
        print(f"  tasks: {[(t.specialist, len(t.findings)) for t in wake.run.tasks]}")
        print(f"  proposed: {[p.title for p in wake.run.proposals]} {wake.run.status}", flush=True)


def record(tape: Tape, settings: Settings, folder: Path, days: int, live: bool) -> WatchYear:
    family = demo_family(settings, folder)
    return watch(
        family,
        MarketCache(settings.cache_dir),
        tape,
        AuditLog(folder / "audit.db"),
        SETTING,
        family.as_of - timedelta(days=days),
        family.as_of,
        time.sleep if live else lambda _: None,
        list(settings.agent_models),
        _show if live else lambda _: None,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    settings = get_settings()
    out = args.out or settings.watch_dir
    tape = Tape(get_model(settings), pause=PAUSE)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        try:
            year = record(tape, settings, Path(folder), args.days, live=True)
        finally:
            tape.save(out / "tape.json")
    (out / "year.json").write_text(year.model_dump_json(indent=1) + "\n", encoding="utf-8")
    for e in year.effects:
        print(e)
    print(date.today(), year.value_effect, year.after_tax_effect, year.model_calls)


if __name__ == "__main__":
    main()
