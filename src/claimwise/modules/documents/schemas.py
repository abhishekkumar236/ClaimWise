from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from claimwise.ingestion.parser import FileType
from claimwise.modules.documents.models import DocumentStatus


class UploadedFile(BaseModel):
    document_id: UUID  # use it to follow processing: GET /api/v1/documents/{document_id}
    status: DocumentStatus
    key: str  # where the file lives in storage; use it to read the file later
    file_name: str  # the name the user's file had, for display only
    file_type: FileType
    size_bytes: int


class DocumentView(BaseModel):
    id: UUID
    file_name: str
    file_type: str
    size_bytes: int
    status: DocumentStatus  # queued -> processing -> ready | failed (queued again while waiting to retry)
    attempts: int
    chunk_count: int | None
    error_code: str | None  # stable: parse_failed, no_text, embedding_failed, ...
    error_message: str | None
    created_at: datetime
    updated_at: datetime
