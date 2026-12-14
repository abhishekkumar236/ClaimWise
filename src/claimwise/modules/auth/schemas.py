from typing import Annotated, Literal

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    login: Annotated[str, Field(min_length=3, max_length=120)]  # username or email
    password: Annotated[str, Field(min_length=1, max_length=128)]  # the cap keeps Argon2 from hashing huge inputs


class RefreshRequest(BaseModel):
    refresh_token: Annotated[str, Field(min_length=1, max_length=128)]


class TokenResponse(BaseModel):
    access_token: str  # send as `Authorization: Bearer <access_token>`
    refresh_token: str  # send to POST /auth/refresh for a new pair; keep it secret, it lasts for days
    token_type: Literal["bearer"] = "bearer"
    expires_in: int  # seconds until access_token expires
