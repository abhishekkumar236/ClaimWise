import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import ClassVar
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from claimwise.ingestion.parser import FileType
from claimwise.modules.documents.models import Document, DocumentStatus, DocumentVersion
from claimwise.modules.documents.repository import (
    DocumentRepository,
    DuplicateFileError,
)
from claimwise.modules.documents.schemas import DocumentDetail, VersionView
from claimwise.storage.storage import Storage


class UploadError(Exception):
    """A file we refuse to store. `code` never changes, so clients can rely on it: "too_large", ...
    `document_id` is set only for "duplicate_file": the document that already holds the file."""

    def __init__(self, code: str, message: str, document_id: UUID | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.document_id = document_id


@dataclass(frozen=True)
class _CheckedFile:
    """An uploaded file that passed every check, and where it will be stored."""

    name: str  # the user's file name, for display only
    type: FileType
    content: bytes
    version_id: UUID  # the version this file becomes
    # Named after the version, never after the user's file: names clash between users and can contain "../".
    key: str


class UploadService:
    """Checks uploaded files, saves them in storage and queues them for the ingestion worker:
    a new document with its first version, or a new version of an existing document."""

    MAX_FILE_BYTES = 20 * 1024 * 1024
    _TYPES: ClassVar[dict[str, FileType]] = {".pdf": "pdf", ".docx": "docx", ".html": "html", ".htm": "html"}

    def __init__(self, storage: Storage, documents: DocumentRepository, business_timezone: ZoneInfo) -> None:
        self._storage = storage
        self._documents = documents
        self._business_timezone = business_timezone

    async def upload(
        self,
        uploader_id: int,
        file_name: str,
        content: bytes,
        *,
        is_admin: bool = False,
        title: str | None = None,
        effective_from: date | None = None,
        shared: bool = False,
    ) -> DocumentDetail:
        """A new document with this file as version 1: private to the uploader, or in the shared library when
        `shared` (admins only). Defaults: title = the file name, effective_from = today in business time."""
        if shared and not is_admin:
            raise UploadError("admin_required", "Only admins can add shared documents")
        file = self._check(file_name, content)
        document = Document(
            id=uuid4(),
            owner_id=None if shared else uploader_id,  # no owner = shared (D16)
            created_by=uploader_id,
            title=title or file.name,
        )
        version = self._new_version(file, document, 1, effective_from or self._today())
        await self._save(file, lambda: self._documents.add(document, version))
        return DocumentDetail.of(document, [version])  # same shape as GET /documents/{id}

    async def add_version(
        self,
        document_id: UUID,
        uploader_id: int,
        file_name: str,
        content: bytes,
        *,
        is_admin: bool = False,
        effective_from: date | None = None,
    ) -> VersionView:
        """A new version of a document the uploader can see (else DocumentNotFoundError). Shared documents take new
        versions from admins only. effective_from (default today) must be later than every version's that hasn't
        failed, so the versions' dates always run in the same order as their numbers."""
        file = self._check(file_name, content)
        starts = effective_from or self._today()

        def build(document: Document, versions: list[DocumentVersion]) -> DocumentVersion:
            # Runs inside the repository's transaction with the document row locked: `versions` can't change until
            # this version is saved, so the number and the date check can't race with another upload.
            if document.owner_id is None and not is_admin:
                raise UploadError("admin_required", "Only admins can add versions to shared documents")
            # A failed version never becomes searchable, so its date doesn't block a replacement.
            newest_start = max((v.effective_from for v in versions if v.status != DocumentStatus.FAILED), default=None)
            if newest_start is not None and starts <= newest_start:
                raise UploadError(
                    "invalid_effective_date",
                    f"effective_from must be after {newest_start.isoformat()}, when the newest version starts",
                )
            number = max((v.version_number for v in versions), default=0) + 1  # numbers of failed ones aren't reused
            return self._new_version(file, document, number, starts)

        version = await self._save(file, lambda: self._documents.add_version(document_id, uploader_id, build))
        return VersionView.model_validate(version)

    async def _save[T](self, file: _CheckedFile, record: Callable[[], Awaitable[T]]) -> T:
        """Stores the file, then runs `record`, which writes its rows (the version row is the worker's job).
        If `record` fails for any reason, the file is deleted again: without a row nothing would ever process or
        find it. A duplicate becomes UploadError("duplicate_file") with the document that holds the file."""
        await self._storage.save(file.content, file.key)
        try:
            return await record()
        except Exception as error:
            await self._storage.delete(file.key)
            if isinstance(error, DuplicateFileError):
                raise UploadError("duplicate_file", "This file is already uploaded", error.document_id) from error
            raise

    def _check(self, file_name: str, content: bytes) -> _CheckedFile:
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
        version_id = uuid4()
        return _CheckedFile(file_name, file_type, content, version_id, f"uploads/{version_id.hex}{extension}")

    def _new_version(self, file: _CheckedFile, document: Document, number: int, effective_from: date) -> DocumentVersion:
        return DocumentVersion(
            id=file.version_id,
            document_id=document.id,
            owner_id=document.owner_id,  # copied for the duplicate rule (unique owner_id + sha256)
            version_number=number,
            sha256=hashlib.sha256(file.content).hexdigest(),
            effective_from=effective_from,
            storage_key=file.key,
            file_name=file.name,
            file_type=file.type,
            size_bytes=len(file.content),
        )

    def _today(self) -> date:
        """Today's date where the business is (India), not the server's: a server in UTC is still on yesterday
        until 05:30 India time."""
        return datetime.now(self._business_timezone).date()

    def _content_matches(self, file_type: FileType, content: bytes) -> bool:
        """The first bytes show what a file really is, whatever its name says."""
        if file_type == "pdf":
            return b"%PDF-" in content[:1024]  # PDF readers accept a little junk before the header
        if file_type == "docx":
            return content.startswith(b"PK\x03\x04")  # a .docx is a zip archive
        return content.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<")  # HTML starts with a tag
