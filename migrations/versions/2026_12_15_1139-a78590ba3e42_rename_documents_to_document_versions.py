"""rename documents to document_versions

Revision ID: a78590ba3e42
Revises: c3060c164f14
Create Date: 2026-12-15 11:39:58.159845

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a78590ba3e42'
down_revision: str | Sequence[str] | None = 'c3060c164f14'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Postgres's default names are "<table>_<suffix>": documents_pkey, documents_storage_key_key, documents_id_not_null, ...
_NOT_NULL_COLUMNS = (
    "id", "storage_key", "file_name", "file_type", "size_bytes", "status", "attempts", "run_after", "created_at",
    "updated_at",
)
_DEFAULT_NAME_SUFFIXES = ("pkey", "storage_key_key", *(f"{column}_not_null" for column in _NOT_NULL_COLUMNS))


# Written by hand: autogenerate sees a renamed table as "drop documents + create document_versions", which loses the
# rows. Each row is one file of a document (a version) and also the worker's job; the next migration creates the new
# `documents` table for the lasting document.
def upgrade() -> None:
    op.rename_table("documents", "document_versions")
    _rename_names(old="documents", new="document_versions")


def downgrade() -> None:
    _rename_names(old="document_versions", new="documents")
    op.rename_table("document_versions", "documents")


def _rename_names(old: str, new: str) -> None:
    """A table rename keeps the old names on its constraints and index. Renaming them makes a migrated database match
    one built from the models (the tests build theirs that way); code that catches a constraint by name needs that.
    The `document_status` CHECK is named after the status type, not the table, so it stays."""
    for suffix in _DEFAULT_NAME_SUFFIXES:
        op.execute(f"ALTER TABLE document_versions RENAME CONSTRAINT {old}_{suffix} TO {new}_{suffix}")
    op.execute(f"ALTER TABLE document_versions RENAME CONSTRAINT ck_{old}_file_type TO ck_{new}_file_type")
    op.execute(f"ALTER INDEX ix_{old}_claimable RENAME TO ix_{new}_claimable")
