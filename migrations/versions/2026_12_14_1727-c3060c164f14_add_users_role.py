"""add users role

Revision ID: c3060c164f14
Revises: c6696ba36c66
Create Date: 2026-12-14 17:27:31.419095

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c3060c164f14'
down_revision: str | Sequence[str] | None = 'c6696ba36c66'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Written by hand: autogenerate would add the column but never the CHECK constraint.
def upgrade() -> None:
    # The server default fills existing rows with 'user', so NOT NULL holds from the start.
    op.add_column("users", sa.Column("role", sa.String(length=10), server_default="user", nullable=False))
    op.create_check_constraint("ck_users_role", "users", "role IN ('user', 'admin')")


def downgrade() -> None:
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_column("users", "role")
