from dataclasses import dataclass
from datetime import timedelta

from claimwise.core.password_hasher import PasswordHasher
from claimwise.modules.auth.repository import RefreshTokenRepository
from claimwise.modules.auth.token_service import TokenService
from claimwise.modules.users.models import Role, User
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
    """Signup, login, refresh and logout."""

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
        return user, await self._start_session(user)

    async def login(self, login: str, password: str) -> tuple[User, SessionTokens]:
        user = await self._users.find_user_by_login(login)
        if user is None:
            await self._password_hasher.verify(self._DUMMY_HASH, password)
            raise InvalidCredentialsError
        if not await self._password_hasher.verify(user.password_hash, password):
            raise InvalidCredentialsError
        return user, await self._start_session(user)

    async def refresh(self, refresh_token: str) -> SessionTokens:
        new_token, new_hash = self._tokens.new_refresh_token()
        old_hash = self._tokens.hash_refresh_token(refresh_token)
        user_id = await self._refresh_tokens.rotate(old_hash, new_hash, self._refresh_token_ttl)
        if user_id is None:
            raise InvalidRefreshTokenError
        # The role is read fresh here, so a promotion or demotion reaches the access token at the next refresh.
        try:
            user = await self._users.get_user(user_id)
        except UserNotFoundError as error:  # deleted between the two queries; its tokens are gone too
            raise InvalidRefreshTokenError from error
        return self._session_tokens(user, new_token)

    async def logout(self, refresh_token: str) -> None:
        await self._refresh_tokens.revoke_family(self._tokens.hash_refresh_token(refresh_token))

    async def _start_session(self, user: User) -> SessionTokens:
        """A new login session: a fresh refresh-token family plus an access token."""
        refresh_token, refresh_hash = self._tokens.new_refresh_token()
        await self._refresh_tokens.add(user.id, refresh_hash, self._refresh_token_ttl)
        return self._session_tokens(user, refresh_token)

    def _session_tokens(self, user: User, refresh_token: str) -> SessionTokens:
        access_token = self._tokens.create_access_token(user.id, Role(user.role))
        return SessionTokens(access_token=access_token, refresh_token=refresh_token)
