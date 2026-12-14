import secrets

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.types import ASGIApp

from claimwise.modules.auth.cookies import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    CSRF_HEADER,
    REFRESH_COOKIE,
)


class CsrfMiddleware(BaseHTTPMiddleware):
    """Double-submit CSRF check on every request that changes something and carries a login cookie.

    Another website can make the browser *send* our cookies, but it can't *read* them, so it can't copy the
    csrf_token cookie into the X-CSRF-Token header. Header missing or different -> 403 csrf_failed.
    Runs before routing, so a new route is protected without anyone remembering to add a check.
    """

    _SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

    def __init__(self, app: ASGIApp, exempt_paths: frozenset[str]) -> None:
        super().__init__(app)
        self._exempt_paths = exempt_paths  # login and signup: nothing to protect before a session exists

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if self._needs_check(request) and not self._header_matches_cookie(request):
            detail = {"code": "csrf_failed", "message": f"Send the csrf_token cookie's value in the {CSRF_HEADER} header"}
            return JSONResponse({"detail": detail}, status_code=403)
        return await call_next(request)

    def _needs_check(self, request: Request) -> bool:
        if request.method in self._SAFE_METHODS or request.url.path in self._exempt_paths:
            return False
        # Without a login cookie the request acts as nobody, so a forged one can't act as the user.
        return ACCESS_COOKIE in request.cookies or REFRESH_COOKIE in request.cookies

    def _header_matches_cookie(self, request: Request) -> bool:
        header = request.headers.get(CSRF_HEADER)
        cookie = request.cookies.get(CSRF_COOKIE)
        if not header or not cookie:
            return False
        return secrets.compare_digest(header.encode(), cookie.encode())  # same time for every wrong guess
