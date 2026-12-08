from abc import ABC, abstractmethod


class Embedder(ABC):
    """Turns texts into vectors."""

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """One vector per text, in the same order."""
