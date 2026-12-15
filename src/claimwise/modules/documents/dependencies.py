from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends

from claimwise.core.config import get_settings
from claimwise.db.dependencies import SessionsDep
from claimwise.modules.documents.repository import DocumentRepository
from claimwise.modules.documents.service import UploadService
from claimwise.storage.dependencies import StorageDep


def get_document_repository(sessions: SessionsDep) -> DocumentRepository:
    return DocumentRepository(sessions)


DocumentRepositoryDep = Annotated[DocumentRepository, Depends(get_document_repository)]


def get_upload_service(storage: StorageDep, documents: DocumentRepositoryDep) -> UploadService:
    return UploadService(storage, documents, ZoneInfo(get_settings().business_timezone))


UploadServiceDep = Annotated[UploadService, Depends(get_upload_service)]
