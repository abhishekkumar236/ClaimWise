from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from claimwise.modules.users.dependencies import UserServiceDep
from claimwise.modules.users.repository import EmailTakenError, UsernameTakenError
from claimwise.modules.users.schemas import UserCreate, UserResponse, UserUpdate
from claimwise.modules.users.service import UserNotFoundError

router = APIRouter(prefix="/users", tags=["users"])

# `id` is a Postgres INTEGER: a bigger number would make the database raise an error (a 500), so refuse it here (422).
UserId = Annotated[int, Path(ge=1, le=2_147_483_647)]

_NOT_FOUND = {"code": "user_not_found", "message": "No user with this id"}
_USERNAME_TAKEN = {"code": "username_taken", "message": "This username is already taken"}
_EMAIL_TAKEN = {"code": "email_taken", "message": "An account with this email already exists"}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, service: UserServiceDep) -> UserResponse:
    try:
        user = await service.create_user(body.username, body.email, body.password)
    except UsernameTakenError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=_USERNAME_TAKEN) from error
    except EmailTakenError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=_EMAIL_TAKEN) from error
    return UserResponse.model_validate(user)


@router.get("")
async def list_users(
    service: UserServiceDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[UserResponse]:
    return [UserResponse.model_validate(user) for user in await service.list_users(offset, limit)]


@router.get("/{user_id}")
async def get_user(user_id: UserId, service: UserServiceDep) -> UserResponse:
    try:
        return UserResponse.model_validate(await service.get_user(user_id))
    except UserNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND) from error


@router.patch("/{user_id}")
async def update_user(user_id: UserId, body: UserUpdate, service: UserServiceDep) -> UserResponse:
    """Changes only the fields sent: {"email": "new@x.com"} keeps the username."""
    try:
        user = await service.update_user(user_id, body.username, body.email)
    except UserNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND) from error
    except UsernameTakenError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=_USERNAME_TAKEN) from error
    except EmailTakenError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=_EMAIL_TAKEN) from error
    return UserResponse.model_validate(user)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: UserId, service: UserServiceDep) -> None:
    try:
        await service.delete_user(user_id)
    except UserNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND) from error
