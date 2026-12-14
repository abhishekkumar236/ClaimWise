from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from claimwise.db.database import SessionFactory
from claimwise.modules.users.models import User


class UsernameTakenError(Exception):
    pass


class EmailTakenError(Exception):
    pass


class UserRepository:
    """All reads and writes of the users table. One short transaction per method."""

    # Names of the unique constraints in Postgres; the error tells us which one refused a write.
    _USERNAME_UNIQUE = "users_username_key"  # Postgres's default name for the unnamed unique on username
    _EMAIL_UNIQUE = "uq_users_email"

    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def add(self, user: User) -> User:
        try:
            async with self._sessions.begin() as session:  # commit on success, rollback on error
                session.add(user)
        except IntegrityError as error:
            taken = self._taken_error(error)
            if taken is None:
                raise  # some other constraint: not a "taken" case, keep the original error
            raise taken from error
        return user  # `id` was filled in by INSERT … RETURNING at commit

    async def get(self, user_id: int) -> User | None:
        async with self._sessions() as session:  # reading only: no begin() needed
            return await session.get(User, user_id)

    async def get_by_username(self, username: str) -> User | None:
        async with self._sessions() as session:
            return await session.scalar(select(User).where(User.username == username))

    async def get_by_email(self, email: str) -> User | None:
        """`email` must already be lowercase, as stored. Uses the uq_users_email index."""
        async with self._sessions() as session:
            return await session.scalar(select(User).where(User.email == email))

    async def list(self, offset: int, limit: int) -> list[User]:  # every list is paginated
        async with self._sessions() as session:
            return list(await session.scalars(select(User).order_by(User.id).offset(offset).limit(limit)))

    async def update_email(self, user_id: int, email: str) -> bool:
        """One UPDATE statement: no load-modify-save round trip. False when no such user."""
        statement = update(User).where(User.id == user_id).values(email=email).returning(User.id)
        async with self._sessions.begin() as session:
            return (await session.execute(statement)).one_or_none() is not None

    async def update(self, user_id: int, changes: dict[str, str]) -> User | None:
        """One UPDATE … RETURNING with only the given columns, e.g. {"email": "new@x.com"}. None when no such user."""
        statement = update(User).where(User.id == user_id).values(**changes).returning(User)
        try:
            async with self._sessions.begin() as session:
                return (await session.execute(statement)).scalar_one_or_none()
        except IntegrityError as error:
            taken = self._taken_error(error)
            if taken is None:
                raise  # some other constraint: not a "taken" case, keep the original error
            raise taken from error

    async def set_role(self, user_id: int, role: str) -> bool:
        """False when no such user. The ck_users_role CHECK refuses anything but 'user' or 'admin'."""
        statement = update(User).where(User.id == user_id).values(role=role).returning(User.id)
        async with self._sessions.begin() as session:
            return (await session.execute(statement)).one_or_none() is not None

    async def delete(self, user_id: int) -> bool:
        async with self._sessions.begin() as session:
            return (await session.execute(delete(User).where(User.id == user_id).returning(User.id))).one_or_none() is not None

    def _taken_error(self, error: IntegrityError) -> UsernameTakenError | EmailTakenError | None:
        """Which unique constraint refused the write -> the matching error, or None for any other violation.
        asyncpg's own error (error.orig.__cause__) carries the constraint name, e.g. "uq_users_email"."""
        constraint = getattr(error.orig.__cause__, "constraint_name", None) if error.orig else None
        if constraint == self._USERNAME_UNIQUE:
            return UsernameTakenError()
        if constraint == self._EMAIL_UNIQUE:
            return EmailTakenError()
        return None
        