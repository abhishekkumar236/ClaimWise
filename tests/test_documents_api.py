import asyncio
import hashlib
from datetime import date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import OpenBrowser
from fastapi import FastAPI
from helpers import add_document, build_html, build_pdf, policy_lines
from sqlalchemy import func, select

from claimwise.core.password_hasher import PasswordHasher
from claimwise.db.database import Database
from claimwise.modules.documents.models import Document, DocumentVersion
from claimwise.modules.documents.repository import DocumentRepository
from claimwise.modules.documents.service import UploadService
from claimwise.modules.users.admin_cli import AdminCli
from claimwise.modules.users.repository import UserRepository
from claimwise.modules.users.service import UserService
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


async def test_upload_answers_the_document_with_version_1_queued_and_get_shows_the_same(
    browser: httpx.AsyncClient, tmp_path: Path
) -> None:
    pdf = build_pdf(policy_lines(5))
    response = await browser.post("/documents", files={"file": ("policy.pdf", pdf, "application/pdf")})

    assert response.status_code == 201
    body = response.json()
    assert (body["title"], body["shared"]) == ("policy.pdf", False)
    [version] = body["versions"]
    assert (version["version_number"], version["status"], version["attempts"]) == (1, "queued", 0)
    assert (version["chunk_count"], version["error_code"], version["effective_to"]) == (None, None, None)
    assert (version["file_name"], version["file_type"], version["size_bytes"]) == ("policy.pdf", "pdf", len(pdf))
    assert [path.read_bytes() for path in stored_files(tmp_path)] == [pdf]

    shown = await browser.get(f"/documents/{body['id']}")
    assert shown.status_code == 200
    assert shown.json() == body  # one shape for the upload's answer and the status page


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
    document_id = (await browser.post("/documents", files=pdf_upload())).json()["id"]
    stranger = await open_browser()
    # A login cookie, even a bad one, turns on the CSRF check, so send a matching pair to reach the login check.
    headers = {} if cookie is None else {"Cookie": f"access_token={cookie}; csrf_token=t", "X-CSRF-Token": "t"}

    upload = await stranger.post("/documents", files=pdf_upload("other.pdf"), headers=headers)
    status = await stranger.get(f"/documents/{document_id}", headers=headers)
    listing = await stranger.get("/documents", headers=headers)

    assert (upload.status_code, status.status_code, listing.status_code) == (401, 401, 401)
    assert {response.json()["detail"]["code"] for response in (upload, status, listing)} == {code}
    assert len(stored_files(tmp_path)) == 1  # only Asha's file


async def test_an_upload_without_the_csrf_header_is_403_and_stores_nothing(
    browser: httpx.AsyncClient, tmp_path: Path
) -> None:
    browser.event_hooks["request"].clear()  # what a forged upload from another website looks like

    response = await browser.post("/documents", files=pdf_upload())

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"
    assert stored_files(tmp_path) == []


# --- documents, version 1 and the duplicate rule (M2 step 3) ------------------------------------------------------


def india_today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


async def test_an_upload_is_a_private_document_of_the_uploader_with_the_file_as_version_1(
    browser: httpx.AsyncClient, database: Database
) -> None:
    pdf = build_pdf(policy_lines(3))
    asha_id = (await browser.get("/auth/me")).json()["id"]
    before = india_today()

    response = await browser.post("/documents", files={"file": ("policy.pdf", pdf, "application/pdf")})

    assert response.status_code == 201, response.text
    async with database.sessions() as session:
        version = await session.get_one(DocumentVersion, UUID(response.json()["versions"][0]["id"]))
        document = await session.get_one(Document, version.document_id)
    assert (document.owner_id, document.created_by, document.title) == (asha_id, asha_id, "policy.pdf")
    assert (version.owner_id, version.version_number, version.effective_to) == (asha_id, 1, None)
    assert version.sha256 == hashlib.sha256(pdf).hexdigest()
    assert version.effective_from in {before, india_today()}  # the date can turn over during the request


