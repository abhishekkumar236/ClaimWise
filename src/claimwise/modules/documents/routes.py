from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status

from claimwise.modules.auth.dependencies import get_identity
from claimwise.modules.documents.dependencies import (
    DocumentRepositoryDep,
    UploadServiceDep,
)
from claimwise.modules.documents.schemas import DocumentView, UploadedFile
from claimwise.modules.documents.service import UploadError, UploadService

# Every documents route needs a login (401 without one). Who may see which document comes with ownership in M2.
router = APIRouter(prefix="/documents", tags=["documents"], dependencies=[Depends(get_identity)])

_STATUS_BY_CODE = {
    "unsupported_type": status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    "too_large": status.HTTP_413_CONTENT_TOO_LARGE,
    "empty_file": status.HTTP_400_BAD_REQUEST,
    "content_mismatch": status.HTTP_400_BAD_REQUEST,
}


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_file(file: UploadFile, service: UploadServiceDep) -> UploadedFile:
    # One byte more than allowed is enough to tell the file is too big, without reading all of it.
    content = await file.read(UploadService.MAX_FILE_BYTES + 1)
    try:
        return await service.upload(file.filename or "", content)
    except UploadError as error:
        detail = {"code": error.code, "message": error.message}
        raise HTTPException(_STATUS_BY_CODE[error.code], detail=detail) from error


@router.get("/{document_id}")
async def get_document(document_id: UUID, documents: DocumentRepositoryDep) -> DocumentView:
    document = await documents.get(document_id)
    if document is None:
        detail = {"code": "document_not_found", "message": "No document with this id"}
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=detail)
    return DocumentView.model_validate(document, from_attributes=True)
