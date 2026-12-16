"""The chat model behind the question gate (design 8.3): a port, so tests use a fake, and one adapter for
OpenAI-compatible APIs: OpenRouter or Google's Gemini API (D36)."""

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx2
from openai import APIError, AsyncOpenAI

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


_BASE_URLS = {
    ChatProvider.OPENROUTER: "https://openrouter.ai/api/v1",
    ChatProvider.GEMINI: "https://generativelanguage.googleapis.com/v1beta/openai/",
}


class OpenAiCompatibleChatModel(ChatModel):
    """Chat completions with JSON-schema output from an API that speaks OpenAI's chat format."""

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

    async def close(self) -> None:
        await self._client.close()
