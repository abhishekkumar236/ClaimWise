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
    StreamEnd,
    StreamItem,
    TextPiece,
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


# --- Streamed text (R2 answers) ---


def stream_body(pieces: list[str], finish: str = "stop") -> bytes:
    """A streamed chat completion as OpenAI sends it: one chunk per piece, a finish chunk, a usage chunk, [DONE]."""

    def line(chunk: dict[str, object]) -> str:
        return "data: " + json.dumps(chunk) + "\n\n"

    base = {"id": "fake", "object": "chat.completion.chunk", "created": 0, "model": "some-model"}
    out = [line({**base, "choices": [{"index": 0, "delta": {"content": p}, "finish_reason": None}]}) for p in pieces]
    out.append(line({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}))
    out.append(line({**base, "choices": [], "usage": {"prompt_tokens": 40, "completion_tokens": 9, "total_tokens": 49}}))
    out.append("data: [DONE]\n\n")
    return "".join(out).encode()


class FakeStreamServer:
    def __init__(self, status: int = 200, body: bytes = b"", json_body: dict[str, object] | None = None) -> None:
        self.status = status
        self.body = body
        self.json_body = json_body
        self.requests: list[httpx2.Request] = []

    async def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.json_body is not None:
            return httpx2.Response(self.status, json=self.json_body)
        return httpx2.Response(self.status, content=self.body, headers={"content-type": "text/event-stream"})

    def sent(self) -> dict[str, object]:
        body: dict[str, object] = json.loads(self.requests[-1].content)
        return body


async def stream(server: FakeStreamServer, provider: ChatProvider = ChatProvider.GEMINI) -> list[StreamItem]:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(server.handle))
    model = OpenAiCompatibleChatModel(provider, "test-key", "some-model", 5, http_client=client)
    try:
        return [item async for item in model.stream_text("You write answers.", json.dumps({"question": QUESTION}), 700)]
    finally:
        await model.close()


async def test_streamed_pieces_come_in_order_then_the_end_with_token_counts() -> None:
    items = await stream(FakeStreamServer(body=stream_body(["The waiting ", "period is ", "2 years [1]."])))
    assert items == [
        TextPiece("The waiting "),
        TextPiece("period is "),
        TextPiece("2 years [1]."),
        StreamEnd(cut_short=False, input_tokens=40, output_tokens=9),
    ]


async def test_gemini_is_asked_to_stream_with_usage_and_least_thinking() -> None:
    server = FakeStreamServer(body=stream_body(["Hi [1]."]))
    await stream(server, ChatProvider.GEMINI)
    body = server.sent()
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}
    assert body["reasoning_effort"] == "low"
    assert body["max_tokens"] == 700 and body["temperature"] == 0
    assert "response_format" not in body and "provider" not in body


async def test_openrouter_is_not_sent_a_reasoning_effort() -> None:
    server = FakeStreamServer(body=stream_body(["Hi [1]."]))
    await stream(server, ChatProvider.OPENROUTER)
    assert "reasoning_effort" not in server.sent()


async def test_stopping_at_the_token_limit_is_reported_as_cut_short() -> None:
    items = await stream(FakeStreamServer(body=stream_body(["A long answer"], finish="length")))
    assert items[-1] == StreamEnd(cut_short=True, input_tokens=40, output_tokens=9)


@pytest.mark.parametrize(
    ("server", "message"),
    [
        (FakeStreamServer(body=stream_body(["Some"], finish="content_filter")), "safety filter"),
        (FakeStreamServer(body=stream_body([])), "answered nothing"),
        (FakeStreamServer(429, json_body={"error": {"message": "quota used up"}}), "RateLimitError"),
        (FakeStreamServer(503, json_body={"error": {"message": "high demand"}}), "InternalServerError"),
    ],
    ids=["safety filter", "no text", "429", "503"],
)
async def test_every_stream_failure_is_a_chat_model_error_tried_once_and_without_the_question(
    server: FakeStreamServer, message: str
) -> None:
    with pytest.raises(ChatModelError, match=message) as caught:
        await stream(server)
    assert len(server.requests) == 1
    assert "diabetes" not in str(caught.value)
