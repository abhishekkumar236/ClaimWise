from pathlib import Path
from typing import ClassVar, Literal
from uuid import uuid4

from pydantic import BaseModel

from claimwise.storage.storage import Storage

FileType = Literal["pdf", "docx", "html"]


class UploadError(Exception):
    """A file we refuse to store. `code` never changes, so clients can rely on it: "too_large", ..."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class UploadedFile(BaseModel):
    key: str  # where the file lives in storage; use it to read the file later
    file_name: str  # the name the user's file had, for display only
    file_type: FileType
    size_bytes: int


class UploadService:
    """Checks an uploaded file and saves it in storage under a new unique key."""

    MAX_FILE_BYTES = 20 * 1024 * 1024
    _TYPES: ClassVar[dict[str, FileType]] = {".pdf": "pdf", ".docx": "docx", ".html": "html", ".htm": "html"}

    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    async def upload(self, file_name: str, content: bytes) -> UploadedFile:
        extension = Path(file_name).suffix.lower()
        file_type = self._TYPES.get(extension)
        if file_type is None:
            raise UploadError("unsupported_type", "Only PDF, DOCX and HTML files are accepted")
        if not content:
            raise UploadError("empty_file", "The file is empty")
        if len(content) > self.MAX_FILE_BYTES:
            raise UploadError("too_large", f"A file can be at most {self.MAX_FILE_BYTES // (1024 * 1024)} MB")
        if not self._content_matches(file_type, content):
            raise UploadError("content_mismatch", f"The file is not a real {file_type.upper()} file")

        # A new key per upload, never the user's file name: names clash between users and can contain "../".
        key = f"uploads/{uuid4().hex}{extension}"
        await self._storage.save(content, key)
        return UploadedFile(key=key, file_name=file_name, file_type=file_type, size_bytes=len(content))

    def _content_matches(self, file_type: FileType, content: bytes) -> bool:
        """The first bytes show what a file really is, whatever its name says."""
        if file_type == "pdf":
            return b"%PDF-" in content[:1024]  # PDF readers accept a little junk before the header
        if file_type == "docx":
            return content.startswith(b"PK\x03\x04")  # a .docx is a zip archive
        return content.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<")  # HTML starts with a tag
