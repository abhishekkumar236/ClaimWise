from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.types import ASGIApp

from claimwise.modules.auth.cookies import ACCESS_COOKIE
from claimwise.modules.auth.token_service import InvalidTokenError, TokenService


class AuthMiddleware(BaseHTTPMiddleware):
    """Reads the access_token cookie on every request and sets `request.state.identity`:
    an Identity(user_id, role) for a valid token, else None. No database call.

    It never refuses a request itself: each route says what it needs with LoggedInDep (401) or AdminDep (403),
    so public routes need no list and every route's rule is visible next to it.
    """

    def __init__(self, app: ASGIApp, tokens: TokenService) -> None:
        super().__init__(app)
        self._tokens = tokens

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request.state.identity = None
        access_token = request.cookies.get(ACCESS_COOKIE)
        if access_token is not None:
            try:
                request.state.identity = self._tokens.read_access_token(access_token)
            except InvalidTokenError:
                pass  # stays None; LoggedInDep answers 401 invalid_token on routes that need a login
        return await call_next(request)
