"""rename users password to password_hash

Revision ID: 0df6a08197fd
Revises: 409b856e927d
Create Date: 2026-12-14 12:56:11.838189

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0df6a08197fd'
down_revision: str | Sequence[str] | None = '409b856e927d'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Written by hand: autogenerate sees a rename as "drop password + add password_hash", which loses the data.
def upgrade() -> None:
    op.alter_column("users", "password", new_column_name="password_hash")


def downgrade() -> None:
    op.alter_column("users", "password_hash", new_column_name="password")
