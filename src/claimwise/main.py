from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import APIRouter, FastAPI

from claimwise.core.api import API_PREFIX
from claimwise.core.config import get_settings
from claimwise.db.database import Database
from claimwise.modules.auth.auth_middleware import AuthMiddleware
from claimwise.modules.auth.csrf_middleware import CsrfMiddleware
from claimwise.modules.auth.dependencies import get_token_service
from claimwise.modules.auth.routes import CSRF_EXEMPT_PATHS
from claimwise.modules.auth.routes import router as auth_router
from claimwise.modules.documents.routes import router as documents_router
from claimwise.modules.users.routes import router as users_router
from claimwise.storage.local_storage import LocalStorage


def create_app() -> FastAPI:
    settings = get_settings()
    database = Database(settings.database_url)  # connects on first use, not here

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        yield
        await database.close()  # on shutdown: close the database connections

    app = FastAPI(lifespan=lifespan)
    # Only shared infrastructure lives here; each module builds its repositories and services
    # in its own dependencies.py from these.
    app.state.database = database
    # Files go under ./data (relative to the folder the app starts in, like .env); the key adds "uploads/…".
    app.state.storage = LocalStorage(Path("data"))
    app.add_middleware(CsrfMiddleware, exempt_paths=CSRF_EXEMPT_PATHS)
    app.add_middleware(AuthMiddleware, tokens=get_token_service())
    api = APIRouter(prefix=API_PREFIX)
    api.include_router(documents_router)
    api.include_router(users_router)
    api.include_router(auth_router)
    app.include_router(api)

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
