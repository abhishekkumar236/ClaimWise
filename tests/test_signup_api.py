import asyncio
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select

from claimwise.core.password_hasher import PasswordHasher
from claimwise.db.database import Database
from claimwise.db.dependencies import get_sessions
from claimwise.main import create_app
from claimwise.modules.auth.models import RefreshToken
from claimwise.modules.users.models import User
from claimwise.modules.users.repository import UserRepository

PASSWORD = "long-enough-1"


@pytest.fixture
async def client(database: Database) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.dependency_overrides[get_sessions] = lambda: database.sessions  # every repository uses the test database
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def signup(client: httpx.AsyncClient, username: str = "asha", email: str = "asha@example.com") -> httpx.Response:
    return await client.post("/auth/signup", json={"username": username, "email": email, "password": PASSWORD})


async def me(client: httpx.AsyncClient, access_token: str) -> dict[str, Any]:
    response = await client.get("/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def count(database: Database, column: Any) -> int:
    async with database.sessions() as session:
        return (await session.execute(select(func.count(column)))).scalar_one()


async def test_signup_logs_the_new_user_in(client: httpx.AsyncClient) -> None:
    response = await signup(client)

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"access_token", "refresh_token", "token_type", "expires_in"}
    user = await me(client, body["access_token"])
    assert (user["username"], user["email"]) == ("asha", "asha@example.com")
    assert set(user) == {"id", "username", "email", "created_at", "updated_at"}  # no password, no hash


async def test_the_signup_refresh_token_and_password_both_work(client: httpx.AsyncClient) -> None:
    refresh_token = (await signup(client)).json()["refresh_token"]

    assert (await client.post("/auth/refresh", json={"refresh_token": refresh_token})).status_code == 200
    login = await client.post("/auth/login", json={"login": "asha", "password": PASSWORD})
    assert login.status_code == 200


async def test_the_database_stores_an_argon2_hash_not_the_password(
    client: httpx.AsyncClient, database: Database
) -> None:
    user = await me(client, (await signup(client)).json()["access_token"])

    stored = await UserRepository(database.sessions).get(user["id"])
    assert stored is not None
    assert stored.password_hash.startswith("$argon2id$") and PASSWORD not in stored.password_hash
    assert await PasswordHasher().verify(stored.password_hash, PASSWORD)


async def test_email_is_stored_lowercase(client: httpx.AsyncClient, database: Database) -> None:
    user = await me(client, (await signup(client, "asha", "Asha.K@Example.COM")).json()["access_token"])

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
