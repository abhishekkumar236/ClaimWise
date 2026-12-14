from typing import Annotated

from fastapi import Depends

from claimwise.core.password_hasher import PasswordHasher


def get_password_hasher() -> PasswordHasher:
    return PasswordHasher()


# Used by users (hash at registration) and auth (verify at login).
PasswordHasherDep = Annotated[PasswordHasher, Depends(get_password_hasher)]
