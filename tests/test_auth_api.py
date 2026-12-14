import asyncio
import hashlib
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import jwt
import pytest
from sqlalchemy import select, update

from claimwise.core.config import get_settings
from claimwise.db.database import Database
from claimwise.db.dependencies import get_sessions
from claimwise.main import create_app
from claimwise.modules.auth.dependencies import get_token_service
from claimwise.modules.auth.models import RefreshToken
from claimwise.modules.auth.token_service import TokenService

PASSWORD = "long-enough-1"


@pytest.fixture
def app(database: Database) -> Any:
    app = create_app()
    app.dependency_overrides[get_sessions] = lambda: database.sessions  # every repository uses the test database
    return app


@pytest.fixture
async def client(app: Any) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/users", json={"username": "asha", "email": "asha@example.com", "password": PASSWORD})
        yield client


async def login(client: httpx.AsyncClient, login: str = "asha", password: str = PASSWORD) -> httpx.Response:
    return await client.post("/auth/login", json={"login": login, "password": password})


async def tokens(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await login(client)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def bearer(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


# --- login ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("login_as", ["asha", "asha@example.com", "ASHA@Example.com"])
async def test_login_with_username_or_email_in_any_case(client: httpx.AsyncClient, login_as: str) -> None:
    response = await login(client, login_as)

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer" and body["expires_in"] == 15 * 60
    me = await client.get("/auth/me", headers=bearer(body["access_token"]))
    assert me.status_code == 200 and me.json()["username"] == "asha"


async def test_the_access_token_carries_the_user_id_and_expiry(client: httpx.AsyncClient) -> None:
    access_token = (await tokens(client))["access_token"]

    claims: dict[str, Any] = jwt.decode(access_token, options={"verify_signature": False})  # reading only, to inspect
    assert claims["sub"] == "1" and claims["type"] == "access"
    assert claims["exp"] - claims["iat"] == 15 * 60


@pytest.mark.parametrize(("login_as", "password"), [("asha", "wrong-password"), ("nobody", PASSWORD), ("no@x.com", PASSWORD)])
async def test_wrong_password_and_unknown_login_get_the_same_401(
    client: httpx.AsyncClient, login_as: str, password: str
) -> None:
    response = await login(client, login_as, password)

    assert response.status_code == 401
    assert response.json()["detail"] == {"code": "invalid_credentials", "message": "Wrong username, email or password"}


@pytest.mark.parametrize(
    "body",
    [{"login": "asha"}, {"password": PASSWORD}, {"login": "ab", "password": PASSWORD}, {"login": "asha", "password": "x" * 129}],
)
async def test_invalid_login_input_is_422(client: httpx.AsyncClient, body: dict[str, str]) -> None:
    assert (await client.post("/auth/login", json=body)).status_code == 422


async def test_a_username_with_at_sign_cannot_be_registered(client: httpx.AsyncClient) -> None:
    """Login reads "@" as "this is an email", so usernames must not contain it."""
    body = {"username": "a@b", "email": "ab@example.com", "password": PASSWORD}
    assert (await client.post("/users", json=body)).status_code == 422


# --- /auth/me and access tokens ------------------------------------------------------------------


async def test_me_without_a_token_is_401_with_www_authenticate(client: httpx.AsyncClient) -> None:
    response = await client.get("/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"
    assert response.headers["www-authenticate"] == "Bearer"


def forged(secret: str = "another-secret-that-is-long-enough-123", **claims: Any) -> str:
    return jwt.encode({"sub": "1", "type": "access", "iat": 1, "exp": 4_000_000_000, **claims}, secret, "HS256")


@pytest.mark.parametrize(
    "access_token",
    [
        "not-a-jwt",
        forged(),  # signed with someone else's key
        jwt.encode({"sub": "1", "type": "access", "iat": 1, "exp": 4_000_000_000}, "", "none"),  # unsigned
    ],
)
async def test_bad_access_tokens_are_401(client: httpx.AsyncClient, access_token: str) -> None:
    response = await client.get("/auth/me", headers=bearer(access_token))

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_token"


async def test_a_refresh_token_is_not_accepted_as_an_access_token(client: httpx.AsyncClient) -> None:
    refresh_token = (await tokens(client))["refresh_token"]
    assert (await client.get("/auth/me", headers=bearer(refresh_token))).status_code == 401


async def test_an_expired_access_token_is_401(app: Any, client: httpx.AsyncClient) -> None:
    secret = get_settings().jwt_secret.get_secret_value()
    app.dependency_overrides[get_token_service] = lambda: TokenService(secret, timedelta(seconds=-1))
    access_token = (await tokens(client))["access_token"]  # made already expired

    assert (await client.get("/auth/me", headers=bearer(access_token))).status_code == 401


async def test_an_access_token_of_a_deleted_user_is_401(client: httpx.AsyncClient) -> None:
    access_token = (await tokens(client))["access_token"]
    await client.delete("/users/1")

    assert (await client.get("/auth/me", headers=bearer(access_token))).status_code == 401


# --- refresh -------------------------------------------------------------------------------------


async def test_refresh_returns_a_new_pair_and_the_old_refresh_token_stops_working(client: httpx.AsyncClient) -> None:
    first = await tokens(client)

    response = await client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert response.status_code == 200
    second = response.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert (await client.get("/auth/me", headers=bearer(second["access_token"]))).status_code == 200

    again = await client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert again.status_code == 401
    assert again.json()["detail"]["code"] == "invalid_refresh_token"


async def test_reusing_an_old_refresh_token_logs_out_the_whole_session(client: httpx.AsyncClient) -> None:
    """A thief replays a stolen token after the user already refreshed: both lose the session."""
    first = await tokens(client)
    second = (await client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})).json()

    await client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})  # the replay

    assert (await client.post("/auth/refresh", json={"refresh_token": second["refresh_token"]})).status_code == 401