async def test_the_same_file_twice_is_409_and_the_second_copy_is_not_kept(
    browser: httpx.AsyncClient, tmp_path: Path
) -> None:
    pdf = build_pdf(policy_lines(3))
    first = await browser.post("/documents", files={"file": ("policy.pdf", pdf, "application/pdf")})
    again = await browser.post("/documents", files={"file": ("renamed.pdf", pdf, "application/pdf")})

    assert (first.status_code, again.status_code) == (201, 409)
    assert again.json()["detail"]["code"] == "duplicate_file"
    assert len(stored_files(tmp_path)) == 1


async def test_two_users_may_each_upload_the_same_file(browser: httpx.AsyncClient, open_browser: OpenBrowser) -> None:
    pdf = build_pdf(policy_lines(3))
    ravi = await open_browser()
    body = {"username": "ravi", "email": "ravi@example.com", "password": PASSWORD}
    assert (await ravi.post("/auth/signup", json=body)).status_code == 201

    asha_upload = await browser.post("/documents", files={"file": ("policy.pdf", pdf, "application/pdf")})
    ravi_upload = await ravi.post("/documents", files={"file": ("policy.pdf", pdf, "application/pdf")})

    assert (asha_upload.status_code, ravi_upload.status_code) == (201, 201)


async def test_the_same_file_five_times_at_once_is_stored_once(
    browser: httpx.AsyncClient, database: Database, tmp_path: Path
) -> None:
    pdf = build_pdf(policy_lines(3))

    responses = await asyncio.gather(
        *(browser.post("/documents", files={"file": (f"copy{n}.pdf", pdf, "application/pdf")}) for n in range(5))
    )

    assert sorted(response.status_code for response in responses) == [201, 409, 409, 409, 409]
    async with database.sessions() as session:
        counts = [await session.scalar(select(func.count()).select_from(table)) for table in (Document, DocumentVersion)]
    assert counts == [1, 1]  # the losers' documents were rolled back with their versions
    assert len(stored_files(tmp_path)) == 1


# --- reading: shared documents and your own, nobody else's (M2 step A) ----------------------------------------------


async def sign_up(open_browser: OpenBrowser, username: str) -> httpx.AsyncClient:
    browser = await open_browser()
    body = {"username": username, "email": f"{username}@example.com", "password": PASSWORD}
    assert (await browser.post("/auth/signup", json=body)).status_code == 201
    return browser


async def upload(browser: httpx.AsyncClient, name: str) -> dict[str, Any]:
    """Uploads a small HTML file named `<name>.html` (its text is the name, so every name gives a different file)."""
    response = await browser.post("/documents", files={"file": (f"{name}.html", build_html([name]), "text/html")})
    assert response.status_code == 201, response.text
    document: dict[str, Any] = response.json()
    return document


async def add_shared_document(repository: DocumentRepository, storage: LocalStorage) -> str:
    """Straight into the tables: uploading shared documents (admins) comes in a later step of M2. Returns its id."""
    version = await repository.get(await add_document(repository, storage, "html", build_html(["Master circular"])))
    assert version is not None
    return str(version.document_id)


async def add_version(database: Database, document: dict[str, Any], owner_id: int, number: int) -> None:
    """Straight into the table: uploading a new version comes in a later step of M2."""
    content = f"version {number}".encode()
    async with database.sessions.begin() as session:
        session.add(
            DocumentVersion(
                id=uuid4(),
                document_id=UUID(document["id"]),
                owner_id=owner_id,
                version_number=number,
                sha256=hashlib.sha256(content).hexdigest(),
                effective_from=date(2027, 1, 1),
                storage_key=f"uploads/{uuid4().hex}.html",
                file_name=f"v{number}.html",
                file_type="html",
                size_bytes=len(content),
            )
        )


