from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from claimwise.core.config import get_settings
from claimwise.core.dependencies import PasswordHasherDep
from claimwise.db.dependencies import SessionsDep
from claimwise.modules.auth.repository import RefreshTokenRepository
from claimwise.modules.auth.service import AuthService
from claimwise.modules.auth.token_service import InvalidTokenError, TokenService
from claimwise.modules.users.dependencies import UserServiceDep
from claimwise.modules.users.models import User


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

# auto_error=False: we answer a missing header ourselves, with our own error code.
_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)], auth: AuthServiceDep
) -> User:
    """Add `user: CurrentUserDep` to any route to require login. 401 without a valid access token."""
    if credentials is None:
        raise _unauthorized("not_authenticated", "Send an access token: Authorization: Bearer <token>")
    try:
        return await auth.current_user(credentials.credentials)
    except InvalidTokenError as error:
        raise _unauthorized("invalid_token", "The access token is invalid or has expired") from error


CurrentUserDep = Annotated[User, Depends(get_current_user)]


def _unauthorized(code: str, message: str) -> HTTPException:
    # The WWW-Authenticate header is what the HTTP standard asks for on a 401: it names the scheme to use.
    detail = {"code": code, "message": message}
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"})
