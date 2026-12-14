from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyCookie

from claimwise.core.config import get_settings
from claimwise.core.dependencies import PasswordHasherDep
from claimwise.db.dependencies import SessionsDep
from claimwise.modules.auth.cookies import ACCESS_COOKIE, AuthCookies
from claimwise.modules.auth.repository import RefreshTokenRepository
from claimwise.modules.auth.service import AuthService
from claimwise.modules.auth.token_service import Identity, TokenService
from claimwise.modules.users.dependencies import UserServiceDep
from claimwise.modules.users.models import Role


def get_token_service() -> TokenService:
    settings = get_settings()
    return TokenService(settings.jwt_secret.get_secret_value(), timedelta(minutes=settings.access_token_minutes))


TokenServiceDep = Annotated[TokenService, Depends(get_token_service)]


def get_refresh_token_repository(sessions: SessionsDep) -> RefreshTokenRepository:
    return RefreshTokenRepository(sessions)


RefreshTokenRepositoryDep = Annotated[RefreshTokenRepository, Depends(get_refresh_token_repository)]


def get_auth_service(
    users: UserServiceDep,
    password_hasher: PasswordHasherDep,
    tokens: TokenServiceDep,
    refresh_tokens: RefreshTokenRepositoryDep,
) -> AuthService:
    refresh_token_ttl = timedelta(days=get_settings().refresh_token_days)
    return AuthService(users, password_hasher, tokens, refresh_tokens, refresh_token_ttl)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_auth_cookies() -> AuthCookies:
    settings = get_settings()
    return AuthCookies(
        settings.cookie_secure,
        timedelta(minutes=settings.access_token_minutes),
        timedelta(days=settings.refresh_token_days),
    )


AuthCookiesDep = Annotated[AuthCookies, Depends(get_auth_cookies)]

# Reads the access_token cookie (and shows the login cookie in /docs). auto_error=False: we answer a missing cookie
# ourselves, with our own error code.
_access_cookie = APIKeyCookie(name=ACCESS_COOKIE, auto_error=False)


def get_identity(request: Request, access_token: Annotated[str | None, Depends(_access_cookie)]) -> Identity:
    """Add `me: LoggedInDep` to a route to require login. No database call: AuthMiddleware already checked the token.
    401 -> the web app calls POST /auth/refresh, and on another 401 shows the login page."""
    identity: Identity | None = getattr(request.state, "identity", None)  # set by AuthMiddleware
    if identity is not None:
        return identity
    if access_token is None:
        raise _unauthorized("not_authenticated", "Log in first")
    raise _unauthorized("invalid_token", "The access token is invalid or has expired")


LoggedInDep = Annotated[Identity, Depends(get_identity)]


def require_admin(identity: LoggedInDep) -> Identity:
    """Add `admin: AdminDep` to a route that only admins may use. 401 without login, 403 for a normal user:
    who may do this is a public rule, not a secret, so 403 rather than 404."""
    if identity.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail={"code": "admin_required", "message": "Only admins can do this"})
    return identity


AdminDep = Annotated[Identity, Depends(require_admin)]


def _unauthorized(code: str, message: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail={"code": code, "message": message})
