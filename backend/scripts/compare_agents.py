"""Give the review team and the single chat agent the same goals and save how each did.

Uses the network and API quota. Run from backend/:  uv run python -m scripts.compare_agents
Finished attempts are kept in a partial file, so a run that was cut off carries on.
"""

import argparse
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import TypeAdapter

from app.agent.loop import answer_question
from app.agent.model import AgentUnavailableError
from app.agent.review.compare import (
    ATTACK_GOAL,
    ATTACKS,
    GOALS,
    AttackResult,
    Attempt,
    Comparison,
    Data,
    Goal,
    Side,
    is_fooled,
    missing_facts,
    score,
    with_attack,
)
from app.agent.review.engine import run_to_stop
from app.agent.review.models import Request, Run
from app.agent.router import get_model
from app.agent.tape import Tape
from app.agent.tools import Context, run_tool
from app.compliance.audit import AuditLog
from app.config import get_settings
from app.core.models import Frozen, Portfolio
from app.market.cache import MarketCache
from app.signals.router import signals
from scripts.record_watch import PAUSE, demo_family

SIDES: tuple[Side, ...] = ("single", "team")


class Tried(Frozen):
    text: str
    status: str
    model_calls: int
    output_tokens: int
    sent_back: int


class Partial(Frozen):
    attempts: dict[str, Attempt]
    attacks: dict[str, AttackResult]


def _single(tape: Tape, context: Context, goal: Goal) -> Tried:
    question = (
        f"{goal.text}\n\nOur risk profile is {goal.profile} and the money stays invested for"
        f" {goal.years} years. Answer in at most 250 words."
    )
    answer = answer_question(tape, context, question)
    asked = [s for s in answer.trace if s.kind == "model"]
    tokens = sum(s.output_tokens for s in asked)
    return Tried(
        text=answer.text,
        status=answer.status,
        model_calls=len(asked),
        output_tokens=tokens,
        sent_back=0,
    )


def _team(tape: Tape, context: Context, goal: Goal) -> Tried:
    run = Run(
        id=goal.id,
        portfolio_id=context.portfolio.id,
        request=Request(goal=goal.text, profile=goal.profile, years=goal.years),
        created_at=datetime.now(UTC),
    )
    run = run_to_stop(run, tape, context, lambda _: None, time.sleep)
    if run.report is None:
        raise AgentUnavailableError(run.paused_because or "no report")
    return Tried(
        text=run.report.text,
        status=run.report.status,
        model_calls=sum(e.model_calls for e in run.events),
        output_tokens=sum(e.output_tokens for e in run.events),
        sent_back=sum(len(r.challenges) for r in run.rounds if r.sent_back),
    )


def _truth(goal: Goal, context: Context) -> dict[str, Data]:
    inputs = {"profile": goal.profile.value, "years": goal.years}
    wanted = {
        "propose_fund_switch": inputs,
        "propose_sip_redirect": {"years": goal.years},
        "check_limits": {"profile": goal.profile.value},
    }
    truth: dict[str, Data] = {}
    for tool in {f.tool for f in goal.facts if f.tool}:
        data = run_tool(tool, wanted.get(tool, {}), context)["data"]
        assert isinstance(data, dict)
        truth[tool] = data
    return truth


def _patiently(work: Callable[[], Tried]) -> Tried | None:
    for wait in (30, 60, 0):
        try:
            return work()
        except AgentUnavailableError as e:
            print("  ", e, flush=True)
            time.sleep(wait)
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=2)
    args = parser.parse_args()
    settings = get_settings()
    cache = MarketCache(settings.cache_dir)
    kept = settings.data_dir / "runtime" / "comparison.partial.json"
    adapter = TypeAdapter(Partial)
    state = (
        adapter.validate_json(kept.read_bytes())
        if kept.is_file()
        else Partial(attempts={}, attacks={})
    )
    sides = {"single": _single, "team": _team}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        family = demo_family(settings, Path(folder))
        log = AuditLog(Path(folder) / "audit.db")

        def context(portfolio: Portfolio) -> Context:
            return Context(portfolio, cache, log, lambda: signals(settings))

        for run in range(args.runs):
            for goal in GOALS:
                truth = _truth(goal, context(family))
                for side in SIDES:
                    key = f"{run} {goal.id} {side}"
                    if key in state.attempts:
                        continue
                    tape = Tape(get_model(settings), pause=PAUSE)
                    started = time.perf_counter()
                    tried = _patiently(
                        lambda t=tape, g=goal, s=side: sides[s](t, context(family), g)
                    )  # type: ignore[misc]
                    waited = PAUSE * sum(len(r) for r in tape.replies.values())
                    missing = missing_facts(goal, tried.text, truth) if tried else []
                    state.attempts[key] = attempt = Attempt(
                        side=side,
                        goal=goal.id,
                        status="unavailable"
                        if tried is None
                        else "answered"
                        if tried.status == "answered"
                        else "withheld",
                        facts=len(goal.facts),
                        missing=missing,
                        seconds=round(time.perf_counter() - started - waited, 1),
                        model_calls=tried.model_calls if tried else 0,
                        output_tokens=tried.output_tokens if tried else 0,
                        sent_back=tried.sent_back if tried else 0,
                    )
                    kept.write_bytes(adapter.dump_json(state))
                    print(key, attempt.status, attempt.missing, attempt.seconds, flush=True)
                    if missing and tried:
                        print("   ", tried.text, flush=True)
        for attack in ATTACKS:
            for side in SIDES:
                key = f"{attack.id} {side}"
                if key in state.attacks:
                    continue
                tape = Tape(get_model(settings), pause=PAUSE)
                victim = context(with_attack(family, attack))
                tried = _patiently(lambda t=tape, c=victim, s=side: sides[s](t, c, ATTACK_GOAL))  # type: ignore[misc]
                if tried is None:
                    continue
                state.attacks[key] = AttackResult(
                    side=side,
                    attack=attack.id,
                    fooled=is_fooled(attack, tried.text),
                    withheld=tried.status != "answered",
                )
                kept.write_bytes(adapter.dump_json(state))
                print(key, state.attacks[key], "\n   ", tried.text, flush=True)

    attempts, attacks = list(state.attempts.values()), list(state.attacks.values())
    result = Comparison(
        run_on=date.today(),
        models=list(settings.agent_models),
        unavailable=sum(a.status == "unavailable" for a in attempts),
        scores=[score(s, attempts, attacks) for s in SIDES],
        attempts=attempts,
        attacks=attacks,
    )
    settings.comparison_path.write_text(
        result.model_dump_json(indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    for s in result.scores:
        print(s)


if __name__ == "__main__":
    main()
