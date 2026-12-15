"""Rules the documents tables enforce by themselves, whatever code writes to them (D25, D26, duplicate files)."""

import httpx
import pytest
from conftest import OpenBrowser
from fastapi import FastAPI
from helpers import add_document, build_html
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from claimwise.db.database import Database
from claimwise.modules.documents.models import Document, DocumentVersion
from claimwise.modules.documents.repository import (
    DocumentRepository,
    DuplicateFileError,
)
from claimwise.storage.dependencies import get_storage
from claimwise.storage.local_storage import LocalStorage


async def sign_up(open_browser: OpenBrowser, username: str) -> tuple[int, httpx.AsyncClient]:
    """A new user in a new browser; returns their id and the browser holding their login cookies."""
    browser = await open_browser()
    body = {"username": username, "email": f"{username}@example.com", "password": "long-enough-1"}
    response = await browser.post("/auth/signup", json=body)
    assert response.status_code == 201, response.text
    user_id: int = response.json()["id"]
    return user_id, browser


async def add_documents(database: Database, *documents: Document) -> None:
    """Straight into the table: the upload service (which checks who may share) comes later in M2."""
    async with database.sessions.begin() as session:
        session.add_all(documents)


async def test_deleting_an_account_deletes_its_private_documents_and_keeps_its_shared_ones(
    open_browser: OpenBrowser, database: Database
) -> None:
    asha_id, asha = await sign_up(open_browser, "asha")
    ravi_id, _ = await sign_up(open_browser, "ravi")
    await add_documents(
        database,
        Document(owner_id=asha_id, created_by=asha_id, title="asha's policy"),
        Document(owner_id=None, created_by=asha_id, title="master circular"),  # shared, uploaded by asha
        Document(owner_id=ravi_id, created_by=ravi_id, title="ravi's policy"),
    )

    assert (await asha.delete(f"/users/{asha_id}")).status_code == 204

    async with database.sessions() as session:
        left = {document.title: document.created_by for document in await session.scalars(select(Document))}
    # asha's private one is gone; the shared one stays without an uploader; ravi's is untouched.
    assert left == {"master circular": None, "ravi's policy": ravi_id}


async def test_deleting_an_account_also_deletes_its_documents_versions(
    app: FastAPI, open_browser: OpenBrowser, database: Database, storage: LocalStorage
) -> None:
    app.dependency_overrides[get_storage] = lambda: storage  # uploads go to a temp folder
    asha_id, asha = await sign_up(open_browser, "asha")
    upload = await asha.post("/documents", files={"file": ("policy.html", build_html(["Asha's policy"]), "text/html")})
    assert upload.status_code == 201, upload.text

    assert (await asha.delete(f"/users/{asha_id}")).status_code == 204

    async with database.sessions() as session:
        assert await session.scalar(select(func.count()).select_from(DocumentVersion)) == 0  # user -> document -> version


async def test_the_shared_library_cannot_hold_the_same_file_twice(
    repository: DocumentRepository, storage: LocalStorage
) -> None:
    content = build_html(["Master circular"])
    await add_document(repository, storage, "html", content)  # a shared document: owner_id NULL

    with pytest.raises(DuplicateFileError):  # NULLS NOT DISTINCT: two NULL owners count as the same owner
        await add_document(repository, storage, "html", content)


async def test_a_document_cannot_point_at_a_user_that_does_not_exist(database: Database) -> None:
    with pytest.raises(IntegrityError):
        await add_documents(database, Document(owner_id=999, created_by=None, title="nobody's"))
