from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

from claimwise.modules.users.models import Role

# Limits match the columns (username String(50), email String(120)): longer input is a 422, not a database error.
# Letters, digits, "_", "." and "-" only: no "@", so login can tell a username from an email.
Username = Annotated[str, Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")]
# EmailStr lowercases only the domain ("Asha@Example.COM" -> "Asha@example.com"); we lowercase all of it,
# so "Asha@x.com" and "asha@x.com" are one account. The table's CHECK refuses anything not lowercase.
Email = Annotated[EmailStr, Field(max_length=120), AfterValidator(str.lower)]


class UserCreate(BaseModel):  # no `role`: a "role" sent at signup is ignored, everyone starts as Role.USER
    username: Username
    email: Email
    password: Annotated[str, Field(min_length=8, max_length=128)]


class UserUpdate(BaseModel):  # no `role`: only `claimwise-admin` changes it
    username: Username | None = None
    email: Email | None = None


class UserResponse(BaseModel):
    id: int
    username: str
    email: EmailStr
    role: Role
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)