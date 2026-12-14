import asyncio
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy.exc import IntegrityError

from claimwise.core.password_hasher import PasswordHasher
from claimwise.db.database import Database
from claimwise.main import create_app
from claimwise.modules.users.dependencies import get_user_repository
from claimwise.modules.users.models import User
from claimwise.modules.users.repository import UserRepository


@pytest.fixture
async def client(database: Database) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.dependency_overrides[get_user_repository] = lambda: UserRepository(database.sessions)  # the test database
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def create(client: httpx.AsyncClient, username: str = "asha", email: str = "asha@example.com") -> dict[str, Any]:
    response = await client.post("/users", json={"username": username, "email": email, "password": "long-enough-1"})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_create_returns_the_user_without_the_password(client: httpx.AsyncClient) -> None:
    user = await create(client)

    assert (user["username"], user["email"]) == ("asha", "asha@example.com")
    assert set(user) == {"id", "username", "email", "created_at", "updated_at"}  # no "password"


async def test_the_database_stores_an_argon2_hash_not_the_password(
    client: httpx.AsyncClient, database: Database
) -> None:
    user = await create(client)

    stored = await UserRepository(database.sessions).get(user["id"])
    assert stored is not None
    assert stored.password_hash.startswith("$argon2id$") and "long-enough-1" not in stored.password_hash
    assert await PasswordHasher().verify(stored.password_hash, "long-enough-1")


async def test_get_returns_the_user_and_unknown_ids_are_404(client: httpx.AsyncClient) -> None:
    user = await create(client)

    assert (await client.get(f"/users/{user['id']}")).json() == user
    missing = await client.get("/users/999")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "user_not_found"


@pytest.mark.parametrize("user_id", ["0", "2147483648", "abc"])
async def test_ids_outside_the_column_range_are_422_not_500(client: httpx.AsyncClient, user_id: str) -> None:
    assert (await client.get(f"/users/{user_id}")).status_code == 422


