from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from helpers import build_pdf, policy_lines

from claimwise.main import create_app
from claimwise.modules.documents.dependencies import get_document_repository
from claimwise.modules.documents.models import Document
from claimwise.modules.documents.repository import DocumentRepository
from claimwise.modules.documents.service import UploadService
from claimwise.storage.dependencies import get_storage
from claimwise.storage.local_storage import LocalStorage


@pytest.fixture
async def client(repository: DocumentRepository, storage: LocalStorage) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    # The test database and a temp folder instead of the app's.
    app.dependency_overrides[get_document_repository] = lambda: repository
    app.dependency_overrides[get_storage] = lambda: storage
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_upload_queues_the_document_and_status_shows_it(
    client: httpx.AsyncClient, storage: LocalStorage
) -> None:
    pdf = build_pdf(policy_lines(5))
    response = await client.post("/upload", files={"file": ("policy.pdf", pdf, "application/pdf")})

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "queued" and body["file_type"] == "pdf"
    assert await storage.get(body["key"]) == pdf

    status = await client.get(f"/documents/{body['document_id']}")
    assert status.status_code == 200
    view = status.json()
    assert (view["status"], view["attempts"], view["chunk_count"], view["error_code"]) == ("queued", 0, None, None)
    assert view["file_name"] == "policy.pdf" and view["size_bytes"] == len(pdf)


async def test_unknown_document_is_404_and_a_bad_id_is_422(client: httpx.AsyncClient) -> None:
    missing = await client.get(f"/documents/{uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "document_not_found"
    assert (await client.get("/documents/not-a-uuid")).status_code == 422


async def test_refused_upload_creates_no_document(client: httpx.AsyncClient, tmp_path: Path) -> None:
    response = await client.post("/upload", files={"file": ("virus.exe", b"MZ...", "application/octet-stream")})
    assert response.status_code == 415
    assert not any(tmp_path.rglob("*.*"))


class BrokenRepository(DocumentRepository):
    def __init__(self) -> None:
        pass

    async def add(self, document: Document) -> None:
        raise ConnectionError("database is down")


async def test_file_is_removed_when_the_document_row_cannot_be_saved(tmp_path: Path) -> None:
    service = UploadService(LocalStorage(tmp_path), BrokenRepository())

    with pytest.raises(ConnectionError):
        await service.upload("policy.pdf", build_pdf(policy_lines(2)))

    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []
