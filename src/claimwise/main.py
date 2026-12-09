from pathlib import Path

import uvicorn
from fastapi import FastAPI

from claimwise.api.upload.files_upload import router as upload_router
from claimwise.api.upload.upload_service import UploadService
from claimwise.core.config import get_settings
from claimwise.storage.local_storage import LocalStorage


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI()
    # Files go under ./data (relative to the folder the app starts in, like .env); the key adds "uploads/…".
    app.state.upload_service = UploadService(LocalStorage(Path("data")))
    app.include_router(upload_router)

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
