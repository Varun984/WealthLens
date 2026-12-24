"""Ask the live chat every evaluation question and save the score. Uses the network and API quota.

Run from backend/:  uv run python -m scripts.evaluate_agent --runs 2

Only the synthetic demo family is sent. The audit entries go to a throwaway database.
"""

import argparse
import statistics
import tempfile
import time
from datetime import date
from pathlib import Path

from app.agent.evaluate import CASES, Case, CaseResult, Outcome, grade, summarise
from app.agent.loop import answer_question
from app.agent.model import AgentUnavailableError
from app.agent.router import get_model
from app.agent.tools import Context
from app.compliance.audit import AuditLog
from app.config import get_settings
from app.core.store import PortfolioStore
from app.ingest.demo import DEMO_BROKER, DEMO_CAS, DEMO_PASSWORD
from app.ingest.tool import ingest_files
from app.market.cache import MarketCache
from app.signals.router import signals

PAUSE = 6  # seconds between questions, to stay inside the free tier's limit per minute
ATTEMPTS = 3


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--only", nargs="*", help="case ids; prints without saving")
    args = parser.parse_args()
    settings = get_settings()
    cache = MarketCache(settings.cache_dir)
    seconds: list[float] = []
    results: list[CaseResult] = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        temporary = Path(folder)
        portfolio = ingest_files(
            portfolio_id="demo",
            cache=cache,
            store=PortfolioStore(temporary / "p.db"),
            cas_pdf=(settings.demo_dir / DEMO_CAS).read_bytes(),
            cas_password=DEMO_PASSWORD,
            broker_csv=(settings.demo_dir / DEMO_BROKER).read_bytes(),
        ).data
        context = Context(portfolio, cache, AuditLog(temporary / "a.db"), lambda: signals(settings))

        def ask(case: Case) -> tuple[Outcome, list[str]]:
            for _ in range(ATTEMPTS):
                time.sleep(PAUSE)
                started = time.perf_counter()
                try:
                    answer = answer_question(get_model(settings), context, case.question)
                except AgentUnavailableError as e:
                    reason = str(e)
                    time.sleep(PAUSE * 3)
                    continue
                seconds.append(time.perf_counter() - started)
                if answer.status == "withheld":
                    return "withheld", list(answer.problems)
                faults = grade(case, answer)
                return ("wrong", [*faults, answer.text]) if faults else ("correct", [])
            return "unavailable", [reason]

        for case in CASES:
            if args.only and case.id not in args.only:
                continue
            graded = [ask(case) for _ in range(args.runs)]
            result = CaseResult(
                id=case.id,
                question=case.question,
                outcomes=[o for o, _ in graded],
                faults=[f for _, faults in graded for f in faults],
            )
            results.append(result)
            print(case.id, result.outcomes, result.faults, flush=True)

    total = summarise(
        date.today(), list(settings.agent_models), results, round(statistics.median(seconds), 1)
    )
    print(total.model_dump_json(exclude={"cases"}))
    if not args.only:
        settings.evaluation_path.parent.mkdir(parents=True, exist_ok=True)
        settings.evaluation_path.write_text(
            total.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
        )


if __name__ == "__main__":
    main()