async def test_a_taken_username_is_409(client: httpx.AsyncClient) -> None:
    await create(client)

    response = await client.post("/users", json={"username": "asha", "email": "b@example.com", "password": "long-enough-1"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "username_taken"


@pytest.mark.parametrize(
    "body",
    [
        {"username": "ab", "email": "a@example.com", "password": "long-enough-1"},  # username too short
        {"username": "a" * 51, "email": "a@example.com", "password": "long-enough-1"},  # longer than the column
        {"username": "asha", "email": "not-an-email", "password": "long-enough-1"},
        {"username": "asha", "email": "a@example.com", "password": "short"},
        {"username": "asha", "email": "a@example.com"},  # password missing
    ],
)
async def test_invalid_input_is_422(client: httpx.AsyncClient, body: dict[str, str]) -> None:
    assert (await client.post("/users", json=body)).status_code == 422


async def test_two_registrations_with_the_same_username_at_once_create_one_user(client: httpx.AsyncClient) -> None:
    """Both requests can pass the service's "is it free?" check; the unique index must refuse the second."""
    body = {"username": "asha", "email": "a@example.com", "password": "long-enough-1"}
    responses = await asyncio.gather(*(client.post("/users", json=body) for _ in range(5)))

    assert sorted(response.status_code for response in responses) == [201, 409, 409, 409, 409]
    assert len((await client.get("/users")).json()) == 1


async def test_list_is_paginated_in_id_order(client: httpx.AsyncClient) -> None:
    for number in range(5):
        await create(client, f"user{number}", f"user{number}@example.com")

    page = (await client.get("/users", params={"offset": 1, "limit": 2})).json()
    assert [user["username"] for user in page] == ["user1", "user2"]
    assert (await client.get("/users", params={"limit": 101})).status_code == 422
    assert (await client.get("/users", params={"offset": -1})).status_code == 422


async def test_patch_changes_only_the_fields_sent(client: httpx.AsyncClient) -> None:
    user = await create(client)

    response = await client.patch(f"/users/{user['id']}", json={"email": "new@example.com"})
    assert response.status_code == 200
    assert (response.json()["username"], response.json()["email"]) == ("asha", "new@example.com")

    response = await client.patch(f"/users/{user['id']}", json={"username": "asha_k"})
    assert (response.json()["username"], response.json()["email"]) == ("asha_k", "new@example.com")

    unchanged = await client.patch(f"/users/{user['id']}", json={})
    assert unchanged.status_code == 200 and unchanged.json()["username"] == "asha_k"


async def test_patch_to_a_taken_username_is_409_and_unknown_user_is_404(client: httpx.AsyncClient) -> None:
    await create(client, "asha", "asha@example.com")
    ravi = await create(client, "ravi", "ravi@example.com")

    taken = await client.patch(f"/users/{ravi['id']}", json={"username": "asha"})
    assert taken.status_code == 409
    assert (await client.get(f"/users/{ravi['id']}")).json()["username"] == "ravi"  # nothing changed
    assert (await client.patch("/users/999", json={"email": "x@example.com"})).status_code == 404
    assert (await client.patch("/users/999", json={})).status_code == 404


async def test_delete_removes_the_user_once(client: httpx.AsyncClient) -> None:
    user = await create(client)

    assert (await client.delete(f"/users/{user['id']}")).status_code == 204
    assert (await client.get(f"/users/{user['id']}")).status_code == 404
    assert (await client.delete(f"/users/{user['id']}")).status_code == 404


async def test_email_is_stored_lowercase(client: httpx.AsyncClient, database: Database) -> None:
    user = await create(client, "asha", "Asha.K@Example.COM")

    assert user["email"] == "asha.k@example.com"
    stored = await UserRepository(database.sessions).get(user["id"])
    assert stored is not None and stored.email == "asha.k@example.com"


async def test_the_same_email_in_any_case_is_409(client: httpx.AsyncClient) -> None:
    await create(client, "asha", "asha@example.com")

    body = {"username": "ravi", "email": "ASHA@example.com", "password": "long-enough-1"}
    response = await client.post("/users", json=body)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "email_taken"


async def test_patch_to_a_taken_email_is_409_and_changes_nothing(client: httpx.AsyncClient) -> None:
    await create(client, "asha", "asha@example.com")
    ravi = await create(client, "ravi", "ravi@example.com")

    response = await client.patch(f"/users/{ravi['id']}", json={"email": "Asha@Example.com"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "email_taken"
    assert (await client.get(f"/users/{ravi['id']}")).json()["email"] == "ravi@example.com"

    renamed = await client.patch(f"/users/{ravi['id']}", json={"email": "Ravi.New@Example.com"})
    assert renamed.json()["email"] == "ravi.new@example.com"


async def test_the_database_refuses_an_uppercase_email_that_skips_the_api(database: Database) -> None:
    """The CHECK constraint is the last line: code that writes without the schema still can't store "A@x.com"."""
    user = User(username="asha", email="Asha@example.com", password_hash="not-used")

    with pytest.raises(IntegrityError, match="ck_users_email_lowercase"):
        await UserRepository(database.sessions).add(user)


async def test_two_registrations_with_the_same_email_at_once_create_one_user(client: httpx.AsyncClient) -> None:
    """Different usernames, same email in different cases: the unique constraint must let exactly one through."""
    bodies = [
        {"username": f"user{number}", "email": email, "password": "long-enough-1"}
        for number, email in enumerate(["asha@example.com", "ASHA@example.com", "Asha@Example.com", "asha@EXAMPLE.com"])
    ]
    responses = await asyncio.gather(*(client.post("/users", json=body) for body in bodies))

    assert sorted(response.status_code for response in responses) == [201, 409, 409, 409]
    assert all(r.json()["detail"]["code"] == "email_taken" for r in responses if r.status_code == 409)
    assert len((await client.get("/users")).json()) == 1
