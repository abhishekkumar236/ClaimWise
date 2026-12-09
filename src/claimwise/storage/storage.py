from abc import ABC, abstractmethod


class Storage(ABC):
    """Keeps uploaded files. A key is the file's name inside the storage, e.g. "policies/a1b2c3.pdf"."""

    @abstractmethod
    async def save(self, file: bytes, key: str) -> None:
        """Store `file` under `key`, replacing any file already there."""

    @abstractmethod
    async def get(self, key: str) -> bytes:
        """The file stored under `key`. Raises FileNotFoundError if there is none."""

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Remove the file under `key`. No error if there is none."""

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """True if a file is stored under `key`."""
