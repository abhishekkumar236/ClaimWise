import secrets
from datetime import timedelta
from typing import Literal

from fastapi import Response

from claimwise.core.api import API_PREFIX
from claimwise.modules.auth.service import SessionTokens

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
# The refresh cookie is sent only to the auth routes (refresh, logout), not with every request. Keep equal to where
# the auth router is mounted: API_PREFIX + its prefix "/auth".
REFRESH_COOKIE_PATH = f"{API_PREFIX}/auth"


class AuthCookies:
    """Puts a login session into cookies and clears it again.

    | cookie        | value  | scripts can read | SameSite | path         | lifetime |
    | access_token  | JWT    | no (httpOnly)    | Lax      | /            | 15 min   |
    | refresh_token | random | no (httpOnly)    | Strict   | /api/v1/auth | 30 days  |
    | csrf_token    | random | yes: the web app copies it into the X-CSRF-Token header | Lax | / | 30 days |
    """

    def __init__(self, secure: bool, access_token_ttl: timedelta, refresh_token_ttl: timedelta) -> None:
        self._secure = secure  # true in production: the browser sends the cookies over HTTPS only
        self._access_seconds = int(access_token_ttl.total_seconds())
        self._refresh_seconds = int(refresh_token_ttl.total_seconds())

    def set(self, response: Response, tokens: SessionTokens) -> None:
        """Sets all three. The CSRF token is new each time; the web app reads the cookie before every request."""
        self._set(response, ACCESS_COOKIE, tokens.access_token, self._access_seconds, "/", "lax", httponly=True)
        self._set(
            response, REFRESH_COOKIE, tokens.refresh_token, self._refresh_seconds, REFRESH_COOKIE_PATH, "strict",
            httponly=True,
        )
        self._set(response, CSRF_COOKIE, secrets.token_urlsafe(32), self._refresh_seconds, "/", "lax", httponly=False)

    def clear(self, response: Response) -> None:
        # A cookie is deleted only when name, path and flags match the ones it was set with.
        response.delete_cookie(ACCESS_COOKIE, path="/", secure=self._secure, httponly=True, samesite="lax")
        response.delete_cookie(
            REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, secure=self._secure, httponly=True, samesite="strict"
        )
        response.delete_cookie(CSRF_COOKIE, path="/", secure=self._secure, httponly=False, samesite="lax")

    def _set(
        self,
        response: Response,
        name: str,
        value: str,
        max_age: int,
        path: str,
        samesite: Literal["lax", "strict"],
        *,
        httponly: bool,
    ) -> None:
        response.set_cookie(
            name, value, max_age=max_age, path=path, secure=self._secure, httponly=httponly, samesite=samesite
        )
