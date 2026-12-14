"""users email unique and lowercase

Revision ID: c385f6f556d6
Revises: 0df6a08197fd
Create Date: 2026-12-14 13:09:07.801687

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c385f6f556d6'
down_revision: str | Sequence[str] | None = '0df6a08197fd'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Written by hand: autogenerate finds the unique constraint but never CHECK constraints.
def upgrade() -> None:
    # Existing rows first, or the CHECK below fails. If two rows differ only by case
    # ("A@x.com", "a@x.com") the unique constraint fails and nothing is applied: merge those accounts by hand.
    op.execute("UPDATE users SET email = lower(email) WHERE email <> lower(email)")
    op.create_unique_constraint("uq_users_email", "users", ["email"])
    op.create_check_constraint("ck_users_email_lowercase", "users", "email = lower(email)")


def downgrade() -> None:
    op.drop_constraint("ck_users_email_lowercase", "users", type_="check")
    op.drop_constraint("uq_users_email", "users", type_="unique")
