import asyncio
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy.exc import IntegrityError

from claimwise.db.database import Database
from claimwise.db.dependencies import get_sessions
from claimwise.main import create_app
from claimwise.modules.users.models import User
from claimwise.modules.users.repository import UserRepository

# Signup itself (409s, 422s, races, lowercase email, password hashing) is tested in test_signup_api.py.


@pytest.fixture
async def client(database: Database) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.dependency_overrides[get_sessions] = lambda: database.sessions  # every repository uses the test database
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def create(
    client: httpx.AsyncClient, username: str = "asha", email: str = "asha@example.com"
) -> tuple[dict[str, Any], dict[str, str]]:
    """Signs up; returns the new user's profile and the header that logs in as them."""
    body = {"username": username, "email": email, "password": "long-enough-1"}
    response = await client.post("/auth/signup", json=body)
    assert response.status_code == 201, response.text
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    user: dict[str, Any] = (await client.get("/auth/me", headers=headers)).json()
    return user, headers


async def test_get_returns_the_user_and_unknown_ids_are_404(client: httpx.AsyncClient) -> None:
    user, _ = await create(client)

    assert (await client.get(f"/users/{user['id']}")).json() == user
    missing = await client.get("/users/999")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "user_not_found"


@pytest.mark.parametrize("user_id", ["0", "2147483648", "abc"])
async def test_ids_outside_the_column_range_are_422_not_500(client: httpx.AsyncClient, user_id: str) -> None:
    assert (await client.get(f"/users/{user_id}")).status_code == 422


async def test_list_is_paginated_in_id_order(client: httpx.AsyncClient) -> None:
    for number in range(5):
        await create(client, f"user{number}", f"user{number}@example.com")

    page = (await client.get("/users", params={"offset": 1, "limit": 2})).json()
    assert [user["username"] for user in page] == ["user1", "user2"]
    assert (await client.get("/users", params={"limit": 101})).status_code == 422
    assert (await client.get("/users", params={"offset": -1})).status_code == 422


async def test_patch_changes_only_the_fields_sent(client: httpx.AsyncClient) -> None:
    user, headers = await create(client)
    url = f"/users/{user['id']}"

    response = await client.patch(url, json={"email": "new@example.com"}, headers=headers)
    assert response.status_code == 200
    assert (response.json()["username"], response.json()["email"]) == ("asha", "new@example.com")

    response = await client.patch(url, json={"username": "asha_k"}, headers=headers)
    assert (response.json()["username"], response.json()["email"]) == ("asha_k", "new@example.com")

    unchanged = await client.patch(url, json={}, headers=headers)
    assert unchanged.status_code == 200 and unchanged.json()["username"] == "asha_k"


async def test_patch_to_a_taken_username_is_409_and_changes_nothing(client: httpx.AsyncClient) -> None:
    await create(client, "asha", "asha@example.com")
    ravi, headers = await create(client, "ravi", "ravi@example.com")

    taken = await client.patch(f"/users/{ravi['id']}", json={"username": "asha"}, headers=headers)
    assert taken.status_code == 409
    assert (await client.get(f"/users/{ravi['id']}")).json()["username"] == "ravi"


async def test_patch_to_a_taken_email_is_409_and_changes_nothing(client: httpx.AsyncClient) -> None:
    await create(client, "asha", "asha@example.com")
    ravi, headers = await create(client, "ravi", "ravi@example.com")
    url = f"/users/{ravi['id']}"

    response = await client.patch(url, json={"email": "Asha@Example.com"}, headers=headers)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "email_taken"
    assert (await client.get(url)).json()["email"] == "ravi@example.com"

    renamed = await client.patch(url, json={"email": "Ravi.New@Example.com"}, headers=headers)
    assert renamed.json()["email"] == "ravi.new@example.com"


async def test_delete_removes_the_user_and_their_token_stops_working(client: httpx.AsyncClient) -> None:
    user, headers = await create(client)
    url = f"/users/{user['id']}"

    assert (await client.delete(url, headers=headers)).status_code == 204
    assert (await client.get(url)).status_code == 404
    again = await client.delete(url, headers=headers)  # the token's user is gone, so the token is no good
    assert again.status_code == 401
    assert again.json()["detail"]["code"] == "invalid_token"


# --- only the owner may edit or delete ------------------------------------------------------------


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_edit_and_delete_without_a_token_are_401(client: httpx.AsyncClient, method: str) -> None:
    user, _ = await create(client)

    response = await client.request(method, f"/users/{user['id']}", json={"username": "hacked"})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert (await client.get(f"/users/{user['id']}")).json() == user  # nothing changed


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_edit_and_delete_with_a_bad_token_are_401(client: httpx.AsyncClient, method: str) -> None:
    user, _ = await create(client)

    headers = {"Authorization": "Bearer not-a-real-token"}
    response = await client.request(method, f"/users/{user['id']}", json={"username": "hacked"}, headers=headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_token"


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_someone_elses_account_is_404_and_untouched(client: httpx.AsyncClient, method: str) -> None:
    """Ravi can't edit or delete Asha. The answer is the same 404 as for an id that doesn't exist."""
    asha, _ = await create(client, "asha", "asha@example.com")
    _, ravi_headers = await create(client, "ravi", "ravi@example.com")

    others = await client.request(method, f"/users/{asha['id']}", json={"username": "hacked"}, headers=ravi_headers)
    missing = await client.request(method, "/users/999", json={"username": "hacked"}, headers=ravi_headers)

    assert others.status_code == missing.status_code == 404
    assert others.json() == missing.json()  # nothing tells Ravi that Asha's id exists
    assert (await client.get(f"/users/{asha['id']}")).json() == asha


async def test_login_and_owner_are_checked_before_the_body(client: httpx.AsyncClient) -> None:
    """A 422 would tell a stranger "this id exists, only your body was wrong"; they get 401/404 first."""
    asha, _ = await create(client, "asha", "asha@example.com")
    _, ravi_headers = await create(client, "ravi", "ravi@example.com")
    bad_body = {"username": "x"}  # too short: a 422 for the owner

    assert (await client.patch(f"/users/{asha['id']}", json=bad_body)).status_code == 401
    assert (await client.patch(f"/users/{asha['id']}", json=bad_body, headers=ravi_headers)).status_code == 404
    assert (await client.get(f"/users/{asha['id']}")).json() == asha


async def test_five_deletes_of_your_own_account_at_once_delete_it_once(client: httpx.AsyncClient) -> None:
    user, headers = await create(client)

    responses = await asyncio.gather(*(client.delete(f"/users/{user['id']}", headers=headers) for _ in range(5)))

    codes = [response.status_code for response in responses]
    assert codes.count(204) == 1
    assert set(codes) <= {204, 401, 404}  # the rest find the user gone: at the token check (401) or the delete (404)
    assert (await client.get(f"/users/{user['id']}")).status_code == 404


async def test_the_database_refuses_an_uppercase_email_that_skips_the_api(database: Database) -> None:
    """The CHECK constraint is the last line: code that writes without the schema still can't store "A@x.com"."""
    user = User(username="asha", email="Asha@example.com", password_hash="not-used")

    with pytest.raises(IntegrityError, match="ck_users_email_lowercase"):
        await UserRepository(database.sessions).add(user)
