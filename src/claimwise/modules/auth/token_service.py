import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from pydantic import BaseModel, Field, ValidationError

from claimwise.modules.users.models import Role


class InvalidTokenError(Exception):
    """An access token that is malformed, expired, signed with another key, or not an access token."""


@dataclass(frozen=True)
class Identity:
    """Who is calling, read from the access token alone (no database). The role can be up to
    access_token_minutes old: a promotion or demotion shows after the next refresh."""

    user_id: int
    role: Role


class _AccessClaims(BaseModel):
    sub: str = Field(pattern=r"^[1-9][0-9]{0,9}$")  # the user id, as a string (the JWT standard wants a string)
    type: Literal["access"]
    role: Role


class TokenService:
    """Makes and checks login tokens.

    Access token: a signed JWT, checked without the database, e.g. payload
        {"sub": "42", "type": "access", "role": "user", "iat": 1765700000, "exp": 1765700900}
    Refresh token: 64 random characters with no meaning inside; the database keeps only its SHA-256.
    """

    _ALGORITHM = "HS256"

    def __init__(self, secret: str, access_token_ttl: timedelta) -> None:
        self._secret = secret
        self.access_token_ttl = access_token_ttl

    def create_access_token(self, user_id: int, role: Role) -> str:
        now = datetime.now(UTC)
        claims: dict[str, str | datetime] = {
            "sub": str(user_id),
            "type": "access",
            "role": role.value,
            "iat": now,
            "exp": now + self.access_token_ttl,
        }
        return jwt.encode(claims, self._secret, algorithm=self._ALGORITHM)

    def read_access_token(self, token: str) -> Identity:
        """Who a valid access token belongs to, else InvalidTokenError.
        `algorithms` is fixed: a token claiming "none" or another algorithm is refused, never trusted."""
        try:
            payload = jwt.decode(
                token, self._secret, algorithms=[self._ALGORITHM], options={"require": ["sub", "exp", "iat"]}
            )
            claims = _AccessClaims.model_validate(payload)
            return Identity(user_id=int(claims.sub), role=claims.role)
        except (jwt.PyJWTError, ValidationError) as error:
            raise InvalidTokenError from error

    def new_refresh_token(self) -> tuple[str, str]:
        """(token for the client, hash for the database)."""
        token = secrets.token_urlsafe(48)  # 48 random bytes -> 64 characters
        return token, self.hash_refresh_token(token)

    def hash_refresh_token(self, token: str) -> str:
        # SHA-256, not Argon2: the token is already 384 random bits, so there is nothing to guess,
        # and a fast hash lets us look the token up by its hash.
        return hashlib.sha256(token.encode()).hexdigest()
