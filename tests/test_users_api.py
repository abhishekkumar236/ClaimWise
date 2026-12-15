import asyncio
from typing import Any

import httpx
import pytest
from conftest import OpenBrowser
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from claimwise.core.password_hasher import PasswordHasher
from claimwise.db.database import Database
from claimwise.modules.users.admin_cli import AdminCli
from claimwise.modules.users.models import User
from claimwise.modules.users.repository import UserRepository
from claimwise.modules.users.service import UserService

# Signup itself (409s, 422s, races, lowercase email, password hashing) is tested in test_signup_api.py,
# cookies and CSRF in test_auth_api.py, the admin command in test_admin_cli.py.


@pytest.fixture
async def client(open_browser: OpenBrowser) -> httpx.AsyncClient:
    """A browser with no login, for requests that must be refused."""
    return await open_browser()


async def create(
    open_browser: OpenBrowser, username: str = "asha", email: str = "asha@example.com"
) -> tuple[dict[str, Any], httpx.AsyncClient]:
    """Signs up in a new browser; returns the user's profile and that browser (it holds their login cookies)."""
    browser = await open_browser()
    body = {"username": username, "email": email, "password": "long-enough-1"}
    response = await browser.post("/auth/signup", json=body)
    assert response.status_code == 201, response.text
    user: dict[str, Any] = response.json()
    return user, browser


async def set_role(database: Database, command: str, username: str) -> None:
    """Runs the admin command's code against the test database."""
    cli = AdminCli(UserService(UserRepository(database.sessions), PasswordHasher()), access_token_minutes=15)
    assert await cli.run([command, username]) == 0


@pytest.fixture
async def admin(open_browser: OpenBrowser, database: Database) -> httpx.AsyncClient:
    """An admin's browser (user id 1): signed up, promoted, then refreshed so the access token says "admin"."""
    _, browser = await create(open_browser, "root", "root@example.com")
    await set_role(database, "promote", "root")
    assert (await browser.post("/auth/refresh")).status_code == 204
    return browser


# --- reading users: admins only -------------------------------------------------------------------


async def test_an_admin_sees_any_user_with_email_and_role(admin: httpx.AsyncClient, open_browser: OpenBrowser) -> None:
    user, _ = await create(open_browser)

    response = await admin.get(f"/users/{user['id']}")
    assert response.status_code == 200 and response.json() == user
    assert (response.json()["email"], response.json()["role"]) == ("asha@example.com", "user")
    missing = await admin.get("/users/999")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "user_not_found"


@pytest.mark.parametrize("path", ["/users", "/users/1"])
async def test_a_normal_user_cannot_read_users(admin: httpx.AsyncClient, open_browser: OpenBrowser, path: str) -> None:
    _, asha = await create(open_browser)

    response = await asha.get(path)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "admin_required"


@pytest.mark.parametrize("path", ["/users", "/users/1"])
async def test_reading_users_without_a_login_is_401(client: httpx.AsyncClient, path: str) -> None:
    response = await client.get(path)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"


@pytest.mark.parametrize("user_id", ["0", "2147483648", "abc"])
async def test_ids_outside_the_column_range_are_422_not_500(admin: httpx.AsyncClient, user_id: str) -> None:
    assert (await admin.get(f"/users/{user_id}")).status_code == 422


async def test_list_is_paginated_in_id_order(admin: httpx.AsyncClient, open_browser: OpenBrowser) -> None:
    for number in range(5):
        await create(open_browser, f"user{number}", f"user{number}@example.com")

    page = (await admin.get("/users", params={"offset": 2, "limit": 2})).json()  # id 1 is the admin
    assert [user["username"] for user in page] == ["user1", "user2"]
    assert all("email" in user for user in page)
    assert (await admin.get("/users", params={"limit": 101})).status_code == 422
    assert (await admin.get("/users", params={"offset": -1})).status_code == 422


async def test_an_offset_beyond_postgres_bigint_is_422_not_500(admin: httpx.AsyncClient) -> None:
    assert (await admin.get("/users", params={"offset": 2**63 - 1})).status_code == 200  # the largest it takes
    assert (await admin.get("/users", params={"offset": 2**63})).status_code == 422


