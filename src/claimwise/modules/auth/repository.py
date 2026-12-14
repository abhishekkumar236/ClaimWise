from datetime import timedelta
from uuid import uuid4

from sqlalchemy import ColumnElement, Update, func, insert, select, update

from claimwise.db.database import SessionFactory
from claimwise.modules.auth.models import RefreshToken


class RefreshTokenRepository:
    """All reads and writes of the refresh_tokens table. Expiry uses the database clock (now()), not the app's."""

    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def add(self, user_id: int, token_hash: str, lifetime: timedelta) -> None:
        """A new login: the first token of a new family."""
        statement = insert(RefreshToken).values(
            user_id=user_id, family_id=uuid4(), token_hash=token_hash, expires_at=func.now() + lifetime
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def rotate(self, old_hash: str, new_hash: str, lifetime: timedelta) -> int | None:
        """Swaps a live token for a new one in the same family, in one transaction; returns the user id.

        None when the old token is unknown, expired, revoked or already used. "Already used" means a copy is
        being replayed (stolen, or two tabs refreshing at once): we can't tell which, so the whole family is
        revoked and whoever holds the newest token must log in again.
        Safe with concurrent calls: the conditional UPDATE lets exactly one of them mark the token used."""
        claim = (
            update(RefreshToken)
            .where(
                RefreshToken.token_hash == old_hash,
                RefreshToken.used_at.is_(None),
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > func.now(),
            )
            .values(used_at=func.now())
            .returning(RefreshToken.user_id, RefreshToken.family_id)
        )
        async with self._sessions.begin() as session:
            row = (await session.execute(claim)).one_or_none()
            if row is None:
                used_family = select(RefreshToken.family_id).where(
                    RefreshToken.token_hash == old_hash, RefreshToken.used_at.is_not(None)
                )
                await session.execute(self._revoke(RefreshToken.family_id.in_(used_family)))
                return None  # the block still commits, so the revocation is saved
            await session.execute(
                insert(RefreshToken).values(
                    user_id=row.user_id, family_id=row.family_id, token_hash=new_hash, expires_at=func.now() + lifetime
                )
            )
            return int(row.user_id)

    async def revoke_family(self, token_hash: str) -> None:
        """Logout: every token of this login stops working. An unknown token changes nothing."""
        family = select(RefreshToken.family_id).where(RefreshToken.token_hash == token_hash)
        async with self._sessions.begin() as session:
            await session.execute(self._revoke(RefreshToken.family_id.in_(family)))

    def _revoke(self, condition: ColumnElement[bool]) -> Update:
        return update(RefreshToken).where(condition, RefreshToken.revoked_at.is_(None)).values(revoked_at=func.now())
