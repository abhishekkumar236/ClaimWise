"""Tests use a separate database (claimwise_test) in the same Postgres container, and a new
Qdrant collection per test, so they never touch the data of the running app."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from helpers import DIM
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from claimwise.core.config import get_settings
from claimwise.db.base import Base
from claimwise.db.database import Database
from claimwise.embeddings.qdrant_store import QdrantStore
from claimwise.modules.auth.models import RefreshToken  # noqa: F401  (registers the table)
from claimwise.modules.documents.models import Document  # noqa: F401  (registers the table)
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
        await session.execute(text("TRUNCATE documents, refresh_tokens, users RESTART IDENTITY"))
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


@pytest.fixture(scope="session")
def cpu_pool() -> Iterator[CpuPool]:
    pool = CpuPool(cpu_percent=25)
    yield pool
    pool.close()
