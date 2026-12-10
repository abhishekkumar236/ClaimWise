from pathlib import Path
from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel

from claimwise.documents.document import Document, DocumentStatus
from claimwise.documents.document_repository import DocumentRepository
from claimwise.ingestion.parser import FileType
from claimwise.storage.storage import Storage


class UploadError(Exception):
    """A file we refuse to store. `code` never changes, so clients can rely on it: "too_large", ..."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class UploadedFile(BaseModel):
    document_id: UUID  # use it to follow processing: GET /documents/{document_id}
    status: DocumentStatus
    key: str  # where the file lives in storage; use it to read the file later
    file_name: str  # the name the user's file had, for display only
    file_type: FileType
    size_bytes: int


class UploadService:
    """Checks an uploaded file, saves it in storage and queues it for the ingestion worker."""

    MAX_FILE_BYTES = 20 * 1024 * 1024
    _TYPES: ClassVar[dict[str, FileType]] = {".pdf": "pdf", ".docx": "docx", ".html": "html", ".htm": "html"}

    def __init__(self, storage: Storage, documents: DocumentRepository) -> None:
        self._storage = storage
        self._documents = documents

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
        document_id = uuid4()
        key = f"uploads/{document_id.hex}{extension}"
        await self._storage.save(content, key)
        document = Document(
            id=document_id, storage_key=key, file_name=file_name, file_type=file_type, size_bytes=len(content)
        )
        try:
            await self._documents.add(document)  # the row is the job: the worker picks it up from here
        except Exception:
            await self._storage.delete(key)  # without a row nothing would ever process or find this file
            raise
        return UploadedFile(
            document_id=document_id,
            status=DocumentStatus.QUEUED,
            key=key,
            file_name=file_name,
            file_type=file_type,
            size_bytes=len(content),
        )

    def _content_matches(self, file_type: FileType, content: bytes) -> bool:
        """The first bytes show what a file really is, whatever its name says."""
        if file_type == "pdf":
            return b"%PDF-" in content[:1024]  # PDF readers accept a little junk before the header
        if file_type == "docx":
            return content.startswith(b"PK\x03\x04")  # a .docx is a zip archive
        return content.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<")  # HTML starts with a tag
