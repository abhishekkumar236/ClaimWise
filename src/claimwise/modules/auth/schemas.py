from typing import Annotated

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    login: Annotated[str, Field(min_length=3, max_length=120)]  # username or email
    password: Annotated[str, Field(min_length=1, max_length=128)]  # the cap keeps Argon2 from hashing huge inputs