# --- roles change at the next refresh -------------------------------------------------------------


async def test_a_promotion_takes_effect_at_the_next_refresh(open_browser: OpenBrowser, database: Database) -> None:
    """The role lives in the access token, so the old token keeps the old role (at most 15 minutes)."""
    _, asha = await create(open_browser)
    await set_role(database, "promote", "asha")

    assert (await asha.get("/users")).status_code == 403  # still the token from before
    assert (await asha.post("/auth/refresh")).status_code == 204
    assert (await asha.get("/users")).status_code == 200
    assert (await asha.get("/auth/me")).json()["role"] == "admin"


async def test_a_demotion_takes_effect_at_the_next_refresh(admin: httpx.AsyncClient, database: Database) -> None:
    await set_role(database, "demote", "root")

    assert (await admin.get("/users")).status_code == 200  # the accepted lag (design Q3, D21)
    assert (await admin.post("/auth/refresh")).status_code == 204
    assert (await admin.get("/users")).status_code == 403


async def test_a_role_sent_in_patch_is_ignored(admin: httpx.AsyncClient, open_browser: OpenBrowser) -> None:
    user, asha = await create(open_browser)

    response = await asha.patch(f"/users/{user['id']}", json={"role": "admin"})
    assert response.status_code == 200 and response.json()["role"] == "user"
    assert (await asha.post("/auth/refresh")).status_code == 204
    assert (await asha.get("/users")).status_code == 403


async def test_the_database_refuses_an_unknown_role(open_browser: OpenBrowser, database: Database) -> None:
    await create(open_browser)

    with pytest.raises(IntegrityError, match="ck_users_role"):
        async with database.sessions.begin() as session:
            await session.execute(update(User).values(role="superuser"))


# --- editing and deleting your own account ----------------------------------------------------------


async def test_patch_changes_only_the_fields_sent(open_browser: OpenBrowser) -> None:
    user, asha = await create(open_browser)
    url = f"/users/{user['id']}"

    response = await asha.patch(url, json={"email": "new@example.com"})
    assert response.status_code == 200
    assert (response.json()["username"], response.json()["email"]) == ("asha", "new@example.com")

    response = await asha.patch(url, json={"username": "asha_k"})
    assert (response.json()["username"], response.json()["email"]) == ("asha_k", "new@example.com")

    unchanged = await asha.patch(url, json={})
    assert unchanged.status_code == 200 and unchanged.json()["username"] == "asha_k"


async def test_patch_to_a_taken_username_is_409_and_changes_nothing(open_browser: OpenBrowser) -> None:
    await create(open_browser, "asha", "asha@example.com")
    ravi, ravi_browser = await create(open_browser, "ravi", "ravi@example.com")

    taken = await ravi_browser.patch(f"/users/{ravi['id']}", json={"username": "asha"})
    assert taken.status_code == 409
    assert (await ravi_browser.get("/auth/me")).json()["username"] == "ravi"


