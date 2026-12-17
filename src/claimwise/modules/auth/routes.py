from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Response, status
from fastapi.responses import JSONResponse

from claimwise.core.api import API_PREFIX
from claimwise.modules.auth.cookies import REFRESH_COOKIE
from claimwise.modules.auth.dependencies import (
    AuthCookiesDep,
    AuthServiceDep,
    LoggedInDep,
)
from claimwise.modules.auth.schemas import LoginRequest
from claimwise.modules.auth.service import (
    InvalidCredentialsError,
    InvalidRefreshTokenError,
)
from claimwise.modules.users.dependencies import UserServiceDep
from claimwise.modules.users.repository import EmailTakenError, UsernameTakenError
from claimwise.modules.users.schemas import UserCreate, UserResponse
from claimwise.modules.users.service import UserNotFoundError

router = APIRouter(prefix="/auth", tags=["auth"])  # mounted under API_PREFIX; REFRESH_COOKIE_PATH must match

# Full paths, as the middleware sees them. No session exists before these, so there is nothing for CSRF to abuse.
CSRF_EXEMPT_PATHS = frozenset({f"{API_PREFIX}{router.prefix}/signup", f"{API_PREFIX}{router.prefix}/login"})

# Give it the default `= None` in the route, or a missing cookie is a 422 instead of reaching our own 401.
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]

_USERNAME_TAKEN = {"code": "username_taken", "message": "This username is already taken"}
_EMAIL_TAKEN = {"code": "email_taken", "message": "An account with this email already exists"}
_INVALID_CREDENTIALS = {"code": "invalid_credentials", "message": "Wrong username, email or password"}
_INVALID_REFRESH_TOKEN = {"code": "invalid_refresh_token", "message": "Log in again"}
_INVALID_TOKEN = {"code": "invalid_token", "message": "The access token is invalid or has expired"}


@router.post("/signup", status_code=status.HTTP_201_CREATED)
async def signup(body: UserCreate, auth: AuthServiceDep, cookies: AuthCookiesDep, response: Response) -> UserResponse:
    """Creates an account and logs it in: sets the same cookies as /auth/login."""
    try:
        user, tokens = await auth.signup(body.username, body.email, body.password)
    except UsernameTakenError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=_USERNAME_TAKEN) from error
    except EmailTakenError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=_EMAIL_TAKEN) from error
    cookies.set(response, tokens)
    return UserResponse.model_validate(user)


@router.post("/login")
async def login(body: LoginRequest, auth: AuthServiceDep, cookies: AuthCookiesDep, response: Response) -> UserResponse:
    """Sets the access_token, refresh_token and csrf_token cookies; the body is the user's profile."""
    try:
        user, tokens = await auth.login(body.login, body.password)
    except InvalidCredentialsError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=_INVALID_CREDENTIALS) from error
    cookies.set(response, tokens)
    return UserResponse.model_validate(user)


@router.post("/refresh", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def refresh(
    auth: AuthServiceDep, cookies: AuthCookiesDep, response: Response, refresh_token: RefreshCookie = None
) -> JSONResponse | None:
    """Swaps the refresh_token cookie for new cookies. The old refresh token stops working; reusing it logs the
    session out. A 401 also deletes the login cookies (D51), so a browser never keeps a session cookie that no longer
    works."""
    try:
        if refresh_token is None:
            raise InvalidRefreshTokenError
        tokens = await auth.refresh(refresh_token)
    except InvalidRefreshTokenError:
        # Our own response, not HTTPException: cookies set on `response` are dropped when an exception is raised.
        ended = JSONResponse({"detail": _INVALID_REFRESH_TOKEN}, status_code=status.HTTP_401_UNAUTHORIZED)
        cookies.clear(ended)
        return ended
    cookies.set(response, tokens)
    return None


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    auth: AuthServiceDep, cookies: AuthCookiesDep, response: Response, refresh_token: RefreshCookie = None
) -> None:
    """Ends this login session and clears the cookies. Always 204, even without a session: safe to repeat.
    An access token already handed out keeps working until it expires (at most access_token_minutes)."""
    if refresh_token is not None:
        await auth.logout(refresh_token)
    cookies.clear(response)


@router.get("/me")
async def me(me: LoggedInDep, users: UserServiceDep) -> UserResponse:
    """The full profile, read from the database (the token only holds the id and role)."""
    try:
        return UserResponse.model_validate(await users.get_user(me.user_id))
    except UserNotFoundError as error:  # deleted while the access token is still valid
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=_INVALID_TOKEN) from error
