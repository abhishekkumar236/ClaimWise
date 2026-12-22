"""The chat models: the question gate's JSON call (design 8.3) and R2's streamed answer (R2 design 6). Two ports, so
tests use fakes, and one adapter for OpenAI-compatible APIs: OpenRouter or Google's Gemini API (D36)."""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Literal

import httpx2
from openai import APIError, AsyncOpenAI, Omit, omit

from claimwise.core.config import ChatProvider


class ChatModelError(Exception):
    """The call failed, timed out or answered nothing. The gate then searches with the fallback plan (D14).
    The message never holds the question: it may reach the logs."""


@dataclass(frozen=True)
class ChatReply:
    text: str  # JSON that should match the schema; the caller checks it
    input_tokens: int
    output_tokens: int


class ChatModel(ABC):
    @abstractmethod
    async def json_reply(self, system: str, user: str, schema_name: str, schema: dict[str, object]) -> ChatReply:
        """One answer whose text is JSON following `schema`. Raises ChatModelError."""


@dataclass(frozen=True)
class TextPiece:
    text: str  # a piece of the answer, as the model sent it


@dataclass(frozen=True)
class StreamEnd:
    """Always the last item of a stream that didn't fail."""

    cut_short: bool  # the model stopped at max_tokens
    input_tokens: int
    output_tokens: int


StreamItem = TextPiece | StreamEnd


class TextStreamModel(ABC):
    """A model that writes plain text and sends it in pieces (R2 answers). A port of its own, not a method on
    ChatModel, so the gate's fakes and the gate eval's wrapper stay as they are (D62)."""

    @abstractmethod
    def stream_text(self, system: str, user: str, max_tokens: int) -> AsyncGenerator[StreamItem]:
        """TextPiece items as the model writes, then exactly one StreamEnd. Raises ChatModelError, also while
        iterating. The caller closes the generator (aclose) when it stops early: that closes the HTTP stream, so the
        provider stops writing and no more tokens are paid for (R2 design 6.4)."""


_BASE_URLS = {
    ChatProvider.OPENROUTER: "https://openrouter.ai/api/v1",
    ChatProvider.GEMINI: "https://generativelanguage.googleapis.com/v1beta/openai/",
}


class OpenAiCompatibleChatModel(ChatModel, TextStreamModel):
    """Chat completions from an API that speaks OpenAI's chat format: JSON-schema output for the gate, streamed text
    for answers."""

    _MAX_OUTPUT_TOKENS = 1000  # a plan is ~150-300 tokens; this stops a runaway answer from costing more

    def __init__(
        self,
        provider: ChatProvider,
        api_key: str,
        model: str,
        timeout_seconds: float,
        http_client: httpx2.AsyncClient | None = None,  # tests pass one with a fake server; None: the SDK's own
    ) -> None:
        # No SDK retries: one slow or failed call already costs seconds, and the fallback plan still searches.
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=_BASE_URLS[provider],
            timeout=timeout_seconds,
            max_retries=0,
            http_client=http_client,
        )
        self._provider = provider
        self._model = model
        self._timeout_seconds = timeout_seconds
        # An OpenRouter field: route only to providers that honour response_format, not one that ignores it.
        self._extra_body = {"provider": {"require_parameters": True}} if provider is ChatProvider.OPENROUTER else None

    async def json_reply(self, system: str, user: str, schema_name: str, schema: dict[str, object]) -> ChatReply:
        try:
            # The SDK's timeout is per network step; this bounds the whole call.
            async with asyncio.timeout(self._timeout_seconds):
                response = await self._client.chat.completions.create(
                    model=self._model,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    response_format={
                        "type": "json_schema",
                        "json_schema": {"name": schema_name, "strict": True, "schema": schema},
                    },
                    temperature=0,
                    max_tokens=self._MAX_OUTPUT_TOKENS,
                    extra_body=self._extra_body,
                )
        except TimeoutError as error:
            raise ChatModelError(f"{self._model} took longer than {self._timeout_seconds:g} s") from error
        except APIError as error:
            raise ChatModelError(f"{self._model} failed: {type(error).__name__}") from error
        text = response.choices[0].message.content if response.choices else None
        if not text:
            raise ChatModelError(f"{self._model} answered nothing")
        usage = response.usage
        return ChatReply(
            text=text,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )

    async def stream_text(self, system: str, user: str, max_tokens: int) -> AsyncGenerator[StreamItem]:
        # The whole-call timeout is the caller's (AnswerWriter): a generator can't hold an asyncio.timeout across its
        # yields. The SDK's own timeout still bounds each network step.
        # Gemini 3 can't switch thinking off; "low" is its least (R2 design 5). Not sent to OpenRouter's models.
        effort: Literal["low"] | Omit = "low" if self._provider is ChatProvider.GEMINI else omit
        finish: str | None = None
        input_tokens = output_tokens = 0
        wrote = False
        try:
            stream = await self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                temperature=0,
                max_tokens=max_tokens,
                stream=True,
                stream_options={"include_usage": True},  # the last chunk carries the token counts
                reasoning_effort=effort,
            )
            async with stream:  # leaving it, also by aclose(), closes the HTTP response
                async for chunk in stream:
                    if chunk.usage is not None:
                        input_tokens, output_tokens = chunk.usage.prompt_tokens, chunk.usage.completion_tokens
                    if not chunk.choices:
                        continue
                    choice = chunk.choices[0]
                    if choice.delta.content:
                        wrote = True
                        yield TextPiece(choice.delta.content)
                    if choice.finish_reason:
                        finish = choice.finish_reason
        except APIError as error:
            raise ChatModelError(f"{self._model} failed: {type(error).__name__}") from error
        if finish == "content_filter":
            raise ChatModelError(f"{self._model} stopped by its safety filter")
        if not wrote:
            raise ChatModelError(f"{self._model} answered nothing")
        yield StreamEnd(cut_short=finish == "length", input_tokens=input_tokens, output_tokens=output_tokens)

    async def close(self) -> None:
        await self._client.close()
