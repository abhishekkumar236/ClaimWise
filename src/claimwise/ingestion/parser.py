from abc import ABC, abstractmethod
from typing import Literal

FileType = Literal["pdf", "docx", "html"]


class Parser(ABC):
    """Reads a document's bytes (local file, upload or scraped page) and returns its text."""

    @abstractmethod
    def parse(self, content: bytes) -> str:
        """All readable text in the document, in reading order."""