async def test_reuse_does_not_touch_other_sessions(client: httpx.AsyncClient) -> None:
    phone, laptop = await tokens(client), await tokens(client)
    await client.post("/auth/refresh", json={"refresh_token": phone["refresh_token"]})
    await client.post("/auth/refresh", json={"refresh_token": phone["refresh_token"]})  # replay revokes the phone session

    assert (await client.post("/auth/refresh", json={"refresh_token": laptop["refresh_token"]})).status_code == 200


async def test_unknown_and_expired_refresh_tokens_are_401(client: httpx.AsyncClient, database: Database) -> None:
    assert (await client.post("/auth/refresh", json={"refresh_token": "made-up"})).status_code == 401

    refresh_token = (await tokens(client))["refresh_token"]
    async with database.sessions.begin() as session:
        await session.execute(update(RefreshToken).values(expires_at=RefreshToken.created_at - timedelta(seconds=1)))
    assert (await client.post("/auth/refresh", json={"refresh_token": refresh_token})).status_code == 401


async def test_the_database_stores_only_a_hash_of_the_refresh_token(client: httpx.AsyncClient, database: Database) -> None:
    refresh_token = (await tokens(client))["refresh_token"]

    async with database.sessions() as session:
        stored = list(await session.scalars(select(RefreshToken.token_hash)))
    assert stored == [hashlib.sha256(refresh_token.encode()).hexdigest()]  # the hash, never the token


async def test_the_same_refresh_token_sent_five_times_at_once_succeeds_once(client: httpx.AsyncClient) -> None:
    """The conditional UPDATE lets exactly one request mark the token used; the others count as reuse."""
    refresh_token = (await tokens(client))["refresh_token"]

    responses = await asyncio.gather(
        *(client.post("/auth/refresh", json={"refresh_token": refresh_token}) for _ in range(5))
    )

    assert sorted(response.status_code for response in responses) == [200, 401, 401, 401, 401]


# --- logout --------------------------------------------------------------------------------------


async def test_logout_ends_the_session_and_is_safe_to_repeat(client: httpx.AsyncClient) -> None:
    first = await tokens(client)
    second = (await client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})).json()

    assert (await client.post("/auth/logout", json={"refresh_token": second["refresh_token"]})).status_code == 204
    assert (await client.post("/auth/refresh", json={"refresh_token": second["refresh_token"]})).status_code == 401
    assert (await client.post("/auth/logout", json={"refresh_token": second["refresh_token"]})).status_code == 204
    assert (await client.post("/auth/logout", json={"refresh_token": "made-up"})).status_code == 204


async def test_deleting_a_user_deletes_their_refresh_tokens(client: httpx.AsyncClient, database: Database) -> None:
    refresh_token = (await tokens(client))["refresh_token"]
    await client.delete("/users/1")

    async with database.sessions() as session:
        assert list(await session.scalars(select(RefreshToken.id))) == []
    assert (await client.post("/auth/refresh", json={"refresh_token": refresh_token})).status_code == 401
