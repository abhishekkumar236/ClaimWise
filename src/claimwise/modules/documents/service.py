import hashlib
from datetime import datetime
from pathlib import Path
from typing import ClassVar
from uuid import uuid4
from zoneinfo import ZoneInfo

from claimwise.ingestion.parser import FileType
from claimwise.modules.documents.models import Document, DocumentVersion
from claimwise.modules.documents.repository import (
    DocumentRepository,
    DuplicateFileError,
)
from claimwise.modules.documents.schemas import DocumentDetail
from claimwise.storage.storage import Storage


class UploadError(Exception):
    """A file we refuse to store. `code` never changes, so clients can rely on it: "too_large", ..."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class UploadService:
    """Checks an uploaded file, saves it in storage and queues it for the ingestion worker."""

    MAX_FILE_BYTES = 20 * 1024 * 1024
    _TYPES: ClassVar[dict[str, FileType]] = {".pdf": "pdf", ".docx": "docx", ".html": "html", ".htm": "html"}

    def __init__(self, storage: Storage, documents: DocumentRepository, business_timezone: ZoneInfo) -> None:
        self._storage = storage
        self._documents = documents
        self._business_timezone = business_timezone

    async def upload(self, owner_id: int, file_name: str, content: bytes) -> DocumentDetail:
        """A new private document of `owner_id` with its file as version 1, effective from today (business time)."""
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
        version_id = uuid4()
        key = f"uploads/{version_id.hex}{extension}"
        await self._storage.save(content, key)
        document = Document(id=uuid4(), owner_id=owner_id, created_by=owner_id, title=file_name)
        version = DocumentVersion(
            id=version_id,
            document_id=document.id,
            owner_id=owner_id,
            version_number=1,
            sha256=hashlib.sha256(content).hexdigest(),
            effective_from=datetime.now(self._business_timezone).date(),
            storage_key=key,
            file_name=file_name,
            file_type=file_type,
            size_bytes=len(content),
        )
        try:
            await self._documents.add(document, version)  # the version row is the job: the worker takes it from here
        except Exception as error:
            await self._storage.delete(key)  # without a row nothing would ever process or find this file
            if isinstance(error, DuplicateFileError):
                raise UploadError("duplicate_file", "You already uploaded this file") from error
            raise
        return DocumentDetail.of(document, [version])  # same shape as GET /documents/{id}

    def _content_matches(self, file_type: FileType, content: bytes) -> bool:
        """The first bytes show what a file really is, whatever its name says."""
        if file_type == "pdf":
            return b"%PDF-" in content[:1024]  # PDF readers accept a little junk before the header
        if file_type == "docx":
            return content.startswith(b"PK\x03\x04")  # a .docx is a zip archive
        return content.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<")  # HTML starts with a tag
