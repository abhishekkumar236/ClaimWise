from collections.abc import AsyncGenerator 
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from claimwise.api.documents.documents_router import router as documents_router
from claimwise.api.upload.files_upload import router as upload_router
from claimwise.api.upload.upload_service import UploadService
from claimwise.core.config import get_settings
from claimwise.db.database import Database
from claimwise.documents.document_repository import DocumentRepository
from claimwise.storage.local_storage import LocalStorage


def create_app() -> FastAPI:
    settings = get_settings()
    database = Database(settings.database_url)  # connects on first use, not here

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        yield
        await database.close()  # on shutdown: close the database connections

    app = FastAPI(lifespan=lifespan)
    documents = DocumentRepository(database.sessions)
    app.state.documents = documents
    # Files go under ./data (relative to the folder the app starts in, like .env); the key adds "uploads/…".
    app.state.upload_service = UploadService(LocalStorage(Path("data")), documents)
    app.include_router(upload_router)
    app.include_router(documents_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "app_name": settings.app_name}

    return app


def main() -> None:
    # factory=True: uvicorn calls create_app() itself, so importing this module has no side effects.
    uvicorn.run(
        "claimwise.main:create_app",
        factory=True,
        port=8000,
        reload=True,
    )
