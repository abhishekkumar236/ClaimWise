from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from claimwise.db.base import Base


class RefreshToken(Base):
    """One refresh token. Only its SHA-256 is stored, so a copy of the database can't be used to log in.

    Each login starts a family (`family_id`); every refresh marks the old token used and adds a new one
    to the same family. Logout, or a used token coming back, revokes the whole family.

    Queries (per refresh, about every 15 min per active user, target < 5 ms):
        refresh:       WHERE token_hash = ?        -> unique index on token_hash
        revoke family: WHERE family_id = ?         -> ix_refresh_tokens_family_id (logout, reuse)
        user deleted:  ON DELETE CASCADE user_id   -> ix_refresh_tokens_user_id
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    family_id: Mapped[UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # SHA-256 hex
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # set when swapped for a new token
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # set by logout or reuse
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
