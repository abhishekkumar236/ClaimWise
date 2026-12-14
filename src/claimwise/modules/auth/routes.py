from fastapi import APIRouter, HTTPException, status

from claimwise.modules.auth.dependencies import AuthServiceDep, CurrentUserDep
from claimwise.modules.auth.schemas import LoginRequest, RefreshRequest, TokenResponse
from claimwise.modules.auth.service import (
    InvalidCredentialsError,
    InvalidRefreshTokenError,
)
from claimwise.modules.users.repository import EmailTakenError, UsernameTakenError
from claimwise.modules.users.schemas import UserCreate, UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])

_USERNAME_TAKEN = {"code": "username_taken", "message": "This username is already taken"}
_EMAIL_TAKEN = {"code": "email_taken", "message": "An account with this email already exists"}
_INVALID_CREDENTIALS = {"code": "invalid_credentials", "message": "Wrong username, email or password"}
_INVALID_REFRESH_TOKEN = {"code": "invalid_refresh_token", "message": "Log in again"}


@router.post("/signup", status_code=status.HTTP_201_CREATED)
async def signup(body: UserCreate, auth: AuthServiceDep) -> TokenResponse:
    """Creates an account and logs it in: the answer is the same token pair as /auth/login."""
    try:
        return await auth.signup(body.username, body.email, body.password)
    except UsernameTakenError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=_USERNAME_TAKEN) from error
    except EmailTakenError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=_EMAIL_TAKEN) from error


@router.post("/login")
async def login(body: LoginRequest, auth: AuthServiceDep) -> TokenResponse:
    try:
        return await auth.login(body.login, body.password)
    except InvalidCredentialsError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=_INVALID_CREDENTIALS) from error


@router.post("/refresh")
async def refresh(body: RefreshRequest, auth: AuthServiceDep) -> TokenResponse:
    """Swaps a refresh token for a new pair. The old refresh token stops working; reusing it logs the session out."""
    try:
        return await auth.refresh(body.refresh_token)
    except InvalidRefreshTokenError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=_INVALID_REFRESH_TOKEN) from error


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshRequest, auth: AuthServiceDep) -> None:
    """Ends this login session. Always 204, even for an unknown token: safe to repeat.
    An access token already handed out keeps working until it expires (at most access_token_minutes)."""
    await auth.logout(body.refresh_token)


@router.get("/me")
async def me(user: CurrentUserDep) -> UserResponse:
    return UserResponse.model_validate(user)
