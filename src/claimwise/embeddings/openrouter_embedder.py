from openai import AsyncOpenAI

from claimwise.embeddings.embedder import Embedder


class OpenRouterEmbedder(Embedder):
    """Embeddings from OpenRouter (OpenAI-compatible API)."""

    _TIMEOUT_SECONDS = 30.0

    def __init__(self, api_key: str, model: str, dimension: int) -> None:
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            timeout=self._TIMEOUT_SECONDS,
        )
        self._model = model
        self._dimension = dimension

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        # Without `dimensions` the model returns its full size (4096 for nemotron-3.5-embed-8b), not EMBEDDING_DIM.
        response = await self._client.embeddings.create(
            input=texts,
            model=self._model,
            dimensions=self._dimension,
            encoding_format="float",
        )
        # Each item carries the index of its input text; sort so vector i belongs to texts[i].
        vectors = [
            item.embedding
            for item in sorted(response.data, key=lambda item: item.index)
        ]
        if len(vectors) != len(texts):
            raise RuntimeError(
                f"{self._model} returned {len(vectors)} vectors for {len(texts)} texts"
            )
        # The Qdrant collection has a fixed size: a wrong-sized vector would fail later, far from the cause.
        wrong_size = next(
            (len(vector) for vector in vectors if len(vector) != self._dimension), None
        )
        if wrong_size is not None:
            raise RuntimeError(
                f"{self._model} returned {wrong_size}-dimension vectors, expected {self._dimension}"
            )
        return vectors
