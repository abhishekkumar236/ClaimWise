from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from conftest import OpenBrowser
from fastapi import FastAPI
from helpers import build_pdf, policy_lines

from claimwise.modules.documents.models import Document
from claimwise.modules.documents.repository import DocumentRepository
from claimwise.modules.documents.service import UploadService
from claimwise.storage.dependencies import get_storage
from claimwise.storage.local_storage import LocalStorage

PASSWORD = "long-enough-1"


@pytest.fixture
async def browser(app: FastAPI, open_browser: OpenBrowser, storage: LocalStorage) -> httpx.AsyncClient:
    """Asha's browser, logged in. Uploads go to a temp folder instead of ./data."""
    app.dependency_overrides[get_storage] = lambda: storage
    browser = await open_browser()
    body = {"username": "asha", "email": "asha@example.com", "password": PASSWORD}
    assert (await browser.post("/auth/signup", json=body)).status_code == 201
    return browser


def pdf_upload(name: str = "policy.pdf") -> dict[str, tuple[str, bytes, str]]:
    return {"file": (name, build_pdf(policy_lines(2)), "application/pdf")}


def stored_files(folder: Path) -> list[Path]:
    return [path for path in folder.rglob("*") if path.is_file()]


async def test_upload_queues_the_document_and_status_shows_it(browser: httpx.AsyncClient, storage: LocalStorage) -> None:
    pdf = build_pdf(policy_lines(5))
    response = await browser.post("/documents", files={"file": ("policy.pdf", pdf, "application/pdf")})

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "queued" and body["file_type"] == "pdf"
    assert await storage.get(body["key"]) == pdf

    status = await browser.get(f"/documents/{body['document_id']}")
    assert status.status_code == 200
    view = status.json()
    assert (view["status"], view["attempts"], view["chunk_count"], view["error_code"]) == ("queued", 0, None, None)
    assert view["file_name"] == "policy.pdf" and view["size_bytes"] == len(pdf)


async def test_unknown_document_is_404_and_a_bad_id_is_422(browser: httpx.AsyncClient) -> None:
    missing = await browser.get(f"/documents/{uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "document_not_found"
    assert (await browser.get("/documents/not-a-uuid")).status_code == 422


async def test_refused_upload_creates_no_document(browser: httpx.AsyncClient, tmp_path: Path) -> None:
    response = await browser.post("/documents", files={"file": ("virus.exe", b"MZ...", "application/octet-stream")})
    assert response.status_code == 415
    assert stored_files(tmp_path) == []


@pytest.mark.parametrize(("cookie", "code"), [(None, "not_authenticated"), ("not-a-jwt", "invalid_token")])
async def test_without_a_valid_login_upload_and_status_are_401_and_nothing_is_stored(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, tmp_path: Path, cookie: str | None, code: str
) -> None:
    document_id = (await browser.post("/documents", files=pdf_upload())).json()["document_id"]
    stranger = await open_browser()
    # A login cookie, even a bad one, turns on the CSRF check, so send a matching pair to reach the login check.
    headers = {} if cookie is None else {"Cookie": f"access_token={cookie}; csrf_token=t", "X-CSRF-Token": "t"}

    upload = await stranger.post("/documents", files=pdf_upload("other.pdf"), headers=headers)
    status = await stranger.get(f"/documents/{document_id}", headers=headers)

    assert (upload.status_code, status.status_code) == (401, 401)
    assert upload.json()["detail"]["code"] == status.json()["detail"]["code"] == code
    assert len(stored_files(tmp_path)) == 1  # only Asha's file


async def test_an_upload_without_the_csrf_header_is_403_and_stores_nothing(
    browser: httpx.AsyncClient, tmp_path: Path
) -> None:
    browser.event_hooks["request"].clear()  # what a forged upload from another website looks like

    response = await browser.post("/documents", files=pdf_upload())

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"
    assert stored_files(tmp_path) == []


class BrokenRepository(DocumentRepository):
    def __init__(self) -> None:
        pass

    async def add(self, document: Document) -> None:
        raise ConnectionError("database is down")


async def test_file_is_removed_when_the_document_row_cannot_be_saved(tmp_path: Path) -> None:
    service = UploadService(LocalStorage(tmp_path), BrokenRepository())

    with pytest.raises(ConnectionError):
        await service.upload("policy.pdf", build_pdf(policy_lines(2)))

    assert stored_files(tmp_path) == []
