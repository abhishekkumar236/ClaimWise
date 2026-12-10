from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from claimwise.documents.document import DocumentStatus
from claimwise.documents.document_repository import DocumentRepository

router = APIRouter(tags=["documents"])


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


def get_documents(request: Request) -> DocumentRepository:
    """The one DocumentRepository made in create_app()."""
    documents: DocumentRepository = request.app.state.documents
    return documents


@router.get("/documents/{document_id}")
async def get_document(
    document_id: UUID, documents: Annotated[DocumentRepository, Depends(get_documents)]
) -> DocumentView:
    document = await documents.get(document_id)
    if document is None:
        detail = {"code": "document_not_found", "message": "No document with this id"}
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=detail)
    return DocumentView.model_validate(document, from_attributes=True)