def titles(response: httpx.Response) -> list[str]:
    return [document["title"] for document in response.json()]


async def test_someone_elses_private_document_is_404_like_an_unknown_id_and_not_listed(
    browser: httpx.AsyncClient, open_browser: OpenBrowser
) -> None:
    ravis = await upload(await sign_up(open_browser, "ravi"), "ravi-policy")

    response = await browser.get(f"/documents/{ravis['id']}")
    unknown = await browser.get(f"/documents/{uuid4()}")

    assert (response.status_code, response.json()) == (404, unknown.json())  # nothing tells the two apart
    assert (await browser.get("/documents")).json() == []


async def test_an_admin_cannot_read_a_users_private_document_either(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, database: Database
) -> None:
    ashas = await upload(browser, "asha-policy")
    admin = await sign_up(open_browser, "root")
    cli = AdminCli(UserService(UserRepository(database.sessions), PasswordHasher()), access_token_minutes=15)
    assert await cli.run(["promote", "root"]) == 0
    assert (await admin.post("/auth/refresh")).status_code == 204  # the new access token says "admin"

    assert (await admin.get(f"/documents/{ashas['id']}")).status_code == 404
    assert (await admin.get("/documents")).json() == []


async def test_a_shared_document_is_visible_to_every_user(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, repository: DocumentRepository, storage: LocalStorage
) -> None:
    shared_id = await add_shared_document(repository, storage)
    ravi = await sign_up(open_browser, "ravi")

    for user in (browser, ravi):
        response = await user.get(f"/documents/{shared_id}")
        assert (response.status_code, response.json()["shared"]) == (200, True)
        assert [document["id"] for document in (await user.get("/documents")).json()] == [shared_id]


async def test_the_list_has_shared_and_own_documents_newest_first_with_their_latest_version(
    browser: httpx.AsyncClient,
    open_browser: OpenBrowser,
    database: Database,
    repository: DocumentRepository,
    storage: LocalStorage,
) -> None:
    await add_shared_document(repository, storage)  # the oldest
    first = await upload(browser, "first")
    await upload(browser, "second")
    await upload(await sign_up(open_browser, "ravi"), "ravi-policy")  # never in Asha's list
    asha_id = (await browser.get("/auth/me")).json()["id"]
    await add_version(database, first, asha_id, number=2)

    listed = (await browser.get("/documents")).json()

    assert [document["title"] for document in listed] == ["second.html", "first.html", "policy.html"]
    assert [document["latest_version"]["version_number"] for document in listed] == [1, 2, 1]
    versions = (await browser.get(f"/documents/{first['id']}")).json()["versions"]
    assert [version["version_number"] for version in versions] == [1, 2]


async def test_the_list_pages_with_offset_and_limit_and_refuses_bad_values(browser: httpx.AsyncClient) -> None:
    for name in ("a", "b", "c"):
        await upload(browser, name)

    assert titles(await browser.get("/documents?limit=2")) == ["c.html", "b.html"]
    assert titles(await browser.get("/documents?offset=2&limit=2")) == ["a.html"]
    assert titles(await browser.get("/documents?offset=9223372036854775807")) == []  # the largest offset Postgres takes
    for bad in ("limit=0", "limit=51", "offset=-1", "offset=9223372036854775808"):
        assert (await browser.get(f"/documents?{bad}")).status_code == 422, bad


class BrokenRepository(DocumentRepository):
    def __init__(self) -> None:
        pass

    async def add(self, document: Document, version: DocumentVersion) -> None:
        raise ConnectionError("database is down")


async def test_file_is_removed_when_the_document_row_cannot_be_saved(tmp_path: Path) -> None:
    service = UploadService(LocalStorage(tmp_path), BrokenRepository(), ZoneInfo("Asia/Kolkata"))

    with pytest.raises(ConnectionError):
        await service.upload(1, "policy.pdf", build_pdf(policy_lines(2)))

    assert stored_files(tmp_path) == []
