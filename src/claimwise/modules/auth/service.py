from dataclasses import dataclass
from datetime import timedelta

from claimwise.core.password_hasher import PasswordHasher
from claimwise.modules.auth.repository import RefreshTokenRepository
from claimwise.modules.auth.token_service import InvalidTokenError, TokenService
from claimwise.modules.users.models import User
from claimwise.modules.users.service import UserNotFoundError, UserService


class InvalidCredentialsError(Exception):
    """Unknown login or wrong password. One error for both, so nobody can learn which accounts exist."""


class InvalidRefreshTokenError(Exception):
    pass


@dataclass(frozen=True)
class SessionTokens:
    """A login session's two tokens. How they reach the client (cookies) is the routes' job, not the service's."""

    access_token: str
    refresh_token: str


class AuthService:
    """Signup, login, refresh, logout, and who is calling (from an access token)."""

    # Hash of a random throwaway string, made with the same Argon2 settings as real hashes. Checking a password
    # against it when the login is unknown makes that answer take as long as a wrong password.
    _DUMMY_HASH = "$argon2id$v=19$m=65536,t=3,p=4$mSfD7wdWVI5M00BywiTyIQ$aN7i+VjTovh8+zCpsiNPogwfJAnqW7DiPgE34Cti0Gs"

    def __init__(
        self,
        users: UserService,
        password_hasher: PasswordHasher,
        tokens: TokenService,
        refresh_tokens: RefreshTokenRepository,
        refresh_token_ttl: timedelta,
    ) -> None:
        self._users = users
        self._password_hasher = password_hasher
        self._tokens = tokens
        self._refresh_tokens = refresh_tokens
        self._refresh_token_ttl = refresh_token_ttl

    async def signup(self, username: str, email: str, password: str) -> tuple[User, SessionTokens]:
        """Creates the account and logs it in. UsernameTakenError or EmailTakenError if either is taken."""
        user = await self._users.create_user(username, email, password)
        return user, await self._start_session(user.id)

    async def login(self, login: str, password: str) -> tuple[User, SessionTokens]:
        user = await self._users.find_user_by_login(login)
        if user is None:
            await self._password_hasher.verify(self._DUMMY_HASH, password)
            raise InvalidCredentialsError
        if not await self._password_hasher.verify(user.password_hash, password):
            raise InvalidCredentialsError
        return user, await self._start_session(user.id)

    async def refresh(self, refresh_token: str) -> SessionTokens:
        new_token, new_hash = self._tokens.new_refresh_token()
        old_hash = self._tokens.hash_refresh_token(refresh_token)
        user_id = await self._refresh_tokens.rotate(old_hash, new_hash, self._refresh_token_ttl)
        if user_id is None:
            raise InvalidRefreshTokenError
        return self._session_tokens(user_id, new_token)

    async def logout(self, refresh_token: str) -> None:
        await self._refresh_tokens.revoke_family(self._tokens.hash_refresh_token(refresh_token))

    async def current_user(self, access_token: str) -> User:
        """The user an access token belongs to; InvalidTokenError if the token is bad or the user was deleted."""
        user_id = self._tokens.read_access_token(access_token)
        try:
            return await self._users.get_user(user_id)
        except UserNotFoundError as error:
            raise InvalidTokenError from error

    async def _start_session(self, user_id: int) -> SessionTokens:
        """A new login session: a fresh refresh-token family plus an access token."""
        refresh_token, refresh_hash = self._tokens.new_refresh_token()
        await self._refresh_tokens.add(user_id, refresh_hash, self._refresh_token_ttl)
        return self._session_tokens(user_id, refresh_token)

    def _session_tokens(self, user_id: int, refresh_token: str) -> SessionTokens:
        return SessionTokens(access_token=self._tokens.create_access_token(user_id), refresh_token=refresh_token)
