from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import APIRouter, FastAPI

from claimwise.core.api import API_PREFIX
from claimwise.core.config import get_settings
from claimwise.core.logs import configure_logging
from claimwise.core.redis_client import create_redis
from claimwise.db.database import Database
from claimwise.embeddings.openrouter_embedder import OpenRouterEmbedder
from claimwise.embeddings.qdrant_store import QdrantStore
from claimwise.modules.auth.auth_middleware import AuthMiddleware
from claimwise.modules.auth.csrf_middleware import CsrfMiddleware
from claimwise.modules.auth.dependencies import get_token_service
from claimwise.modules.auth.routes import CSRF_EXEMPT_PATHS
from claimwise.modules.auth.routes import router as auth_router
from claimwise.modules.documents.routes import router as documents_router
from claimwise.modules.retrieval.chat_model import OpenAiCompatibleChatModel
from claimwise.modules.retrieval.routes import router as ask_router
from claimwise.modules.users.routes import router as users_router
from claimwise.storage.local_storage import LocalStorage


def create_app() -> FastAPI:
    configure_logging()  # uvicorn sets up only its own loggers; without this our INFO lines are dropped
    settings = get_settings()
    database = Database(settings.database_url)  # connects on first use, not here
    # The clients for POST /ask; like the database, each connects on first use.
    redis = create_redis(settings.redis_url.get_secret_value())
    vector_store = QdrantStore(settings.qdrant_url, settings.qdrant_collection, settings.embedding_dim)
    # A question can't wait like the worker can: shorter tries, one retry, then an `error` event.
    search_embedder = OpenRouterEmbedder(
        settings.openrouter_api_key,
        settings.embedding_model,
        settings.embedding_dim,
        timeout_seconds=settings.ask_embedding_timeout_seconds,
        max_retries=1,
    )
    chat_model = OpenAiCompatibleChatModel(
        settings.chat_provider, settings.chat_api_key(), settings.chat_model, settings.chat_timeout_seconds
    )
    answer_model = OpenAiCompatibleChatModel(  # the same class, another model id (D56)
        settings.chat_provider, settings.chat_api_key(), settings.answer_model, settings.answer_timeout_seconds
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        yield
        # On shutdown: close every connection.
        await database.close()
        await redis.aclose()
        await vector_store.close()
        await search_embedder.close()
        await chat_model.close()
        await answer_model.close()

    app = FastAPI(lifespan=lifespan)
    # Only shared infrastructure lives here; each module builds its repositories and services
    # in its own dependencies.py from these.
    app.state.database = database
    # Files go under ./data (relative to the folder the app starts in, like .env); the key adds "uploads/…".
    app.state.storage = LocalStorage(Path("data"))
    app.state.redis = redis
    app.state.vector_store = vector_store
    app.state.search_embedder = search_embedder
    app.state.chat_model = chat_model
    app.state.answer_model = answer_model
    app.add_middleware(CsrfMiddleware, exempt_paths=CSRF_EXEMPT_PATHS)
    app.add_middleware(AuthMiddleware, tokens=get_token_service())
    api = APIRouter(prefix=API_PREFIX)
    api.include_router(documents_router)
    api.include_router(users_router)
    api.include_router(auth_router)
    api.include_router(ask_router)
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
