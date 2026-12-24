"""Moves a review forward one step at a time.

The order of work is fixed here in code: plan, specialists, review, rework, report, approval. The
models decide what goes into each step. Every step takes a run and returns a new one, so a run
that was saved after step n carries on at step n + 1.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError

from app.agent.loop import TraceStep, answer_question, find_problems
from app.agent.model import AgentUnavailableError, ChatModel, ToolReply, ToolSpec
from app.agent.numbers import separate_citations
from app.agent.review import roles
from app.agent.review.models import (
    MAX_TASKS,
    Challenge,
    Check,
    Event,
    Finding,
    Order,
    Proposal,
    Report,
    Round,
    Run,
    Task,
    TaskPlan,
    Text,
    open_challenges,
)
from app.agent.tools import Context
from app.core.models import Frozen

MAX_ROUNDS = 2  # the second look can't send work back again
ATTEMPTS = 3  # at handing in something valid

_CLAIMS_CHALLENGE = re.compile(r"\bopen challenge|\breviewer\b", re.IGNORECASE)

type Save = Callable[[Run], None]


class StepFailedError(RuntimeError):
    """A model kept handing in something unusable. The message is safe to show."""


class PlanForm(Frozen):
    reasoning: Text
    tasks: Annotated[list[TaskPlan], Field(min_length=1, max_length=MAX_TASKS)]


class CheckForm(Frozen):
    task_id: int
    claim: Text
    evidence: Text
    verdict: Literal["sound", "send_back"]
    problem: Annotated[str, Field(max_length=600)] = ""


class ReviewForm(Frozen):
    comment: Text
    checks: list[CheckForm]
    missing_tasks: list[TaskPlan] = Field(default_factory=list, max_length=MAX_TASKS)


class ReportForm(Frozen):
    text: Annotated[str, Field(min_length=1, max_length=4_000)]


@dataclass(frozen=True)
class Handed[F: Frozen]:
    form: F
    model_calls: int
    output_tokens: int


def _event(actor: str, action: str, detail: str = "", **more: Any) -> Event:  # noqa: ANN401
    return Event(at=datetime.now(UTC), actor=actor, action=action, detail=detail, **more)


def log(run: Run, event: Event, **changes: object) -> Run:
    return run.model_copy(update={"events": [*run.events, event], **changes})


def hand_in[F: Frozen](
    model: ChatModel,
    system: str,
    prompt: str,
    tool: ToolSpec,
    form: type[F],
    check: Callable[[F], list[str]],
    careful: bool = False,
) -> Handed[F]:
    """Ask for a filled-in form. Problems go back to the model until the attempts run out."""
    conversation = model.start(system, [tool], [], careful)
    conversation.add_user(prompt)
    tokens = 0
    problems = ["nothing was handed in"]
    for attempt in range(1, ATTEMPTS + 1):
        reply = conversation.ask()
        tokens += reply.output_tokens
        if reply.status != "complete":
            raise StepFailedError(f"The model gave no complete reply to {tool.name}")
        if not reply.requests:
            conversation.add_user(f"Call {tool.name} to hand in your work.")
            continue
        request = reply.requests[0]
        try:
            filled = form.model_validate(request.arguments)
            problems = check(filled)
        except ValidationError as e:
            problems = [f"{'.'.join(map(str, p['loc']))}: {p['msg']}" for p in e.errors()]
        if not problems:
            return Handed(filled, attempt, tokens)
        conversation.add_tool_replies(
            [
                ToolReply(r, {"error": f"Fix this and call {tool.name} again: {problems}"})
                for r in reply.requests
            ]
        )
    raise StepFailedError(f"{tool.name} was not usable: {'; '.join(problems)[:300]}")


def _plan(run: Run, model: ChatModel, context: Context, save: Save) -> Run:
    def check(form: PlanForm) -> list[str]:
        names = [t.specialist for t in form.tasks]
        return ["Use each specialist at most once"] if len(set(names)) < len(names) else []

    done = hand_in(model, roles.PLANNER, roles.plan_prompt(run), roles.SUBMIT_PLAN, PlanForm, check)
    tasks = [Task(id=i, **t.model_dump()) for i, t in enumerate(done.form.tasks, start=1)]
    return log(
        run,
        _event(
            "Planner",
            f"planned {len(tasks)} {'task' if len(tasks) == 1 else 'tasks'}",
            done.form.reasoning,
            model_calls=done.model_calls,
            output_tokens=done.output_tokens,
        ),
        reasoning=done.form.reasoning,
        tasks=tasks,
    )


def _work(run: Run, task: Task, model: ChatModel, context: Context, save: Save) -> Run:
    actor = roles.NAMES[task.specialist]
    again = task.challenge is not None
    run = log(run, _event(actor, "started again" if again else "started", task.instruction))
    save(run)
    live = run

    def on_step(step: TraceStep) -> None:
        # Tool calls and failed checks are worth watching. Model calls are counted at the end.
        nonlocal live
        if step.kind == "tool" or not step.ok:
            verb = "used" if step.kind == "tool" else "failed the check of"
            live = log(live, _event(actor, f"{verb} {step.name}", step.detail, ok=step.ok))
            save(live)

    answer = answer_question(
        model,
        context,
        roles.task_prompt(run, task),
        role=roles.specialist_role(run, task, context.unavailable),
        on_step=on_step,
    )
    finding = Finding(
        text=answer.text, status=answer.status, calls=answer.calls, problems=answer.problems
    )
    finished = task.model_copy(update={"findings": [*task.findings, finding], "challenge": None})
    asked = [s for s in answer.trace if s.kind == "model"]
    return log(
        live,
        _event(
            actor,
            "reported" if answer.status == "answered" else f"had an answer {answer.status}",
            answer.text,
            ok=answer.status == "answered",
            model_calls=len(asked),
            output_tokens=sum(s.output_tokens for s in asked),
        ),
        tasks=[finished if t.id == task.id else t for t in run.tasks],
    )


def _rule_challenges(run: Run) -> list[Challenge]:
    """Faults that code can see without a model."""
    found = []
    for t in run.tasks:
        latest = t.findings[-1]
        if latest.status != "answered":
            reason = "; ".join(latest.problems) or "no usable answer"
            found.append(Challenge(task_id=t.id, problem=f"Not usable: {reason}"[:600], by="rule"))
        elif not latest.calls:
            problem = "The finding rests on no tool result"
            found.append(Challenge(task_id=t.id, problem=problem, by="rule"))
    return found


def _review(run: Run, model: ChatModel, context: Context, save: Save) -> Run:
    known = {t.id for t in run.tasks}

    def check(form: ReviewForm) -> list[str]:
        checked = [c.task_id for c in form.checks]
        faults = []
        if sorted(checked) != sorted(known):
            faults.append(f"Give exactly one check for each of the tasks {sorted(known)}")
        faults += [
            f"Say what is wrong with task {c.task_id}"
            for c in form.checks
            if c.verdict == "send_back" and not c.problem
        ]
        return faults

    done = hand_in(
        model,
        roles.REVIEWER,
        roles.review_prompt(run),
        roles.SUBMIT_REVIEW,
        ReviewForm,
        check,
        careful=True,
    )
    challenges = {c.task_id: c for c in _rule_challenges(run)}
    for c in done.form.checks:
        if c.verdict == "send_back":
            challenges.setdefault(c.task_id, Challenge(task_id=c.task_id, problem=c.problem))
    more = len(run.rounds) + 1 < MAX_ROUNDS
    used = {t.specialist for t in run.tasks}
    missing = {t.specialist: t for t in done.form.missing_tasks if t.specialist not in used}
    added = [
        Task(id=len(run.tasks) + i, **t.model_dump())
        for i, t in enumerate(missing.values() if more else [], start=1)
    ]
    sent_back = more and bool(challenges or added)
    tasks = [
        t.model_copy(update={"challenge": challenges[t.id].problem})
        if sent_back and t.id in challenges
        else t
        for t in run.tasks
    ]
    if sent_back:
        action = f"sent back {len(challenges)} and added {len(added)}"
    elif challenges:
        action = f"left {len(challenges)} open for the person to weigh"
    else:
        action = "accepted the work"
    notes = [done.form.comment, *(f"Task {c.task_id}: {c.problem}" for c in challenges.values())]
    return log(
        run,
        _event(
            "Reviewer",
            action,
            " ".join(notes),
            ok=not challenges,
            model_calls=done.model_calls,
            output_tokens=done.output_tokens,
        ),
        tasks=[*tasks, *added],
        rounds=[
            *run.rounds,
            Round(
                comment=done.form.comment,
                checks=[Check(**c.model_dump()) for c in done.form.checks],
                challenges=list(challenges.values()),
                added=[t.id for t in added],
                sent_back=sent_back,
            ),
        ],
    )


def _report(run: Run, model: ChatModel, context: Context, save: Save) -> Run:
    latest = [c for t in run.tasks for c in t.findings[-1].calls]

    def check(form: ReportForm) -> list[str]:
        problems = find_problems(separate_citations(form.text), latest, run.request.goal, run.fixed)
        if not open_challenges(run) and _CLAIMS_CHALLENGE.search(form.text):
            problems.append("No challenge is open, so do not mention the reviewer")
        return problems

    prompt = roles.report_prompt(run)
    try:
        done = hand_in(model, roles.WRITER, prompt, roles.SUBMIT_REPORT, ReportForm, check)
    except StepFailedError as e:
        text = "The report did not pass its checks. The specialists' own findings are below."
        event = _event("Writer", "had the report withheld", str(e), ok=False, model_calls=ATTEMPTS)
        return log(run, event, report=Report(text=text, status="withheld"))
    return log(
        run,
        _event(
            "Writer",
            "wrote the report",
            model_calls=done.model_calls,
            output_tokens=done.output_tokens,
        ),
        report=Report(text=separate_citations(done.form.text), status="answered"),
    )


def find_proposals(run: Run) -> list[Proposal]:
    """The newest proposals that passed their suitability check, with their simulated orders."""
    found: dict[str, Proposal] = {}
    for call in (c for t in run.tasks if t.findings for c in t.findings[-1].calls):
        data = call.result["data"]
        if call.name == "propose_fund_switch" and data["plan"] and data["plan"]["steps"]:
            plan = data["plan"]
            best = next(o for o in plan["options"] if o["strategy"] == plan["best"])
            step = plan["steps"][0]
            orders = []
            for m in step["moves"]:
                owner = m["owner"]
                sell = Order(owner=owner, side="sell", name=m["from_fund"], value=m["sold"])
                buy = Order(owner=owner, side="buy", name=m["to_fund"], value=m["reinvested"])
                orders += [sell, buy]
            found[call.name] = Proposal(
                audit_id=data["audit_id"],
                kind="fund_switch",
                title=best["label"],
                detail=f"First step on {step['day']}, compared over {plan['years']} years",
                orders=orders,
            )
        elif call.name == "propose_sip_redirect" and data["plan"]:
            plan = data["plan"]
            found[call.name] = Proposal(
                audit_id=data["audit_id"],
                kind="sip_redirect",
                title="Send new monthly instalments to direct plans",
                detail=f"Every month from now on, compared over {plan['years']} years",
                orders=[
                    order
                    for i in plan["instalments"]
                    for order in (
                        Order(
                            owner=i["owner"], side="stop", name=i["from_fund"], value=i["monthly"]
                        ),
                        Order(
                            owner=i["owner"], side="start", name=i["to_fund"], value=i["monthly"]
                        ),
                    )
                ],
            )
        elif call.name == "propose_rebalance" and data["plan"] and data["plan"]["orders"]:
            found[call.name] = Proposal(
                audit_id=data["audit_id"],
                kind="rebalance",
                title="Rebalance the shares held directly",
                detail=f"Method: {data['method'].replace('_', ' ')}",
                orders=[
                    Order(owner=o["owner"], side=o["side"], name=o["name"], value=o["value"])
                    for o in data["plan"]["orders"]
                ],
            )
    return list(found.values())


def _close(run: Run) -> Run:
    proposals = find_proposals(run)
    if not proposals:
        event = _event("WealthLens", "finished", "Nothing was proposed, so nothing needs approval")
        return log(run, event, status="finished")
    event = _event("WealthLens", "stopped for approval", "No order is made until a person decides")
    return log(run, event, status="awaiting_approval", proposals=proposals)


def advance(run: Run, model: ChatModel, context: Context, save: Save) -> Run:
    """Do the next step and return the run after it."""
    if not run.tasks:
        return _plan(run, model, context, save)
    waiting = next((t for t in run.tasks if t.pending), None)
    if waiting:
        return _work(run, waiting, model, context, save)
    if not run.rounds or run.rounds[-1].sent_back:
        return _review(run, model, context, save)
    if run.report is None:
        return _report(run, model, context, save)
    return _close(run)


def run_to_stop(
    run: Run,
    model: ChatModel,
    context: Context,
    save: Save,
    wait: Callable[[float], None],
    retries: tuple[float, ...] = (15, 45),
) -> Run:
    """Work until a person is needed. A model that stays unavailable pauses the run."""
    failures = 0
    while run.status == "running":
        try:
            run = advance(run, model, context, save)
            failures = 0
        except (AgentUnavailableError, StepFailedError) as e:
            if failures < len(retries):
                seconds = retries[failures]
                failures += 1
                event = _event("WealthLens", f"will retry in {seconds:.0f} s", str(e), ok=False)
                run = log(run, event)
                save(run)
                wait(seconds)
                continue
            run = pause(run, str(e))
        save(run)
    return run


def pause(run: Run, reason: str) -> Run:
    event = _event("WealthLens", "paused", reason, ok=False)
    return log(run, event, status="paused", paused_because=reason)
