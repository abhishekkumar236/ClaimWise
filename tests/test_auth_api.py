import asyncio
import hashlib
from datetime import timedelta
from typing import Any

import httpx
import jwt
import pytest
from conftest import OpenBrowser
from fastapi import FastAPI
from sqlalchemy import select, update

from claimwise.core.config import get_settings
from claimwise.db.database import Database
from claimwise.modules.auth.cookies import AuthCookies
from claimwise.modules.auth.dependencies import get_auth_cookies, get_token_service
from claimwise.modules.auth.models import RefreshToken
from claimwise.modules.auth.token_service import TokenService

PASSWORD = "long-enough-1"


@pytest.fixture
async def browser(open_browser: OpenBrowser) -> httpx.AsyncClient:
    """Asha's browser: signed up, so it holds her login cookies."""
    browser = await open_browser()
    body = {"username": "asha", "email": "asha@example.com", "password": PASSWORD}
    assert (await browser.post("/auth/signup", json=body)).status_code == 201
    return browser


async def login(client: httpx.AsyncClient, login: str = "asha", password: str = PASSWORD) -> httpx.Response:
    return await client.post("/auth/login", json={"login": login, "password": password})


def set_cookies(response: httpx.Response) -> dict[str, str]:
    """The response's Set-Cookie headers by cookie name, e.g. {"access_token": "access_token=ey…; HttpOnly; …"}."""
    return {header.split("=", 1)[0]: header for header in response.headers.get_list("set-cookie")}


async def send_raw(open_browser: OpenBrowser, path: str, cookies: dict[str, str]) -> httpx.Response:
    """POSTs from a clean client with exactly these cookies and a matching CSRF pair, e.g. to replay an old token."""
    client = await open_browser()
    cookie_header = "; ".join(f"{name}={value}" for name, value in {**cookies, "csrf_token": "t"}.items())
    return await client.post(path, headers={"Cookie": cookie_header, "X-CSRF-Token": "t"})


async def get_me_with(open_browser: OpenBrowser, access_token: str) -> httpx.Response:
    client = await open_browser()
    return await client.get("/auth/me", headers={"Cookie": f"access_token={access_token}"})


# --- paths ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"), [("POST", "/auth/login"), ("GET", "/auth/me"), ("GET", "/users"), ("POST", "/upload")]
)
async def test_the_api_lives_only_under_api_v1(open_browser: OpenBrowser, method: str, path: str) -> None:
    client = await open_browser()
    assert (await client.request(method, f"http://test{path}")).status_code == 404  # full URL: no /api/v1 added
    assert (await client.get("http://test/health")).status_code == 200  # health checks stay at the root


# --- login and the cookies -----------------------------------------------------------------------


@pytest.mark.parametrize("login_as", ["asha", "asha@example.com", "ASHA@Example.com"])
async def test_login_with_username_or_email_in_any_case(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, login_as: str
) -> None:
    laptop = await open_browser()
    response = await login(laptop, login_as)

    assert response.status_code == 200
    assert response.json()["username"] == "asha"
    assert "access_token" not in response.text and "refresh_token" not in response.text  # tokens only in cookies
    me = await laptop.get("/auth/me")
    assert me.status_code == 200 and me.json()["username"] == "asha"


async def test_login_sets_three_cookies_with_the_right_flags(browser: httpx.AsyncClient) -> None:
    cookies = set_cookies(await login(browser))

    access, refresh, csrf = cookies["access_token"], cookies["refresh_token"], cookies["csrf_token"]
    assert all(flag in access for flag in ("HttpOnly", "Max-Age=900", "Path=/;", "SameSite=lax"))
    assert all(flag in refresh for flag in ("HttpOnly", "Max-Age=2592000", "Path=/api/v1/auth;", "SameSite=strict"))
    assert all(flag in csrf for flag in ("Max-Age=2592000", "Path=/;", "SameSite=lax"))
    assert "HttpOnly" not in csrf  # the web app must read it
    assert not any("Secure" in header for header in cookies.values())  # COOKIE_SECURE=false in dev


