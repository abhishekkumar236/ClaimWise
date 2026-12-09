from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status

from claimwise.api.upload.upload_service import UploadedFile, UploadError, UploadService

router = APIRouter(tags=["files"])

_STATUS_BY_CODE = {
    "unsupported_type": status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    "too_large": status.HTTP_413_CONTENT_TOO_LARGE,
    "empty_file": status.HTTP_400_BAD_REQUEST,
    "content_mismatch": status.HTTP_400_BAD_REQUEST,
}


def get_upload_service(request: Request) -> UploadService:
    """The one UploadService made in create_app()."""
    service: UploadService = request.app.state.upload_service
    return service


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile, service: Annotated[UploadService, Depends(get_upload_service)]
) -> UploadedFile:
    # One byte more than allowed is enough to tell the file is too big, without reading all of it.
    content = await file.read(UploadService.MAX_FILE_BYTES + 1)
    try:
        return await service.upload(file.filename or "", content)
    except UploadError as error:
        detail = {"code": error.code, "message": error.message}
        raise HTTPException(_STATUS_BY_CODE[error.code], detail=detail) from error
