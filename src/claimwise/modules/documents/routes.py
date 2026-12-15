from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, status

from claimwise.core.pagination import Offset
from claimwise.modules.auth.dependencies import LoggedInDep, get_identity
from claimwise.modules.documents.dependencies import (
    DocumentRepositoryDep,
    UploadServiceDep,
)
from claimwise.modules.documents.schemas import DocumentDetail, DocumentSummary
from claimwise.modules.documents.service import UploadError, UploadService

# Every documents route needs a login (401 without one). Each user sees shared documents and their own; someone else's
# document answers 404, exactly like an id that doesn't exist.
router = APIRouter(prefix="/documents", tags=["documents"], dependencies=[Depends(get_identity)])

_STATUS_BY_CODE = {
    "unsupported_type": status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    "too_large": status.HTTP_413_CONTENT_TOO_LARGE,
    "empty_file": status.HTTP_400_BAD_REQUEST,
    "content_mismatch": status.HTTP_400_BAD_REQUEST,
    "duplicate_file": status.HTTP_409_CONFLICT,
}
_NOT_FOUND = {"code": "document_not_found", "message": "No document with this id"}


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_file(file: UploadFile, me: LoggedInDep, service: UploadServiceDep) -> DocumentDetail:
    """A new private document owned by the caller, with this file as version 1 (status queued)."""
    # One byte more than allowed is enough to tell the file is too big, without reading all of it.
    content = await file.read(UploadService.MAX_FILE_BYTES + 1)
    try:
        return await service.upload(me.user_id, file.filename or "", content)
    except UploadError as error:
        detail = {"code": error.code, "message": error.message}
        raise HTTPException(_STATUS_BY_CODE[error.code], detail=detail) from error


@router.get("")
async def list_documents(
    me: LoggedInDep,
    documents: DocumentRepositoryDep,
    offset: Offset = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[DocumentSummary]:
    """Shared documents and your own, newest first, each with its latest version."""
    page = await documents.list_visible(me.user_id, offset, limit)
    return [DocumentSummary.of(document, latest_version) for document, latest_version in page]


@router.get("/{document_id}")
async def get_document(document_id: UUID, me: LoggedInDep, documents: DocumentRepositoryDep) -> DocumentDetail:
    """The document with all its versions and their processing status."""
    found = await documents.get_visible(document_id, me.user_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    document, versions = found
    return DocumentDetail.of(document, versions)