async def test_cookies_are_secure_when_cookie_secure_is_on(app: FastAPI, browser: httpx.AsyncClient) -> None:
    app.dependency_overrides[get_auth_cookies] = lambda: AuthCookies(True, timedelta(minutes=15), timedelta(days=30))

    cookies = set_cookies(await login(browser))
    assert len(cookies) == 3 and all("Secure" in header for header in cookies.values())


async def test_the_access_token_carries_the_user_id_role_and_expiry(browser: httpx.AsyncClient) -> None:
    access_token = browser.cookies["access_token"]

    claims: dict[str, Any] = jwt.decode(access_token, options={"verify_signature": False})  # reading only, to inspect
    assert (claims["sub"], claims["type"], claims["role"]) == ("1", "access", "user")
    assert claims["exp"] - claims["iat"] == 15 * 60


@pytest.mark.parametrize(("login_as", "password"), [("asha", "wrong-password"), ("nobody", PASSWORD), ("no@x.com", PASSWORD)])
async def test_wrong_password_and_unknown_login_get_the_same_401_and_no_cookies(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, login_as: str, password: str
) -> None:
    response = await login(await open_browser(), login_as, password)

    assert response.status_code == 401
    assert response.json()["detail"] == {"code": "invalid_credentials", "message": "Wrong username, email or password"}
    assert set_cookies(response) == {}


@pytest.mark.parametrize(
    "body",
    [{"login": "asha"}, {"password": PASSWORD}, {"login": "ab", "password": PASSWORD}, {"login": "asha", "password": "x" * 129}],
)
async def test_invalid_login_input_is_422(browser: httpx.AsyncClient, body: dict[str, str]) -> None:
    assert (await browser.post("/auth/login", json=body)).status_code == 422


# --- /auth/me and access tokens ------------------------------------------------------------------


