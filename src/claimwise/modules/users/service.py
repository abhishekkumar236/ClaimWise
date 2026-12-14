from claimwise.core.password_hasher import PasswordHasher
from claimwise.modules.users.models import Role, User
from claimwise.modules.users.repository import (
    UsernameTakenError,
    UserRepository,
)


class UserNotFoundError(Exception):
    pass


class UserService:

    def __init__(self, repository: UserRepository, password_hasher: PasswordHasher) -> None:
        self._repository = repository
        self._password_hasher = password_hasher

    async def create_user(
        self,
        username: str,
        email: str,
        password: str,
    ) -> User:

        # Cheap check first, so a taken name doesn't cost a slow hash. The unique index still decides races.
        existing_user = await self._repository.get_by_username(username)

        if existing_user:
            raise UsernameTakenError(username)

        user = User(
            username=username,
            email=email,
            password_hash=await self._password_hasher.hash(password),
        )

        return await self._repository.add(user)

    async def get_user(self, user_id: int) -> User:

        user = await self._repository.get(user_id)

        if user is None:
            raise UserNotFoundError(user_id)

        return user

    async def get_user_by_username(self, username: str) -> User:

        user = await self._repository.get_by_username(username)

        if user is None:
            raise UserNotFoundError(username)

        return user

    async def find_user_by_login(self, login: str) -> User | None:
        """`login` is what the user typed at login: a username ("asha") or an email ("Asha@Example.com").
        Usernames can't contain "@" (see schemas.Username), so "@" means email."""
        if "@" in login:
            return await self._repository.get_by_email(login.lower())  # emails are stored lowercase
        return await self._repository.get_by_username(login)

    async def list_users(
        self,
        offset: int = 0,
        limit: int = 20,
    ) -> list[User]:

        return await self._repository.list(offset, limit)

    async def update_user_email(
        self,
        user_id: int,
        email: str,
    ) -> None:

        updated = await self._repository.update_email(user_id, email)

        if not updated:
            raise UserNotFoundError(user_id)

    async def update_user(self, user_id: int, username: str | None, email: str | None) -> User:
        """Changes only the fields that are not None; with nothing to change it returns the user as is."""
        changes = {name: value for name, value in {"username": username, "email": email}.items() if value is not None}
        if not changes:
            return await self.get_user(user_id)

        user = await self._repository.update(user_id, changes)

        if user is None:
            raise UserNotFoundError(user_id)

        return user

    async def set_role(self, username: str, role: Role) -> bool:
        """Gives the user this role. False if they already had it (nothing written); UserNotFoundError if no such user.
        The user's access token keeps the old role until their next refresh (at most access_token_minutes)."""
        user = await self.get_user_by_username(username)
        if user.role == role:
            return False
        if not await self._repository.set_role(user.id, role):
            raise UserNotFoundError(username)  # deleted between the two queries
        return True

    async def delete_user(self, user_id: int) -> None:

        deleted = await self._repository.delete(user_id)

        if not deleted:
            raise UserNotFoundError(user_id)