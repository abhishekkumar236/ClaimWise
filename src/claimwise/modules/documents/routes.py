from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile, status
from pydantic import StringConstraints

from claimwise.core.pagination import Offset
from claimwise.modules.auth.dependencies import LoggedInDep, get_identity
from claimwise.modules.documents.dependencies import (
    DocumentRepositoryDep,
    UploadServiceDep,
)
from claimwise.modules.documents.repository import DocumentNotFoundError
from claimwise.modules.documents.schemas import (
    DocumentDetail,
    DocumentSummary,
    VersionView,
)
from claimwise.modules.documents.service import UploadError, UploadService
from claimwise.modules.users.models import Role

# Every documents route needs a login (401 without one). Each user sees shared documents and their own; someone else's
# document answers 404, exactly like an id that doesn't exist.
router = APIRouter(prefix="/documents", tags=["documents"], dependencies=[Depends(get_identity)])

_STATUS_BY_CODE = {
    "unsupported_type": status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    "too_large": status.HTTP_413_CONTENT_TOO_LARGE,
    "empty_file": status.HTTP_400_BAD_REQUEST,
    "content_mismatch": status.HTTP_400_BAD_REQUEST,
    "admin_required": status.HTTP_403_FORBIDDEN,
    "duplicate_file": status.HTTP_409_CONFLICT,
    "invalid_effective_date": status.HTTP_409_CONFLICT,
}
_NOT_FOUND = {"code": "document_not_found", "message": "No document with this id"}

# Spaces around a title are dropped; then 1-200 characters (D27). An empty form field counts as "not sent".
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# "2026-04-01". Empty or missing: today in India time (D22).
EffectiveFrom = Annotated[date | None, Form(description="First day this version applies, e.g. 2026-04-01")]


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile,
    me: LoggedInDep,
    service: UploadServiceDep,
    title: Annotated[Title | None, Form(description="Default: the file name")] = None,
    effective_from: EffectiveFrom = None,
    shared: Annotated[bool, Form(description="true: in the shared library, for every user (admins only)")] = False,
) -> DocumentDetail:
    """A new document with this file as version 1 (status queued). Private to you unless `shared`."""
    # One byte more than allowed is enough to tell the file is too big, without reading all of it.
    content = await file.read(UploadService.MAX_FILE_BYTES + 1)
    try:
        return await service.upload(
            me.user_id,
            file.filename or "",
            content,
            is_admin=me.role == Role.ADMIN,
            title=title,
            effective_from=effective_from,
            shared=shared,
        )
    except UploadError as error:
        raise _http_error(error) from error


@router.post("/{document_id}/versions", status_code=status.HTTP_201_CREATED)
async def upload_version(
    document_id: UUID,
    file: UploadFile,
    me: LoggedInDep,
    service: UploadServiceDep,
    effective_from: EffectiveFrom = None,
) -> VersionView:
    """A new version of one of your documents, or of a shared one (admins). It must start after the newest version."""
    content = await file.read(UploadService.MAX_FILE_BYTES + 1)
    try:
        return await service.add_version(
            document_id,
            me.user_id,
            file.filename or "",
            content,
            is_admin=me.role == Role.ADMIN,
            effective_from=effective_from,
        )
    except DocumentNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND) from error
    except UploadError as error:
        raise _http_error(error) from error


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


def _http_error(error: UploadError) -> HTTPException:
    detail: dict[str, str] = {"code": error.code, "message": error.message}
    if error.document_id is not None:
        detail["document_id"] = str(error.document_id)  # duplicate_file: where the file already is
    return HTTPException(_STATUS_BY_CODE[error.code], detail=detail)
