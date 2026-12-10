from abc import ABC, abstractmethod


class EmbeddingError(Exception):
    """Embedding failed. `retryable` is True when trying again later may work (rate limit, outage, timeout)."""

    def __init__(self, message: str, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


class Embedder(ABC):
    """Turns texts into vectors."""

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """One vector per text, in the same order. Raises EmbeddingError."""
