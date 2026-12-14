from typing import Annotated

from fastapi import Depends

from claimwise.core.dependencies import PasswordHasherDep
from claimwise.db.dependencies import SessionsDep
from claimwise.modules.users.repository import UserRepository
from claimwise.modules.users.service import UserService


def get_user_repository(sessions: SessionsDep) -> UserRepository:
    return UserRepository(sessions)  # the real factory instance, not the SessionFactory type


UserRepositoryDep = Annotated[UserRepository, Depends(get_user_repository)]


def get_user_service(repository: UserRepositoryDep, password_hasher: PasswordHasherDep) -> UserService:
    return UserService(repository, password_hasher)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]
