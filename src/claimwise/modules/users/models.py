from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from claimwise.db.base import Base


class Role(StrEnum):
    USER = "user"  # everyone who signs up
    ADMIN = "admin"  # also manages shared documents; made only with `claimwise-admin promote`, never via the API


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        # The app lowercases emails; this makes the database refuse any that slip past it, so the
        # unique constraint above really means "one account per email, whatever the case".
        CheckConstraint("email = lower(email)", name="ck_users_email_lowercase"),
        CheckConstraint("role IN ('user', 'admin')", name="ck_users_role"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    email: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String())  # Argon2id hash only, never the password itself
    role: Mapped[str] = mapped_column(String(10), default=Role.USER, server_default=Role.USER)  # a Role value
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )