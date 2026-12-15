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
from sqlalchemy import func, select, update

from claimwise.core.password_hasher import PasswordHasher
from claimwise.db.database import Database
from claimwise.modules.documents.models import Document, DocumentStatus, DocumentVersion
from claimwise.modules.documents.repository import DocumentRepository, VersionBuilder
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


def html_file(text: str) -> dict[str, tuple[str, bytes, str]]:
    """`<text>.html` containing `text`: a different text gives a different file (and SHA-256)."""
    return {"file": (f"{text}.html", build_html([text]), "text/html")}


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

    upload = await stranger.post("/documents", files=html_file("other"), headers=headers)
    version = await stranger.post(f"/documents/{document_id}/versions", files=html_file("v2"), headers=headers)
    status = await stranger.get(f"/documents/{document_id}", headers=headers)
    listing = await stranger.get("/documents", headers=headers)

    responses = (upload, version, status, listing)
    assert [response.status_code for response in responses] == [401, 401, 401, 401]
    assert {response.json()["detail"]["code"] for response in responses} == {code}
    assert len(stored_files(tmp_path)) == 1  # only Asha's file


async def test_an_upload_without_the_csrf_header_is_403_and_stores_nothing(
    browser: httpx.AsyncClient, tmp_path: Path
) -> None:
    document_id = (await upload(browser, "v1", effective_from="2024-01-01"))["id"]
    browser.event_hooks["request"].clear()  # what a forged upload from another website looks like

    responses = [
        await browser.post("/documents", files=pdf_upload()),
        await browser.post(f"/documents/{document_id}/versions", files=html_file("v2")),
    ]

    assert [(r.status_code, r.json()["detail"]["code"]) for r in responses] == [(403, "csrf_failed")] * 2
    assert len(stored_files(tmp_path)) == 1  # only version 1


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
    assert again.json()["detail"] == {
        "code": "duplicate_file",
        "message": "This file is already uploaded",
        "document_id": first.json()["id"],  # where the file already is
    }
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


async def make_admin(open_browser: OpenBrowser, database: Database, username: str) -> httpx.AsyncClient:
    """A new user promoted with the admin command; the refresh gives them an access token that says "admin"."""
    admin = await sign_up(open_browser, username)
    cli = AdminCli(UserService(UserRepository(database.sessions), PasswordHasher()), access_token_minutes=15)
    assert await cli.run(["promote", username]) == 0
    assert (await admin.post("/auth/refresh")).status_code == 204
    return admin


async def upload(browser: httpx.AsyncClient, name: str, **fields: str) -> dict[str, Any]:
    """Uploads `<name>.html` (see html_file) with optional form fields (title, effective_from, shared)."""
    response = await browser.post("/documents", files=html_file(name), data=fields)
    assert response.status_code == 201, response.text
    document: dict[str, Any] = response.json()
    return document


async def add_shared_document(repository: DocumentRepository, storage: LocalStorage) -> str:
    """Straight into the tables, without an admin. Returns its id."""
    version = await repository.get(await add_document(repository, storage, "html", build_html(["Master circular"])))
    assert version is not None
    return str(version.document_id)


async def add_version(database: Database, document: dict[str, Any], owner_id: int, number: int) -> None:
    """Straight into the table, skipping the upload's date rule."""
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
    admin = await make_admin(open_browser, database, "root")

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


# --- upload options: title, effective_from, shared (M2 step B) -------------------------------------------------------


async def test_an_upload_takes_a_trimmed_title_and_an_effective_from(browser: httpx.AsyncClient) -> None:
    document = await upload(browser, "circular", title="  Master Circular  ", effective_from="2024-05-29")

    assert (document["title"], document["versions"][0]["effective_from"]) == ("Master Circular", "2024-05-29")


async def test_empty_title_and_effective_from_fields_mean_the_defaults(browser: httpx.AsyncClient) -> None:
    before = india_today()

    document = await upload(browser, "circular", title="", effective_from="")  # what an empty HTML form sends

    assert document["title"] == "circular.html"
    assert date.fromisoformat(document["versions"][0]["effective_from"]) in {before, india_today()}


@pytest.mark.parametrize(
    "fields",
    [{"title": "   "}, {"title": "x" * 201}, {"effective_from": "2026-02-30"}, {"effective_from": "soon"}, {"shared": "maybe"}],
)
async def test_a_bad_title_date_or_shared_flag_is_422_and_stores_nothing(
    browser: httpx.AsyncClient, tmp_path: Path, fields: dict[str, str]
) -> None:
    response = await browser.post("/documents", files=html_file("circular"), data=fields)

    assert response.status_code == 422, response.text
    assert stored_files(tmp_path) == []


async def test_a_title_of_200_characters_is_accepted(browser: httpx.AsyncClient) -> None:
    assert (await upload(browser, "circular", title="x" * 200))["title"] == "x" * 200


async def test_only_an_admin_can_upload_a_shared_document_and_every_user_sees_it(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, database: Database, tmp_path: Path
) -> None:
    refused = await browser.post("/documents", files=html_file("circular"), data={"shared": "true"})
    assert (refused.status_code, refused.json()["detail"]["code"]) == (403, "admin_required")
    assert stored_files(tmp_path) == []

    admin = await make_admin(open_browser, database, "root")
    shared = await upload(admin, "circular", shared="true")

    assert shared["shared"] is True
    for user in (browser, admin):
        assert [document["id"] for document in (await user.get("/documents")).json()] == [shared["id"]]
    async with database.sessions() as session:
        document = await session.get_one(Document, UUID(shared["id"]))
    admin_id = (await admin.get("/auth/me")).json()["id"]
    assert (document.owner_id, document.created_by) == (None, admin_id)  # no owner = shared; the uploader is kept


async def test_the_shared_library_and_each_user_count_as_separate_owners_for_duplicates(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, database: Database
) -> None:
    admin = await make_admin(open_browser, database, "root")
    file = html_file("circular")

    shared = await admin.post("/documents", files=file, data={"shared": "true"})
    shared_again = await admin.post("/documents", files=file, data={"shared": "true"})
    admins_own = await admin.post("/documents", files=file)
    ashas_own = await browser.post("/documents", files=file)  # never told the shared library has it

    assert [r.status_code for r in (shared, shared_again, admins_own, ashas_own)] == [201, 409, 201, 201]
    assert shared_again.json()["detail"]["document_id"] == shared.json()["id"]


# --- new versions (M2 step C) ----------------------------------------------------------------------------------------


async def post_version(
    browser: httpx.AsyncClient, document_id: str, text: str, effective_from: str | None = None
) -> httpx.Response:
    data = {} if effective_from is None else {"effective_from": effective_from}
    return await browser.post(f"/documents/{document_id}/versions", files=html_file(text), data=data)


async def versions_of(browser: httpx.AsyncClient, document_id: str) -> list[dict[str, Any]]:
    versions: list[dict[str, Any]] = (await browser.get(f"/documents/{document_id}")).json()["versions"]
    return versions


async def test_a_new_version_gets_the_next_number_and_shows_on_the_document(
    browser: httpx.AsyncClient, tmp_path: Path
) -> None:
    document = await upload(browser, "v1", effective_from="2024-01-01")

    response = await post_version(browser, document["id"], "v2", "2025-01-01")

    assert response.status_code == 201, response.text
    version = response.json()
    assert (version["version_number"], version["status"], version["file_name"]) == (2, "queued", "v2.html")
    assert (version["effective_from"], version["effective_to"]) == ("2025-01-01", None)  # effective_to: M3
    assert [v["id"] for v in await versions_of(browser, document["id"])] == [document["versions"][0]["id"], version["id"]]
    assert (await browser.get("/documents")).json()[0]["latest_version"] == version
    assert len(stored_files(tmp_path)) == 2


@pytest.mark.parametrize("effective_from", ["2025-01-01", "2024-12-31"])  # the same day as the newest, and earlier
async def test_a_version_must_start_after_the_newest_one(
    browser: httpx.AsyncClient, tmp_path: Path, effective_from: str
) -> None:
    document = await upload(browser, "v1", effective_from="2025-01-01")

    response = await post_version(browser, document["id"], "v2", effective_from)

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "invalid_effective_date",
        "message": "effective_from must be after 2025-01-01, when the newest version starts",
    }
    assert len(await versions_of(browser, document["id"])) == 1
    assert len(stored_files(tmp_path)) == 1  # the refused file was deleted again


async def test_a_version_without_effective_from_starts_today_which_must_be_after_the_newest(
    browser: httpx.AsyncClient,
) -> None:
    before = india_today()
    future = await upload(browser, "future", effective_from="2099-01-01")
    past = await upload(browser, "past", effective_from="2020-01-01")

    refused = await post_version(browser, future["id"], "future-v2")
    accepted = await post_version(browser, past["id"], "past-v2")

    assert (refused.status_code, accepted.status_code) == (409, 201)
    assert date.fromisoformat(accepted.json()["effective_from"]) in {before, india_today()}


async def test_a_failed_version_does_not_block_its_date_but_keeps_its_number(
    browser: httpx.AsyncClient, database: Database
) -> None:
    document = await upload(browser, "v1", effective_from="2024-01-01")
    failed = (await post_version(browser, document["id"], "v2", "2026-01-01")).json()
    async with database.sessions.begin() as session:  # what the worker does when it gives up on a file
        await session.execute(
            update(DocumentVersion).where(DocumentVersion.id == UUID(failed["id"])).values(status=DocumentStatus.FAILED)
        )

    response = await post_version(browser, document["id"], "v3", "2025-01-01")  # before the failed one's date

    assert response.status_code == 201, response.text
    assert response.json()["version_number"] == 3


async def test_a_version_for_someone_elses_document_is_404_like_an_unknown_id_and_stores_nothing(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, tmp_path: Path
) -> None:
    ravis = await upload(await sign_up(open_browser, "ravi"), "ravi-policy")

    theirs = await post_version(browser, ravis["id"], "asha-file")
    unknown = await post_version(browser, str(uuid4()), "asha-file")

    assert (theirs.status_code, theirs.json()) == (404, unknown.json())
    assert unknown.json()["detail"]["code"] == "document_not_found"
    assert len(stored_files(tmp_path)) == 1  # Ravi's only


async def test_only_an_admin_can_add_a_version_to_a_shared_document(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, database: Database, tmp_path: Path
) -> None:
    admin = await make_admin(open_browser, database, "root")
    shared = await upload(admin, "circular", shared="true", effective_from="2024-01-01")

    refused = await post_version(browser, shared["id"], "asha-v2", "2025-01-01")
    accepted = await post_version(admin, shared["id"], "circular-v2", "2025-01-01")

    assert (refused.status_code, refused.json()["detail"]["code"]) == (403, "admin_required")
    assert accepted.status_code == 201, accepted.text
    assert [v["version_number"] for v in await versions_of(browser, shared["id"])] == [1, 2]  # every user sees it
    assert len(stored_files(tmp_path)) == 2


async def test_a_version_with_a_file_you_already_have_is_409_naming_where_it_is(
    browser: httpx.AsyncClient, tmp_path: Path
) -> None:
    first = await upload(browser, "first", effective_from="2024-01-01")
    other = await upload(browser, "other")

    same_document = await post_version(browser, first["id"], "first", "2025-01-01")
    other_document = await post_version(browser, first["id"], "other", "2025-01-01")

    assert [r.status_code for r in (same_document, other_document)] == [409, 409]
    assert [r.json()["detail"]["document_id"] for r in (same_document, other_document)] == [first["id"], other["id"]]
    assert len(stored_files(tmp_path)) == 2


async def test_a_version_file_gets_the_same_checks_as_an_upload(browser: httpx.AsyncClient, tmp_path: Path) -> None:
    document = await upload(browser, "v1", effective_from="2024-01-01")
    url = f"/documents/{document['id']}/versions"

    wrong_type = await browser.post(url, files={"file": ("v2.exe", b"MZ", "application/octet-stream")})
    fake_pdf = await browser.post(url, files={"file": ("v2.pdf", b"<html></html>", "application/pdf")})

    assert (wrong_type.status_code, fake_pdf.status_code) == (415, 400)
    assert len(stored_files(tmp_path)) == 1


async def test_five_versions_at_once_never_share_a_number_and_keep_dates_in_number_order(
    browser: httpx.AsyncClient, tmp_path: Path
) -> None:
    document = await upload(browser, "v1", effective_from="2024-01-01")

    # Five uploads race for the lock. Whichever order they get it in, each one sees the versions saved before it.
    responses = await asyncio.gather(
        *(post_version(browser, document["id"], f"racer-{n}", f"2025-01-0{n}") for n in range(1, 6))
    )

    statuses = [response.status_code for response in responses]
    assert set(statuses) <= {201, 409}, statuses  # never a 500 from two versions with the same number
    refused = {response.json()["detail"]["code"] for response in responses if response.status_code == 409}
    assert refused <= {"invalid_effective_date"}  # one that got the lock after a later date
    versions = await versions_of(browser, document["id"])
    assert [v["version_number"] for v in versions] == list(range(1, statuses.count(201) + 2))  # 1, 2, ... no gaps
    starts = [v["effective_from"] for v in versions]
    assert starts == sorted(set(starts))  # strictly later with every number
    assert len(stored_files(tmp_path)) == len(versions)


class BrokenRepository(DocumentRepository):
    def __init__(self) -> None:
        pass

    async def add(self, document: Document, version: DocumentVersion) -> None:
        raise ConnectionError("database is down")

    async def add_version(self, document_id: UUID, user_id: int, build: VersionBuilder) -> DocumentVersion:
        raise ConnectionError("database is down")


async def test_file_is_removed_when_the_rows_cannot_be_saved(tmp_path: Path) -> None:
    service = UploadService(LocalStorage(tmp_path), BrokenRepository(), ZoneInfo("Asia/Kolkata"))

    with pytest.raises(ConnectionError):
        await service.upload(1, "policy.pdf", build_pdf(policy_lines(2)))
    with pytest.raises(ConnectionError):
        await service.add_version(uuid4(), 1, "policy.pdf", build_pdf(policy_lines(2)))

    assert stored_files(tmp_path) == []
