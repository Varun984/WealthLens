from datetime import date
from typing import Literal

from pydantic import Field

from app.agent.review.models import Run
from app.agent.watch.events import WatchEvent
from app.compliance.profile import Profile
from app.core.models import Frozen


class Wake(Frozen):
    """One time the watcher woke up, and what it decided."""

    day: date
    events: list[WatchEvent]
    action: Literal["stay_quiet", "investigate"]
    reason: str
    goal: str = ""
    failed: bool = False  # the model gave no usable decision, so a person should look
    run: Run | None = None
    approved: list[int] = Field(default_factory=list)


class Point(Frozen):
    day: date
    watched: float  # rupees
    untouched: float


class Effect(Frozen):
    """What one approved change has done by the last day, with everything else unchanged."""

    day: date
    title: str
    expected: float | None  # over the full horizon, as the proposal said
    value: float  # change in market value so far
    after_tax: float  # change if every fund were sold on the last day


class WatchYear(Frozen):
    recorded_on: date
    models: list[str]
    start: date
    end: date
    days: int  # trading days watched
    profile: Profile
    years: int
    wakes: list[Wake]
    points: list[Point]
    effects: list[Effect]
    value_effect: float
    after_tax_effect: float
    model_calls: int
