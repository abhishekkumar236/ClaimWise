import asyncio
from typing import Any

import httpx
import pytest
from conftest import OpenBrowser
from sqlalchemy import func, select

from claimwise.core.password_hasher import PasswordHasher
from claimwise.db.database import Database
from claimwise.modules.auth.models import RefreshToken
from claimwise.modules.users.models import User
from claimwise.modules.users.repository import UserRepository

PASSWORD = "long-enough-1"


@pytest.fixture
async def client(open_browser: OpenBrowser) -> httpx.AsyncClient:
    return await open_browser()


async def signup(client: httpx.AsyncClient, username: str = "asha", email: str = "asha@example.com") -> httpx.Response:
    return await client.post("/auth/signup", json={"username": username, "email": email, "password": PASSWORD})


async def count(database: Database, column: Any) -> int:
    async with database.sessions() as session:
        return (await session.execute(select(func.count(column)))).scalar_one()


async def test_signup_logs_the_new_user_in(client: httpx.AsyncClient) -> None:
    response = await signup(client)

    assert response.status_code == 201
    user = response.json()
    assert (user["username"], user["email"]) == ("asha", "asha@example.com")
    assert set(user) == {"id", "username", "email", "role", "created_at", "updated_at"}  # no password, hash or tokens
    assert user["role"] == "user"
    assert set(client.cookies.keys()) == {"access_token", "refresh_token", "csrf_token"}
    assert (await client.get("/auth/me")).json() == user


async def test_the_signup_refresh_token_and_password_both_work(client: httpx.AsyncClient) -> None:
    await signup(client)

    assert (await client.post("/auth/refresh")).status_code == 204
    login = await client.post("/auth/login", json={"login": "asha", "password": PASSWORD})
    assert login.status_code == 200


async def test_the_database_stores_an_argon2_hash_not_the_password(
    client: httpx.AsyncClient, database: Database
) -> None:
    user: dict[str, Any] = (await signup(client)).json()

    stored = await UserRepository(database.sessions).get(user["id"])
    assert stored is not None
    assert stored.password_hash.startswith("$argon2id$") and PASSWORD not in stored.password_hash
    assert await PasswordHasher().verify(stored.password_hash, PASSWORD)


async def test_email_is_stored_lowercase(client: httpx.AsyncClient, database: Database) -> None:
    user: dict[str, Any] = (await signup(client, "asha", "Asha.K@Example.COM")).json()

    assert user["email"] == "asha.k@example.com"
    stored = await UserRepository(database.sessions).get(user["id"])
    assert stored is not None and stored.email == "asha.k@example.com"


async def test_a_taken_username_is_409_and_starts_no_session(client: httpx.AsyncClient, database: Database) -> None:
    await signup(client)

    response = await signup(client, "asha", "other@example.com")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "username_taken"
    assert await count(database, RefreshToken.id) == 1  # only the first signup's session


async def test_the_same_email_in_any_case_is_409(client: httpx.AsyncClient) -> None:
    await signup(client, "asha", "asha@example.com")

    response = await signup(client, "ravi", "ASHA@example.com")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "email_taken"


@pytest.mark.parametrize(
    "body",
    [
        {"username": "ab", "email": "a@example.com", "password": PASSWORD},  # username too short
        {"username": "a" * 51, "email": "a@example.com", "password": PASSWORD},  # longer than the column
        {"username": "a@b", "email": "a@example.com", "password": PASSWORD},  # "@" would look like an email at login
        {"username": "asha", "email": "not-an-email", "password": PASSWORD},
        {"username": "asha", "email": "a@example.com", "password": "short"},
        {"username": "asha", "email": "a@example.com", "password": "x" * 129},  # caps the Argon2 input
        {"username": "asha", "email": "a@example.com"},  # password missing
    ],
)
async def test_invalid_input_is_422(client: httpx.AsyncClient, body: dict[str, str]) -> None:
    assert (await client.post("/auth/signup", json=body)).status_code == 422


async def test_a_role_sent_at_signup_is_ignored(client: httpx.AsyncClient) -> None:
    body = {"username": "asha", "email": "asha@example.com", "password": PASSWORD, "role": "admin"}

    response = await client.post("/auth/signup", json=body)
    assert response.status_code == 201 and response.json()["role"] == "user"
    assert (await client.get("/users")).status_code == 403  # and the token says "user" too


async def test_users_can_no_longer_be_created_through_the_users_api(client: httpx.AsyncClient) -> None:
    body = {"username": "asha", "email": "asha@example.com", "password": PASSWORD}
    assert (await client.post("/users", json=body)).status_code == 405


async def test_five_signups_with_the_same_username_at_once_create_one_user(
    client: httpx.AsyncClient, database: Database
) -> None:
    """All five can pass the service's "is it free?" check; the unique index must refuse four."""
    responses = await asyncio.gather(*(signup(client, "asha", f"a{number}@example.com") for number in range(5)))

    assert sorted(response.status_code for response in responses) == [201, 409, 409, 409, 409]
    assert await count(database, User.id) == 1
    assert await count(database, RefreshToken.id) == 1


async def test_four_signups_with_the_same_email_at_once_create_one_user(
    client: httpx.AsyncClient, database: Database
) -> None:
    """Different usernames, same email in different cases: the unique constraint must let exactly one through."""
    emails = ["asha@example.com", "ASHA@example.com", "Asha@Example.com", "asha@EXAMPLE.com"]
    responses = await asyncio.gather(*(signup(client, f"user{number}", email) for number, email in enumerate(emails)))

    assert sorted(response.status_code for response in responses) == [201, 409, 409, 409]
    assert all(r.json()["detail"]["code"] == "email_taken" for r in responses if r.status_code == 409)
    assert await count(database, User.id) == 1
