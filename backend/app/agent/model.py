"""What the agent loop needs from a language model. Any provider that fits this can run it."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from app.core.models import Frozen


class AgentUnavailableError(RuntimeError):
    """The model could not be used. The message is safe to show."""


class Turn(Frozen):
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class ToolRequest:
    id: str | None
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolReply:
    request: ToolRequest
    content: dict[str, Any]


@dataclass(frozen=True)
class Reply:
    """One response. ``cut_off`` covers anything incomplete, so none of it can be trusted."""

    status: Literal["complete", "declined", "cut_off"]
    text: str
    requests: list[ToolRequest]
    output_tokens: int


class Conversation(Protocol):
    """Keeps its own history, because providers need their earlier responses back unchanged."""

    def ask(self) -> Reply: ...
    def add_user(self, text: str) -> None: ...
    def add_tool_replies(self, replies: Sequence[ToolReply]) -> None: ...


class ChatModel(Protocol):
    def start(
        self,
        system: str,
        tools: Sequence[ToolSpec],
        history: Sequence[Turn],
        careful: bool = False,
    ) -> Conversation:
        """``careful`` asks for the strongest model first, even when it is slower."""
        ...
