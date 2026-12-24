"""The Gemini adapter against a local fake transport, so requests are built but never sent."""

import json
from typing import Any

import httpx
import pytest

from app.agent import gemini
from app.agent.gemini import GeminiConversation, GeminiModel
from app.agent.model import AgentUnavailableError, ToolReply, Turn
from app.agent.tools import tool_specs


def _answer(parts: list[dict[str, Any]], reason: str = "STOP") -> dict[str, Any]:
    return {
        "candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": reason}],
        "usageMetadata": {"candidatesTokenCount": 30, "thoughtsTokenCount": 12},
    }


class Server:
    def __init__(self) -> None:
        self.replies: list[tuple[int, dict[str, Any]]] = []
        self.requests: list[dict[str, Any]] = []
        self.models: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        self.models.append(request.url.path.split("/")[-1].split(":")[0])
        status, body = self.replies.pop(0)
        return httpx.Response(status, json=body)


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    server = Server()
    options = gemini.types.HttpOptions

    def with_fake_transport(**kwargs: Any) -> Any:  # noqa: ANN401
        return options(client_args={"transport": httpx.MockTransport(server)}, **kwargs)

    monkeypatch.setattr(gemini.types, "HttpOptions", with_fake_transport)
    return server


def _start() -> GeminiConversation:
    history = [Turn(role="user", text="Hi"), Turn(role="assistant", text="Hello")]
    conversation = GeminiModel("test", ["first", "second"]).start(
        "Be brief.", tool_specs(), history
    )
    conversation.add_user("How risky?")
    return conversation


def test_a_tool_call_and_its_result_make_a_round_trip(server: Server) -> None:
    call = {
        "functionCall": {"id": "c1", "name": "get_market_risk", "args": {}},
        "thoughtSignature": "c2ln",
    }
    server.replies = [(200, _answer([call])), (200, _answer([{"text": "Done [1]."}]))]
    conversation = _start()
    reply = conversation.ask()
    assert (reply.status, reply.output_tokens) == ("complete", 42)
    assert [(r.id, r.name) for r in reply.requests] == [("c1", "get_market_risk")]

    conversation.add_tool_replies([ToolReply(reply.requests[0], {"citation": 1})])
    assert conversation.ask().text == "Done [1]."
    first, second = server.requests
    assert [c["role"] for c in first["contents"]] == ["user", "model", "user"]
    assert len(first["tools"][0]["functionDeclarations"]) == len(tool_specs())
    assert second["contents"][3]["parts"][0]["thoughtSignature"] == "c2ln"
    result = second["contents"][4]["parts"][0]["functionResponse"]
    assert (result["id"], result["response"]) == ("c1", {"citation": 1})


def test_thinking_is_left_out_of_the_answer(server: Server) -> None:
    server.replies = [(200, _answer([{"text": "hmm", "thought": True}, {"text": "Yes."}]))]
    assert _start().ask().text == "Yes."


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (_answer([{"text": "x"}], "SAFETY"), "declined"),
        (_answer([{"text": "x"}], "MAX_TOKENS"), "cut_off"),
        (_answer([], "MALFORMED_FUNCTION_CALL"), "cut_off"),
        ({"promptFeedback": {"blockReason": "SAFETY"}}, "declined"),
        ({}, "cut_off"),
    ],
)
def test_unusable_responses(server: Server, body: dict[str, Any], status: str) -> None:
    server.replies = [(200, body)]
    reply = _start().ask()
    assert (reply.status, reply.text) == (status, "")


@pytest.mark.parametrize(
    ("code", "message", "expected"),
    [
        (400, "API key not valid.", "rejected"),
        (403, "Forbidden", "rejected"),
        (404, "No such model", "does not offer"),
        (400, "Bad request", "400"),
    ],
)
def test_errors_are_explained(server: Server, code: int, message: str, expected: str) -> None:
    server.replies = [(code, {"error": {"code": code, "message": message, "status": "X"}})]
    with pytest.raises(AgentUnavailableError, match=expected):
        _start().ask()
    assert len(server.requests) == 1


def test_an_overloaded_model_is_replaced_for_the_rest_of_the_conversation(server: Server) -> None:
    busy = (503, {"error": {"code": 503, "message": "High demand", "status": "UNAVAILABLE"}})
    server.replies = [busy, (200, _answer([{"text": "Yes."}])), (200, _answer([{"text": "No."}]))]
    conversation = _start()
    assert (conversation.ask().text, conversation.ask().text) == ("Yes.", "No.")
    assert server.models == ["first", "second", "second"]


def test_each_model_has_its_own_limit(server: Server) -> None:
    used_up = (429, {"error": {"code": 429, "message": "Quota exceeded", "status": "X"}})
    server.replies = [used_up, used_up]
    with pytest.raises(AgentUnavailableError, match="free Gemini limit"):
        _start().ask()
    assert server.models == ["first", "second"]


def test_careful_work_asks_the_strongest_model_first(server: Server) -> None:
    server.replies = [(200, _answer([{"text": "Yes."}]))]
    conversation = GeminiModel("test", ["first", "second"]).start("Check.", [], [], careful=True)
    conversation.add_user("Is this right?")
    conversation.ask()
    assert server.models == ["second"]


def test_every_model_overloaded(server: Server) -> None:
    busy = (503, {"error": {"code": 503, "message": "High demand", "status": "UNAVAILABLE"}})
    server.replies = [busy, busy]
    with pytest.raises(AgentUnavailableError, match="overloaded"):
        _start().ask()
