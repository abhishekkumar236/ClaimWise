"""add document_versions document columns

Revision ID: e68151eb7463
Revises: a996ef720982
Create Date: 2026-12-15 12:13:05.720577

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'e68151eb7463'
down_revision: str | Sequence[str] | None = 'a996ef720982'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Written by hand: autogenerate would add the columns, but not the guard below.
def upgrade() -> None:
    # D26: existing rows have no document, owner or file hash, and SQL can't hash a file in storage. Nothing is
    # deployed, so instead of backfilling, refuse; the NOT NULL columns below would fail on rows anyway, less clearly.
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM document_versions)")):
        raise RuntimeError(
            "document_versions has rows. Delete them (and their files and Qdrant chunks) before this migration (D26)."
        )
    op.add_column("document_versions", sa.Column("document_id", sa.Uuid(), nullable=False))
    op.add_column("document_versions", sa.Column("owner_id", sa.Integer(), nullable=True))
    op.add_column("document_versions", sa.Column("version_number", sa.Integer(), nullable=False))
    op.add_column("document_versions", sa.Column("sha256", sa.String(length=64), nullable=False))
    op.add_column("document_versions", sa.Column("effective_from", sa.Date(), nullable=False))
    op.add_column("document_versions", sa.Column("effective_to", sa.Date(), nullable=True))
    op.create_foreign_key(
        "document_versions_document_id_fkey", "document_versions", "documents", ["document_id"], ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_document_versions_document_id_version_number", "document_versions", ["document_id", "version_number"]
    )
    op.create_unique_constraint(
        "uq_document_versions_owner_id_sha256", "document_versions", ["owner_id", "sha256"],
        postgresql_nulls_not_distinct=True,
    )


def downgrade() -> None:
    op.drop_constraint("uq_document_versions_owner_id_sha256", "document_versions", type_="unique")
    op.drop_constraint("uq_document_versions_document_id_version_number", "document_versions", type_="unique")
    op.drop_constraint("document_versions_document_id_fkey", "document_versions", type_="foreignkey")
    for column in ("effective_to", "effective_from", "sha256", "version_number", "owner_id", "document_id"):
        op.drop_column("document_versions", column)
