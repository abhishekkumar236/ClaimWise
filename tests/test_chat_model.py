"""The chat model adapter (D36): what each provider is sent, and every failure turned into ChatModelError. A fake
server answers (httpx2.MockTransport); the real models are measured by evals/gate_eval.py."""

import asyncio
import json

import httpx2
import pytest

from claimwise.core.config import ChatProvider
from claimwise.modules.retrieval.chat_model import (
    ChatModelError,
    ChatReply,
    OpenAiCompatibleChatModel,
)

SCHEMA: dict[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["label"],
    "properties": {"label": {"type": "string"}},
}
QUESTION = "Is my mother's diabetes covered?"  # stands for a question with personal details


def completion(content: str | None) -> dict[str, object]:
    """A chat completion as the OpenAI API returns it."""
    return {
        "id": "fake",
        "object": "chat.completion",
        "created": 0,
        "model": "some-model",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
    }


class FakeServer:
    """Gives every request the same answer and keeps what was sent."""

    def __init__(self, status: int = 200, body: dict[str, object] | None = None, delay_seconds: float = 0) -> None:
        self.status = status
        self.body = body if body is not None else completion('{"label": "in_scope"}')
        self.delay_seconds = delay_seconds
        self.requests: list[httpx2.Request] = []

    async def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        await asyncio.sleep(self.delay_seconds)
        return httpx2.Response(self.status, json=self.body)

    def sent(self) -> dict[str, object]:
        body: dict[str, object] = json.loads(self.requests[-1].content)
        return body


async def ask(server: FakeServer, provider: ChatProvider = ChatProvider.GEMINI, timeout: float = 5) -> ChatReply:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(server.handle))
    model = OpenAiCompatibleChatModel(provider, "test-key", "some-model", timeout, http_client=client)
    try:
        return await model.json_reply("You label questions.", json.dumps({"question": QUESTION}), "plan", SCHEMA)
    finally:
        await model.close()


async def test_gemini_is_called_at_googles_openai_address_without_openrouter_fields() -> None:
    server = FakeServer()
    await ask(server, ChatProvider.GEMINI)
    request = server.requests[0]
    assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert request.headers["authorization"] == "Bearer test-key"
    body = server.sent()
    assert body["model"] == "some-model"
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "plan", "strict": True, "schema": SCHEMA},
    }
    assert body["temperature"] == 0
    assert body["max_tokens"] == 1000
    assert "provider" not in body


async def test_openrouter_is_told_to_use_only_providers_that_follow_the_schema() -> None:
    server = FakeServer()
    await ask(server, ChatProvider.OPENROUTER)
    assert str(server.requests[0].url) == "https://openrouter.ai/api/v1/chat/completions"
    assert server.sent()["provider"] == {"require_parameters": True}


async def test_the_reply_carries_the_text_and_the_token_counts() -> None:
    reply = await ask(FakeServer())
    assert reply == ChatReply(text='{"label": "in_scope"}', input_tokens=12, output_tokens=5)


@pytest.mark.parametrize(
    ("server", "message"),
    [
        (FakeServer(429, {"error": {"message": "quota used up"}}), "RateLimitError"),
        (FakeServer(404, {"error": {"message": "No endpoints found"}}), "NotFoundError"),
        (FakeServer(503, {"error": {"message": "high demand"}}), "InternalServerError"),
        (FakeServer(body=completion(None)), "answered nothing"),
        (FakeServer(body=completion("")), "answered nothing"),
        (FakeServer(body={**completion("x"), "choices": []}), "answered nothing"),
        (FakeServer(delay_seconds=1), "took longer than 0.2 s"),
    ],
    ids=["429", "404", "503", "null text", "empty text", "no choices", "slow"],
)
async def test_every_failure_is_a_chat_model_error_tried_once_and_without_the_question(
    server: FakeServer, message: str
) -> None:
    with pytest.raises(ChatModelError, match=message) as caught:
        await ask(server, timeout=0.2)
    assert len(server.requests) == 1  # no retries: the fallback plan is quicker than a second try
    assert QUESTION not in str(caught.value)
    assert "diabetes" not in str(caught.value)
