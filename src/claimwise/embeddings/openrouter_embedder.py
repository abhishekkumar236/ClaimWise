from openai import APIError, APIStatusError, AsyncOpenAI

from claimwise.embeddings.embedder import Embedder, EmbeddingError


class OpenRouterEmbedder(Embedder):
    """Embeddings from OpenRouter (OpenAI-compatible API)."""

    _RETRYABLE_STATUS = frozenset({408, 409, 429})

    def __init__(
        self,
        api_key: str,
        model: str,
        dimension: int,
        timeout_seconds: float = 30.0,  # the worker can wait; a question (POST /ask) passes less
        max_retries: int = 4,  # the SDK retries 408/409/429/5xx and connection errors itself, with backoff
    ) -> None:
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            timeout=timeout_seconds,
            max_retries=max_retries,
        )
        self._model = model
        self._dimension = dimension

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            # Without `dimensions` the model returns its full size (4096 for nemotron-3.5-embed-8b), not EMBEDDING_DIM.
            response = await self._client.embeddings.create(
                input=texts,
                model=self._model,
                dimensions=self._dimension,
                encoding_format="float",
            )
        except APIStatusError as error:
            # 4xx other than these means the request itself is wrong (bad key, input too long): retrying won't help.
            retryable = error.status_code in self._RETRYABLE_STATUS or error.status_code >= 500
            raise EmbeddingError(f"{self._model} answered HTTP {error.status_code}", retryable) from error
        except APIError as error:  # connection error or timeout, after the SDK's own retries
            raise EmbeddingError(f"{self._model} could not be reached: {type(error).__name__}", True) from error

        # OpenRouter can answer 200 with an error body and no data when the upstream provider fails.
        if not response.data:
            raise EmbeddingError(f"{self._model} returned no vectors", retryable=True)
        # Each item carries the index of its input text; sort so vector i belongs to texts[i].
        vectors = [
            item.embedding
            for item in sorted(response.data, key=lambda item: item.index)
        ]
        if len(vectors) != len(texts):
            raise EmbeddingError(
                f"{self._model} returned {len(vectors)} vectors for {len(texts)} texts", retryable=True
            )
        # The Qdrant collection has a fixed size: a wrong-sized vector would fail later, far from the cause.
        wrong_size = next(
            (len(vector) for vector in vectors if len(vector) != self._dimension), None
        )
        if wrong_size is not None:
            raise EmbeddingError(
                f"{self._model} returned {wrong_size}-dimension vectors, expected {self._dimension}",
                retryable=False,
            )
        return vectors

    async def close(self) -> None:
        await self._client.close()
