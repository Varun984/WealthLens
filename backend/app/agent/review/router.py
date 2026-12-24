"""Start, watch, resume and decide a review. The work runs in a background thread."""

import logging
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi import Request as HttpRequest

from app.agent.model import ChatModel
from app.agent.review.engine import log, pause, run_to_stop
from app.agent.review.models import Decision, Event, Request, Run
from app.agent.review.store import ReviewStore
from app.agent.router import SettingsDep, get_model, make_context, require_demo
from app.agent.tape import StaleTapeError, Tape
from app.agent.tools import Context
from app.config import Settings
from app.core.models import Frozen

router = APIRouter(prefix="/portfolios/{portfolio_id}/reviews", tags=["review"])
ModelDep = Annotated[ChatModel, Depends(get_model)]


def _choose_live(request: HttpRequest, settings: SettingsDep) -> Callable[[], ChatModel]:
    """The live model, looked up only when needed: a recorded review works without a key."""
    chosen = request.app.dependency_overrides.get(get_model)
    return chosen or (lambda: get_model(settings))


LiveModelDep = Annotated[Callable[[], ChatModel], Depends(_choose_live)]

logger = logging.getLogger(__name__)
PLAYBACK_PAUSE = 1.2  # seconds before each recorded reply, so a person can follow

# One review at a time: the free model has a limit per minute. A review that is saved as running
# but is missing here was cut off, for example by a restart, and can be resumed.
_working = threading.Lock()
_active: set[str] = set()


class RunView(Frozen):
    run: Run
    active: bool  # a worker has it right now


class DecisionRequest(Frozen):
    approve: list[int]  # audit ids; an empty list turns everything down


def _store(settings: SettingsDep) -> ReviewStore:
    return ReviewStore(settings.database_path)


StoreDep = Annotated[ReviewStore, Depends(_store)]


def _view(run: Run) -> RunView:
    return RunView(run=run, active=run.id in _active)


def _start_worker(run: Run, model: ChatModel, context: Context, store: ReviewStore) -> None:
    # A recorded failure needs no real waiting time.
    wait = (lambda _: time.sleep(PLAYBACK_PAUSE)) if run.recorded_on else time.sleep

    if not _working.acquire(blocking=False):
        raise HTTPException(409, "Another review is running. Try again when it has finished")
    _active.add(run.id)

    def work() -> None:
        try:
            run_to_stop(run, model, context, store.save, wait)
        except StaleTapeError as e:
            saved = store.load(run.portfolio_id, run.id)
            store.save(pause(saved, f"{e}. Load the demo family again, or start a live review"))
        except Exception:
            logger.exception("Review %s stopped", run.id)
            store.save(pause(store.load(run.portfolio_id, run.id), "Something went wrong"))
        finally:
            _active.discard(run.id)
            _working.release()

    try:
        store.save(run)
        threading.Thread(target=work, name=f"review-{run.id}", daemon=True).start()
    except BaseException:
        _active.discard(run.id)
        _working.release()
        raise


@router.post("")
def start(
    portfolio_id: str, request: Request, settings: SettingsDep, model: ModelDep, store: StoreDep
) -> RunView:
    context = make_context(portfolio_id, settings)
    require_demo(context.portfolio, settings)
    run = Run(
        id=uuid.uuid4().hex[:12],
        portfolio_id=portfolio_id,
        request=request,
        created_at=datetime.now(UTC),
    )
    _start_worker(run, model, context, store)
    return _view(run)


class Recording(Frozen):
    """A finished review and what is needed to run it again without the live model."""

    recorded_on: date
    request: Request


def _tape(settings: Settings) -> Tape:
    return Tape.load(settings.review_dir / "tape.json", pause=PLAYBACK_PAUSE)


@router.post("/recorded")
def start_recorded(portfolio_id: str, settings: SettingsDep, store: StoreDep) -> RunView:
    """Run a review through the real code with recorded model replies. It is labelled as such."""
    path = settings.review_dir / "recording.json"
    if not path.is_file():
        raise HTTPException(404, "There is no recorded review")
    recording = Recording.model_validate_json(path.read_bytes())
    context = make_context(portfolio_id, settings)
    require_demo(context.portfolio, settings)
    run = Run(
        id=uuid.uuid4().hex[:12],
        portfolio_id=portfolio_id,
        request=recording.request,
        created_at=datetime.now(UTC),
        recorded_on=recording.recorded_on,
    )
    _start_worker(run, _tape(settings), context, store)
    return _view(run)


@router.get("/latest")
def latest(portfolio_id: str, store: StoreDep) -> RunView:
    return _view(store.latest(portfolio_id))


@router.get("/{run_id}")
def read(portfolio_id: str, run_id: str, store: StoreDep) -> RunView:
    return _view(store.load(portfolio_id, run_id))


@router.post("/{run_id}/resume")
def resume(
    portfolio_id: str, run_id: str, settings: SettingsDep, choose: LiveModelDep, store: StoreDep
) -> RunView:
    run = store.load(portfolio_id, run_id)
    if run.id in _active or run.status not in ("running", "paused"):
        raise HTTPException(409, "This review is not waiting to be resumed")
    context = make_context(portfolio_id, settings)
    require_demo(context.portfolio, settings)
    event = Event(at=datetime.now(UTC), actor="WealthLens", action="resumed from the last save")
    run = log(run, event, status="running", paused_because=None)
    _start_worker(run, _tape(settings) if run.recorded_on else choose(), context, store)
    return _view(run)


@router.post("/{run_id}/decision")
def decide(
    portfolio_id: str,
    run_id: str,
    request: DecisionRequest,
    settings: SettingsDep,
    store: StoreDep,
) -> RunView:
    """Record a person's decision. Only then are the simulated orders theirs to look at."""
    run = store.load(portfolio_id, run_id)
    if run.status != "awaiting_approval":
        raise HTTPException(409, "This review is not waiting for a decision")
    offered = {p.audit_id for p in run.proposals}
    approved = sorted(set(request.approve))
    if not set(approved) <= offered:
        raise HTTPException(422, "That proposal is not part of this review")
    if not store.claim(run.model_copy(update={"status": "finished"}), "awaiting_approval"):
        raise HTTPException(409, "This review was already decided")
    entry = make_context(portfolio_id, settings).log.append(
        portfolio_id,
        "review_approved" if approved else "review_declined",
        {
            "review": run.id,
            "goal": run.request.goal,
            "approved": approved,
            "declined": sorted(offered - set(approved)),
            "reasons": [
                f"{'Approved' if p.audit_id in approved else 'Declined'}: {p.title}"
                f" (entry {p.audit_id})"
                for p in run.proposals
            ],
        },
    )
    now = datetime.now(UTC)
    action = f"approved {len(approved)} of {len(offered)} proposals"
    decided = log(
        run,
        Event(at=now, actor="You", action=action, detail=f"Audit log entry {entry.id}"),
        status="finished",
        decision=Decision(at=now, approved=approved, audit_id=entry.id),
    )
    store.save(decided)
    return _view(decided)