async def test_patch_to_a_taken_email_is_409_and_changes_nothing(open_browser: OpenBrowser) -> None:
    await create(open_browser, "asha", "asha@example.com")
    ravi, ravi_browser = await create(open_browser, "ravi", "ravi@example.com")
    url = f"/users/{ravi['id']}"

    response = await ravi_browser.patch(url, json={"email": "Asha@Example.com"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "email_taken"
    assert (await ravi_browser.get("/auth/me")).json()["email"] == "ravi@example.com"

    renamed = await ravi_browser.patch(url, json={"email": "Ravi.New@Example.com"})
    assert renamed.json()["email"] == "ravi.new@example.com"


async def test_delete_removes_the_user_once(admin: httpx.AsyncClient, open_browser: OpenBrowser) -> None:
    user, asha = await create(open_browser)
    url = f"/users/{user['id']}"

    assert (await asha.delete(url)).status_code == 204
    assert (await admin.get(url)).status_code == 404
    # The access token is still valid for up to 15 minutes, but there is nothing left to delete or read.
    assert (await asha.delete(url)).status_code == 404
    assert (await asha.get("/auth/me")).json()["detail"]["code"] == "invalid_token"


# --- only the owner may edit or delete ------------------------------------------------------------


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_edit_and_delete_without_a_login_are_401(
    admin: httpx.AsyncClient, client: httpx.AsyncClient, open_browser: OpenBrowser, method: str
) -> None:
    user, _ = await create(open_browser)

    response = await client.request(method, f"/users/{user['id']}", json={"username": "hacked"})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"
    assert (await admin.get(f"/users/{user['id']}")).json() == user  # nothing changed


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_edit_and_delete_with_a_bad_access_cookie_are_401(
    client: httpx.AsyncClient, open_browser: OpenBrowser, method: str
) -> None:
    user, _ = await create(open_browser)

    headers = {"Cookie": "access_token=not-a-real-token; csrf_token=t", "X-CSRF-Token": "t"}
    response = await client.request(method, f"/users/{user['id']}", json={"username": "hacked"}, headers=headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_token"


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_someone_elses_account_is_404_and_untouched(
    admin: httpx.AsyncClient, open_browser: OpenBrowser, method: str
) -> None:
    """Ravi can't edit or delete Asha. The answer is the same 404 as for an id that doesn't exist."""
    asha, _ = await create(open_browser, "asha", "asha@example.com")
    _, ravi_browser = await create(open_browser, "ravi", "ravi@example.com")

    others = await ravi_browser.request(method, f"/users/{asha['id']}", json={"username": "hacked"})
    missing = await ravi_browser.request(method, "/users/999", json={"username": "hacked"})

    assert others.status_code == missing.status_code == 404
    assert others.json() == missing.json()  # nothing tells Ravi that Asha's id exists
    assert (await admin.get(f"/users/{asha['id']}")).json() == asha


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_an_admin_cannot_edit_or_delete_someone_else_either(
    admin: httpx.AsyncClient, open_browser: OpenBrowser, method: str
) -> None:
    user, _ = await create(open_browser)

    response = await admin.request(method, f"/users/{user['id']}", json={"username": "renamed"})
    assert response.status_code == 404
    assert (await admin.get(f"/users/{user['id']}")).json() == user


async def test_login_and_owner_are_checked_before_the_body(
    admin: httpx.AsyncClient, client: httpx.AsyncClient, open_browser: OpenBrowser
) -> None:
    """A 422 would tell a stranger "this id exists, only your body was wrong"; they get 401/404 first."""
    asha, _ = await create(open_browser, "asha", "asha@example.com")
    _, ravi_browser = await create(open_browser, "ravi", "ravi@example.com")
    bad_body = {"username": "x"}  # too short: a 422 for the owner

    assert (await client.patch(f"/users/{asha['id']}", json=bad_body)).status_code == 401
    assert (await ravi_browser.patch(f"/users/{asha['id']}", json=bad_body)).status_code == 404
    assert (await admin.get(f"/users/{asha['id']}")).json() == asha


async def test_five_deletes_of_your_own_account_at_once_delete_it_once(
    admin: httpx.AsyncClient, open_browser: OpenBrowser
) -> None:
    user, asha = await create(open_browser)

    responses = await asyncio.gather(*(asha.delete(f"/users/{user['id']}") for _ in range(5)))

    # The token check needs no database, so all five reach the DELETE; the database deletes the row once.
    assert sorted(response.status_code for response in responses) == [204, 404, 404, 404, 404]
    assert (await admin.get(f"/users/{user['id']}")).status_code == 404


async def test_the_database_refuses_an_uppercase_email_that_skips_the_api(database: Database) -> None:
    """The CHECK constraint is the last line: code that writes without the schema still can't store "A@x.com"."""
    user = User(username="asha", email="Asha@example.com", password_hash="not-used")

    with pytest.raises(IntegrityError, match="ck_users_email_lowercase"):
        await UserRepository(database.sessions).add(user)
