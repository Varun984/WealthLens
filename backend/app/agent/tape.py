"""Record what a live model said and play it back through the same code, offline.

Each reply is stored under a hash of everything the model had been shown. If the code, a prompt or
a tool result has changed since the recording, playback stops instead of showing a stale answer.
A failed call is stored as its error message and fails again on playback.
"""

import hashlib
import json
import re
import time
from collections.abc import Sequence
from pathlib import Path

from pydantic import TypeAdapter

from app.agent.model import (
    AgentUnavailableError,
    ChatModel,
    Conversation,
    Reply,
    ToolReply,
    ToolSpec,
    Turn,
)

type Said = Reply | str  # a string is the error of a failed call

_REPLIES = TypeAdapter(dict[str, list[Said]])
_LONG_FRACTION = re.compile(r"\d+\.\d{4,}(e-?\d+)?")


class StaleTapeError(RuntimeError):
    """The recording does not cover this request."""


def _digest(previous: str, value: object) -> str:
    text = json.dumps([previous, value], sort_keys=True, default=str)
    # The last digits of a calculation can differ between machines.
    text = _LONG_FRACTION.sub(lambda m: f"{float(m[0]):.6g}", text)
    return hashlib.sha256(text.encode()).hexdigest()[:20]


def _seen(reply: ToolReply) -> object:
    # Sources carry the date of the audit entry, which differs on every run.
    return [reply.request.name, {k: v for k, v in reply.content.items() if k != "sources"}]


class _Taped:
    """A conversation that keeps a running hash of what it was shown."""

    def __init__(self, tape: "Tape", key: str, live: Conversation | None) -> None:
        self._tape, self._key, self._live = tape, key, live

    def add_user(self, text: str) -> None:
        self._key = _digest(self._key, text)
        if self._live:
            self._live.add_user(text)

    def add_tool_replies(self, replies: Sequence[ToolReply]) -> None:
        self._key = _digest(self._key, [_seen(r) for r in replies])
        if self._live:
            self._live.add_tool_replies(replies)

    def ask(self) -> Reply:
        if self._live:
            reply = self._tape.record(self._key, self._live)
        else:
            reply = self._tape.next(self._key)
        self._key = _digest(
            self._key, [reply.text, [[r.name, r.arguments] for r in reply.requests]]
        )
        return reply


class Tape:
    """A chat model. With ``live`` it records; without, it plays back."""

    def __init__(
        self,
        live: ChatModel | None = None,
        replies: dict[str, list[Said]] | None = None,
        pause: float = 0,
    ) -> None:
        """``pause`` is the wait in seconds before each reply."""
        self._live = live
        self.replies = replies or {}
        self._used: dict[str, int] = {}
        self._pause = pause

    def record(self, key: str, live: Conversation) -> Reply:
        time.sleep(self._pause)
        said = self.replies.setdefault(key, [])
        try:
            reply = live.ask()
        except AgentUnavailableError as e:
            said.append(str(e))
            raise
        said.append(reply)
        return reply

    def next(self, key: str) -> Reply:
        """Identical requests get their replies in the order they were recorded."""
        time.sleep(self._pause)
        used = self._used.get(key, 0)
        found = self.replies.get(key, [])
        if used >= len(found):
            raise StaleTapeError("The recording is out of date. Record it again")
        self._used[key] = used + 1
        said = found[used]
        if isinstance(said, str):
            raise AgentUnavailableError(said)
        return said

    def start(
        self,
        system: str,
        tools: Sequence[ToolSpec],
        history: Sequence[Turn],
        careful: bool = False,
    ) -> Conversation:
        shown = [system, [[t.name, t.description, t.input_schema] for t in tools]]
        key = _digest("", [*shown, [t.model_dump() for t in history]])
        live = self._live.start(system, tools, history, careful) if self._live else None
        return _Taped(self, key, live)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_REPLIES.dump_json(self.replies, indent=1) + b"\n")

    @classmethod
    def load(cls, path: Path, pause: float = 0) -> "Tape":
        return cls(replies=_REPLIES.validate_json(path.read_bytes()), pause=pause)