async def test_me_without_a_cookie_is_401(open_browser: OpenBrowser) -> None:
    response = await (await open_browser()).get("/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"


async def test_a_bearer_header_is_no_longer_accepted(browser: httpx.AsyncClient, open_browser: OpenBrowser) -> None:
    access_token = browser.cookies["access_token"]

    response = await (await open_browser()).get("/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"


REAL_SECRET = get_settings().jwt_secret.get_secret_value()


def forged(secret: str = "another-secret-that-is-long-enough-123", **claims: Any) -> str:
    payload = {"sub": "1", "type": "access", "role": "admin", "iat": 1, "exp": 4_000_000_000, **claims}
    return jwt.encode({name: value for name, value in payload.items() if value is not None}, secret, "HS256")


@pytest.mark.parametrize(
    "access_token",
    [
        "not-a-jwt",
        forged(),  # someone made themselves admin, but can't sign with our key
        jwt.encode({"sub": "1", "type": "access", "role": "admin", "iat": 1, "exp": 4_000_000_000}, "", "none"),
        forged(REAL_SECRET, role=None),  # our key, but no role (the token format before roles)
        forged(REAL_SECRET, role="superuser"),  # our key, but not a role we know
    ],
)
async def test_bad_access_tokens_are_401(browser: httpx.AsyncClient, open_browser: OpenBrowser, access_token: str) -> None:
    response = await get_me_with(open_browser, access_token)

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_token"


async def test_a_refresh_token_is_not_accepted_as_an_access_token(
    browser: httpx.AsyncClient, open_browser: OpenBrowser
) -> None:
    refresh_token = browser.cookies["refresh_token"]
    assert (await get_me_with(open_browser, refresh_token)).status_code == 401


async def test_an_expired_access_token_is_401(app: FastAPI, browser: httpx.AsyncClient) -> None:
    secret = get_settings().jwt_secret.get_secret_value()
    app.dependency_overrides[get_token_service] = lambda: TokenService(secret, timedelta(seconds=-1))
    await login(browser)  # the new access token is already expired

    assert (await browser.get("/auth/me")).status_code == 401


async def test_a_bad_access_cookie_does_not_block_public_routes(open_browser: OpenBrowser) -> None:
    """AuthMiddleware only reads the token; it refuses nothing. Routes decide (LoggedInDep, AdminDep)."""
    client = await open_browser()
    headers = {"Cookie": "access_token=not-a-jwt"}

    assert (await client.get("http://test/health", headers=headers)).status_code == 200
    assert (await client.post("/auth/login", json={"login": "x" * 3, "password": "y"}, headers=headers)).status_code == 401


async def test_an_access_token_of_a_deleted_user_is_401(browser: httpx.AsyncClient) -> None:
    assert (await browser.delete("/users/1")).status_code == 204

    assert (await browser.get("/auth/me")).status_code == 401


# --- CSRF ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"), [("PATCH", "/users/1"), ("DELETE", "/users/1"), ("POST", "/auth/refresh"), ("POST", "/auth/logout")]
)
@pytest.mark.parametrize("csrf_header", [None, "", "wrong-value"])
async def test_a_changing_request_without_the_right_csrf_header_is_403_and_does_nothing(
    browser: httpx.AsyncClient, method: str, path: str, csrf_header: str | None
) -> None:
    """What a forged request from another website looks like: our cookies, but no way to know the CSRF value."""
    if csrf_header is None:
        browser.event_hooks["request"].clear()  # this browser stops sending the header at all
        headers = {}
    else:
        headers = {"X-CSRF-Token": csrf_header}

    response = await browser.request(method, path, json={"username": "hacked"}, headers=headers)

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"
    assert (await browser.get("/auth/me")).json()["username"] == "asha"  # not renamed, not deleted, still logged in
    assert set_cookies(response) == {}  # refresh didn't rotate, logout didn't clear


async def test_reading_needs_no_csrf_header(browser: httpx.AsyncClient) -> None:
    browser.event_hooks["request"].clear()
    assert (await browser.get("/auth/me")).status_code == 200


async def test_login_and_signup_need_no_csrf_header_even_with_a_session(browser: httpx.AsyncClient) -> None:
    browser.event_hooks["request"].clear()  # cookies from the signup, but no header

    assert (await login(browser)).status_code == 200
    body = {"username": "ravi", "email": "ravi@example.com", "password": PASSWORD}
    assert (await browser.post("/auth/signup", json=body)).status_code == 201


async def test_a_request_without_login_cookies_is_not_csrf_checked(
    browser: httpx.AsyncClient, open_browser: OpenBrowser
) -> None:
    """No login cookie means the request acts as nobody: it gets the normal answer, not 403."""
    stranger = await open_browser()

    assert (await stranger.patch("/users/1", json={"username": "hacked"})).status_code == 401
    assert (await stranger.post("/auth/logout")).status_code == 204


# --- refresh -------------------------------------------------------------------------------------


async def test_refresh_sets_new_cookies_and_the_old_refresh_token_stops_working(
    browser: httpx.AsyncClient, open_browser: OpenBrowser
) -> None:
    old_refresh, old_csrf = browser.cookies["refresh_token"], browser.cookies["csrf_token"]

    response = await browser.post("/auth/refresh")
    assert response.status_code == 204
    assert set(set_cookies(response)) == {"access_token", "refresh_token", "csrf_token"}
    assert browser.cookies["refresh_token"] != old_refresh and browser.cookies["csrf_token"] != old_csrf
    assert (await browser.get("/auth/me")).status_code == 200

    again = await send_raw(open_browser, "/auth/refresh", {"refresh_token": old_refresh})
    assert again.status_code == 401
    assert again.json()["detail"]["code"] == "invalid_refresh_token"


async def test_reusing_an_old_refresh_token_logs_out_the_whole_session(
    browser: httpx.AsyncClient, open_browser: OpenBrowser
) -> None:
    """A thief replays a stolen token after the user already refreshed: both lose the session."""
    stolen = browser.cookies["refresh_token"]
    await browser.post("/auth/refresh")

    await send_raw(open_browser, "/auth/refresh", {"refresh_token": stolen})  # the replay

    assert (await browser.post("/auth/refresh")).status_code == 401


async def test_reuse_does_not_touch_other_sessions(browser: httpx.AsyncClient, open_browser: OpenBrowser) -> None:
    laptop = await open_browser()
    await login(laptop)
    stolen = browser.cookies["refresh_token"]
    await browser.post("/auth/refresh")
    await send_raw(open_browser, "/auth/refresh", {"refresh_token": stolen})  # revokes the first browser's session

    assert (await laptop.post("/auth/refresh")).status_code == 204


async def test_missing_unknown_and_expired_refresh_tokens_are_401(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, database: Database
) -> None:
    assert (await (await open_browser()).post("/auth/refresh")).status_code == 401
    assert (await send_raw(open_browser, "/auth/refresh", {"refresh_token": "made-up"})).status_code == 401

    async with database.sessions.begin() as session:
        await session.execute(update(RefreshToken).values(expires_at=RefreshToken.created_at - timedelta(seconds=1)))
    assert (await browser.post("/auth/refresh")).status_code == 401


async def test_a_failed_refresh_deletes_the_login_cookies(
    browser: httpx.AsyncClient, open_browser: OpenBrowser
) -> None:
    """D51: a stale csrf_token cookie must not outlive its session, or the web app would keep sending /login to the
    app and the app back to /login. Covers an ended session and a browser that kept only a csrf_token cookie."""
    stolen = browser.cookies["refresh_token"]
    await browser.post("/auth/refresh")
    await send_raw(open_browser, "/auth/refresh", {"refresh_token": stolen})  # reuse ends the browser's session

    ended = await browser.post("/auth/refresh")
    assert ended.status_code == 401
    deleted = set_cookies(ended)
    assert set(deleted) == {"access_token", "refresh_token", "csrf_token"}
    assert all("Max-Age=0" in header for header in deleted.values())
    assert "csrf_token" not in browser.cookies and "refresh_token" not in browser.cookies

    leftover = await open_browser()  # only the readable cookie is left, e.g. the refresh cookie expired first
    response = await leftover.post(
        "/auth/refresh", headers={"Cookie": "csrf_token=old", "X-CSRF-Token": "old"}
    )
    assert response.status_code == 401 and response.json()["detail"]["code"] == "invalid_refresh_token"
    assert "Max-Age=0" in set_cookies(response)["csrf_token"]


async def test_the_database_stores_only_a_hash_of_the_refresh_token(
    browser: httpx.AsyncClient, database: Database
) -> None:
    refresh_token = browser.cookies["refresh_token"]

    async with database.sessions() as session:
        stored = list(await session.scalars(select(RefreshToken.token_hash)))
    assert stored == [hashlib.sha256(refresh_token.encode()).hexdigest()]  # the hash, never the token


async def test_the_same_refresh_token_sent_five_times_at_once_succeeds_once(
    browser: httpx.AsyncClient, open_browser: OpenBrowser
) -> None:
    """The conditional UPDATE lets exactly one request mark the token used; the others count as reuse."""
    refresh_token = browser.cookies["refresh_token"]

    responses = await asyncio.gather(
        *(send_raw(open_browser, "/auth/refresh", {"refresh_token": refresh_token}) for _ in range(5))
    )

    assert sorted(response.status_code for response in responses) == [204, 401, 401, 401, 401]


# --- logout --------------------------------------------------------------------------------------


async def test_logout_clears_the_cookies_ends_the_session_and_is_safe_to_repeat(
    browser: httpx.AsyncClient, open_browser: OpenBrowser
) -> None:
    refresh_token = browser.cookies["refresh_token"]

    response = await browser.post("/auth/logout")
    assert response.status_code == 204
    cleared = set_cookies(response)
    assert set(cleared) == {"access_token", "refresh_token", "csrf_token"}
    assert all("Max-Age=0" in header for header in cleared.values())
    assert len(browser.cookies) == 0

    assert (await send_raw(open_browser, "/auth/refresh", {"refresh_token": refresh_token})).status_code == 401
    assert (await browser.post("/auth/logout")).status_code == 204  # no cookies left: still 204


async def test_deleting_a_user_deletes_their_refresh_tokens(
    browser: httpx.AsyncClient, open_browser: OpenBrowser, database: Database
) -> None:
    refresh_token = browser.cookies["refresh_token"]
    assert (await browser.delete("/users/1")).status_code == 204

    async with database.sessions() as session:
        assert list(await session.scalars(select(RefreshToken.id))) == []
    assert (await send_raw(open_browser, "/auth/refresh", {"refresh_token": refresh_token})).status_code == 401
