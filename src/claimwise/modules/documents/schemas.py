from datetime import date, datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from claimwise.modules.documents.models import Document, DocumentStatus, DocumentVersion


class VersionView(BaseModel):
    """One file of a document and how far its processing got."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_number: int  # 1, 2, 3, ... within the document
    file_name: str  # the name the user's file had, for display only
    file_type: str
    size_bytes: int
    status: DocumentStatus  # queued -> processing -> ready | failed (queued again while waiting to retry)
    attempts: int
    chunk_count: int | None
    error_code: str | None  # stable: parse_failed, no_text, embedding_failed, ...
    error_message: str | None
    effective_from: date
    effective_to: date | None  # empty while it is the newest version
    created_at: datetime
    updated_at: datetime


class _DocumentFields(BaseModel):
    """What the list and the detail page both show about a document."""

    id: UUID
    title: str
    shared: bool  # true: in the shared library, visible to every user; false: your own private document
    created_at: datetime
    updated_at: datetime

    @staticmethod
    def _fields(document: Document) -> dict[str, object]:
        return {
            "id": document.id,
            "title": document.title,
            "shared": document.owner_id is None,  # owner_id itself is never shown
            "created_at": document.created_at,
            "updated_at": document.updated_at,
        }


class DocumentSummary(_DocumentFields):
    """One item of GET /documents."""

    latest_version: VersionView | None  # the highest version number; null only for a document without versions

    @classmethod
    def of(cls, document: Document, latest_version: DocumentVersion | None) -> Self:
        return cls.model_validate({**cls._fields(document), "latest_version": latest_version})


class DocumentDetail(_DocumentFields):
    """GET /documents/{id}, and the answer to an upload."""

    versions: list[VersionView]  # version 1 first

    @classmethod
    def of(cls, document: Document, versions: list[DocumentVersion]) -> Self:
        return cls.model_validate({**cls._fields(document), "versions": versions})
