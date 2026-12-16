"""Tests use a separate database (claimwise_test) in the same Postgres container, and a new
Qdrant collection per test, so they never touch the data of the running app."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import AsyncExitStack
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from helpers import DIM
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from claimwise.core.config import get_settings
from claimwise.core.redis_client import create_redis
from claimwise.db.base import Base
from claimwise.db.database import Database
from claimwise.db.dependencies import get_sessions
from claimwise.embeddings.qdrant_store import QdrantStore
from claimwise.main import create_app
from claimwise.modules.auth.models import RefreshToken  # noqa: F401  (registers the table)
from claimwise.modules.documents.models import DocumentVersion  # noqa: F401  (registers the table)
from claimwise.modules.documents.repository import DocumentRepository
from claimwise.modules.users.models import User  # noqa: F401  (registers the table)
from claimwise.storage.local_storage import LocalStorage
from claimwise.workers.cpu_pool import CpuPool

TEST_DATABASE = "claimwise_test"


async def _reset_test_database(url: str) -> None:
    admin = create_async_engine(make_url(url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with admin.connect() as connection:
        exists = await connection.scalar(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": TEST_DATABASE})
        if not exists:
            await connection.execute(text(f'CREATE DATABASE "{TEST_DATABASE}"'))
    await admin.dispose()
    engine = create_async_engine(url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    await engine.dispose()


@pytest.fixture(scope="session")
def database_url() -> str:
    url = make_url(get_settings().database_url).set(database=TEST_DATABASE).render_as_string(hide_password=False)
    asyncio.run(_reset_test_database(url))
    return url


@pytest.fixture
async def database(database_url: str) -> AsyncIterator[Database]:
    database = Database(database_url)
    async with database.sessions.begin() as session:
        await session.execute(text("TRUNCATE document_versions, documents, refresh_tokens, users RESTART IDENTITY"))
    yield database
    await database.close()


@pytest.fixture
def repository(database: Database) -> DocumentRepository:
    return DocumentRepository(database.sessions)


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path)


@pytest.fixture
async def vector_store() -> AsyncIterator[QdrantStore]:
    store = QdrantStore(get_settings().qdrant_url, f"claimwise_test_{uuid4().hex[:8]}", DIM)
    await store.initialize()
    yield store
    await store.client.delete_collection(store.collection)
    await store.close()


TEST_REDIS_DB = 15  # the app uses database 0 of the same Redis


@pytest.fixture
async def redis_client() -> AsyncIterator[Redis]:
    """Redis database 15, emptied before and after each test."""
    # A database number in the URL wins over a db= argument in redis-py, so put 15 into the URL itself.
    url = urlsplit(get_settings().redis_url.get_secret_value())._replace(path=f"/{TEST_REDIS_DB}").geturl()
    client = create_redis(url)
    assert client.connection_pool.connection_kwargs["db"] == TEST_REDIS_DB  # never empty the app's database
    await client.flushdb()
    yield client
    await client.flushdb()
    await client.aclose()


@pytest.fixture(scope="session")
def cpu_pool() -> Iterator[CpuPool]:
    pool = CpuPool(cpu_percent=25)
    yield pool
    pool.close()


@pytest.fixture
def app(database: Database) -> FastAPI:
    app = create_app()
    app.dependency_overrides[get_sessions] = lambda: database.sessions  # every repository uses the test database
    return app


OpenBrowser = Callable[[], Awaitable[httpx.AsyncClient]]


@pytest.fixture
async def open_browser(app: FastAPI) -> AsyncIterator[OpenBrowser]:
    """Each call opens a client with its own cookie jar, like a separate browser. Like the web app, it copies the
    csrf_token cookie into the X-CSRF-Token header of every request, unless the test sets that header itself."""
    async with AsyncExitStack() as stack:

        async def open_one() -> httpx.AsyncClient:
            # Like the web app's API base URL: "/auth/me" goes to /api/v1/auth/me. A full URL skips it ("http://test/health").
            client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1")

            async def add_csrf_header(request: httpx.Request) -> None:
                token = client.cookies.get("csrf_token")
                if token is not None and "X-CSRF-Token" not in request.headers:
                    request.headers["X-CSRF-Token"] = token

            client.event_hooks["request"].append(add_csrf_header)
            return await stack.enter_async_context(client)

        yield open_one
