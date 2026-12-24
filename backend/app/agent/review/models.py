"""Everything one review knows. It is saved after every step, which is enough to resume it."""

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import Field

from app.agent.loop import ToolCall
from app.compliance.profile import Profile
from app.core.models import Frozen
from app.costs.tool import MAX_YEARS

type Specialist = Literal["costs", "risk", "switching", "suitability"]
type Status = Literal["running", "paused", "awaiting_approval", "finished"]

MAX_TASKS = 6
Text = Annotated[str, Field(min_length=1, max_length=600)]


class Request(Frozen):
    goal: Annotated[str, Field(min_length=5, max_length=400)]
    profile: Profile
    years: Annotated[int, Field(ge=1, le=MAX_YEARS)]


class TaskPlan(Frozen):
    specialist: Specialist
    instruction: Text


class Finding(Frozen):
    text: str
    status: Literal["answered", "withheld", "declined"]
    calls: list[ToolCall]
    problems: tuple[str, ...] = ()


class Task(TaskPlan):
    id: int
    findings: list[Finding] = Field(
        default_factory=list
    )  # the newest last; earlier ones were sent back
    challenge: str | None = None  # set while the task waits to be done again

    @property
    def pending(self) -> bool:
        return not self.findings or self.challenge is not None


class Check(Frozen):
    """What the reviewer looked at in one task."""

    task_id: int
    claim: str
    evidence: str
    verdict: Literal["sound", "send_back"]
    problem: str = ""


class Challenge(Frozen):
    task_id: int
    problem: Text
    by: Literal["reviewer", "rule"] = "reviewer"


class Round(Frozen):
    """One pass by the reviewer. ``sent_back`` is False when no more rework was allowed."""

    comment: str
    checks: list[Check] = Field(default_factory=list)
    challenges: list[Challenge]
    added: list[int]  # ids of tasks the reviewer found missing from the plan
    sent_back: bool


class Report(Frozen):
    text: str
    status: Literal["answered", "withheld"]


class Order(Frozen):
    """One simulated instruction. Nothing is sent anywhere."""

    owner: str
    side: Literal["buy", "sell", "start", "stop"]  # start and stop are monthly instalments
    name: str
    value: float


class Proposal(Frozen):
    audit_id: int
    kind: Literal["fund_switch", "sip_redirect", "rebalance"]
    title: str
    detail: str
    orders: list[Order]


class Decision(Frozen):
    at: datetime
    approved: list[int]  # audit ids of the approved proposals
    audit_id: int


class Event(Frozen):
    at: datetime
    actor: str
    action: str
    detail: str = ""
    ok: bool = True
    model_calls: int = 0
    output_tokens: int = 0


class Run(Frozen):
    id: str
    portfolio_id: str
    request: Request
    created_at: datetime
    recorded_on: date | None = None  # set when a recording speaks in place of the live model
    status: Status = "running"
    paused_because: str | None = None
    reasoning: str = ""  # why the planner chose these tasks
    tasks: list[Task] = Field(default_factory=list)
    rounds: list[Round] = Field(default_factory=list)
    report: Report | None = None
    proposals: list[Proposal] = Field(default_factory=list)
    decision: Decision | None = None
    events: list[Event] = Field(default_factory=list)

    @property
    def fixed(self) -> dict[str, Any]:
        """The inputs a person chose. No agent may change them."""
        return {"profile": self.request.profile.value, "years": self.request.years}

    @property
    def calls(self) -> list[ToolCall]:
        return [c for t in self.tasks for f in t.findings for c in f.calls]


def open_challenges(run: Run) -> list[Challenge]:
    """Challenges that were not worked on because no more rework was allowed."""
    last = run.rounds[-1] if run.rounds else None
    return last.challenges if last and not last.sent_back else []
