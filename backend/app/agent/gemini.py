"""Google's Gemini API as the chat model. Its free tier needs no card.

Google may use free-tier content to improve its products, so the chat router only lets the
synthetic demo family through.
"""

from collections.abc import Sequence

import httpx
from google import genai
from google.genai import errors, types

from app.agent.model import AgentUnavailableError, Reply, ToolReply, ToolRequest, ToolSpec, Turn

MAX_TOKENS = 6_000  # for one response, including the model's thinking
TIMEOUT_MS = 40_000
USED_UP = 429  # each model has its own limit
BUSY = {500, 502, 503, 504}

BUSY_MESSAGE = "Google's free models are overloaded right now. Try again in a minute"

_DECLINED = {
    types.FinishReason.SAFETY,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.SPII,
}


class GeminiConversation:
    def __init__(
        self,
        client: genai.Client,
        models: Sequence[str],
        config: types.GenerateContentConfig,
        contents: list[types.Content],
    ) -> None:
        self._client = client
        self._models = list(models)
        self._config = config
        self._contents = contents

    def add_user(self, text: str) -> None:
        self._contents.append(_content("user", text))

    def add_tool_replies(self, replies: Sequence[ToolReply]) -> None:
        parts = [
            types.Part(
                function_response=types.FunctionResponse(
                    id=r.request.id, name=r.request.name, response=r.content
                )
            )
            for r in replies
        ]
        self._contents.append(types.Content(role="user", parts=parts))

    def _generate(self) -> types.GenerateContentResponse:
        """Ask the current model. When it is overloaded, move to the next for good."""
        while True:
            try:
                return self._client.models.generate_content(
                    model=self._models[0], contents=list(self._contents), config=self._config
                )
            except errors.APIError as e:
                if e.code not in BUSY | {USED_UP} or len(self._models) == 1:
                    raise AgentUnavailableError(_explain(e)) from e
            except httpx.TimeoutException as e:
                if len(self._models) == 1:
                    raise AgentUnavailableError(BUSY_MESSAGE) from e
            except httpx.HTTPError as e:
                raise AgentUnavailableError("Can't reach the Gemini API") from e
            self._models.pop(0)

    def ask(self) -> Reply:
        response = self._generate()
        usage = response.usage_metadata
        tokens = 0
        if usage:
            tokens = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        if not response.candidates:
            blocked = response.prompt_feedback and response.prompt_feedback.block_reason
            return Reply("declined" if blocked else "cut_off", "", [], tokens)
        candidate = response.candidates[0]
        if candidate.finish_reason in _DECLINED:
            return Reply("declined", "", [], tokens)
        if candidate.finish_reason is not types.FinishReason.STOP or candidate.content is None:
            return Reply("cut_off", "", [], tokens)
        # Kept whole: its parts carry thought signatures that Gemini checks on the next request.
        self._contents.append(candidate.content)
        parts = candidate.content.parts or []
        return Reply(
            status="complete",
            text="".join(p.text for p in parts if p.text and not p.thought).strip(),
            requests=[
                ToolRequest(c.id, c.name or "", dict(c.args or {}))
                for c in (p.function_call for p in parts)
                if c
            ],
            output_tokens=tokens,
        )


class GeminiModel:
    def __init__(self, api_key: str, models: Sequence[str]) -> None:
        # Trying the next model beats waiting for an overloaded one.
        retry = types.HttpRetryOptions(attempts=1)
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=TIMEOUT_MS, retry_options=retry),
        )
        self._models = models

    def start(
        self,
        system: str,
        tools: Sequence[ToolSpec],
        history: Sequence[Turn],
        careful: bool = False,
    ) -> GeminiConversation:
        declarations = [
            types.FunctionDeclaration(
                name=t.name, description=t.description, parameters_json_schema=t.input_schema
            )
            for t in tools
        ]
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=declarations)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            max_output_tokens=MAX_TOKENS,
        )
        contents = [_content("user" if t.role == "user" else "model", t.text) for t in history]
        # The models are listed fastest first, which is also weakest first.
        models = list(reversed(self._models)) if careful else self._models
        return GeminiConversation(self._client, models, config, contents)


def _content(role: str, text: str) -> types.Content:
    return types.Content(role=role, parts=[types.Part(text=text)])


def _explain(error: errors.APIError) -> str:
    if error.code == USED_UP:
        return (
            "The free Gemini limit is used up for now. Try again in a minute, or tomorrow if it"
            " keeps happening"
        )
    if error.code in (401, 403) or "API key" in (error.message or ""):
        return "Google rejected the GEMINI_API_KEY"
    if error.code == 404:
        return "Google does not offer the configured Gemini model"
    if error.code in BUSY:
        return BUSY_MESSAGE
    return f"Gemini returned an error ({error.code})"
