from datetime import date, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from claimwise.db.base import Base


class DocumentStatus(StrEnum):
    QUEUED = "queued"  # waiting for a worker (new, or waiting to retry)
    PROCESSING = "processing"  # a worker holds it until `run_after` (its lease)
    READY = "ready"  # chunks are in Qdrant
    FAILED = "failed"  # gave up; error_code says why


class Document(Base):
    """The lasting document, e.g. "Health Insurance Master Circular". Each uploaded file of it is a DocumentVersion.

    Shared (owner_id NULL): uploaded by an admin, every logged-in user can see it.
    Private (owner_id = a user id): only that user can see it.

    Queries:
        list visible:    owner_id IS NULL OR owner_id = :me ORDER BY created_at DESC, paginated
                         (GET /documents, once per page view, target < 20 ms)       -> ix_documents_owner_id
        one document:    id = :id (GET /documents/{id}, each new version upload)    -> primary key
        account deleted: CASCADE on owner_id -> ix_documents_owner_id; SET NULL on created_by -> ix_documents_created_by
    """

    __tablename__ = "documents"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # NULL = shared. Deleting the user deletes their private documents (D25).
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # Who uploaded it, shared documents too. Becomes NULL when that account is deleted; the document stays (D25).
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(Text)  # default (set by the upload service): the first file's name
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DocumentVersion(Base):
    """One uploaded file of a document. The table is also the job queue for the ingestion worker.

    Claim query (claimwise-worker, about once per poll per idle slot, target < 5 ms):
        status IN ('queued', 'processing') AND run_after <= now() ORDER BY run_after LIMIT 1
        FOR UPDATE SKIP LOCKED  -> uses ix_document_versions_claimable
    Duplicate file (every upload, < 5 ms): owner_id, sha256 -> uq_document_versions_owner_id_sha256
    A document's versions (status page, next version number, document deleted): document_id = :id
        -> uq_document_versions_document_id_version_number (document_id is its first column)
    """

    __tablename__ = "document_versions"
    __table_args__ = (
        CheckConstraint("file_type IN ('pdf', 'docx', 'html')", name="ck_document_versions_file_type"),
        Index(
            "ix_document_versions_claimable",
            "run_after",
            postgresql_where="status IN ('queued', 'processing')",
        ),
        UniqueConstraint("document_id", "version_number", name="uq_document_versions_document_id_version_number"),
        # NULLS NOT DISTINCT: shared documents (owner_id NULL) count as one owner, so the shared library can't hold
        # the same file twice. Different owners may hold the same file.
        UniqueConstraint(
            "owner_id", "sha256", name="uq_document_versions_owner_id_sha256", postgresql_nulls_not_distinct=True
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    # Deleting the document deletes its versions (D26), so deleting an account reaches them too (D25).
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    owner_id: Mapped[int | None]  # copy of documents.owner_id (NULL = shared), for the duplicate rule above
    version_number: Mapped[int]  # 1, 2, 3, ... within its document
    sha256: Mapped[str] = mapped_column(String(64))  # of the file's bytes, as hex
    effective_from: Mapped[date]  # in force from this date (business time zone)
    effective_to: Mapped[date | None]  # empty while it is the newest; set when a newer version is activated (M3)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    file_name: Mapped[str] = mapped_column(Text)
    file_type: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int]
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(
            DocumentStatus,
            name="document_status",
            native_enum=False,  # VARCHAR + CHECK: adding a status later is a simple migration
            create_constraint=True,
            length=20,
            values_callable=lambda statuses: [status.value for status in statuses],
        ),
        default=DocumentStatus.QUEUED,
        server_default=DocumentStatus.QUEUED.value,
    )
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    # Queued: earliest time a worker may take it. Processing: when the worker's lease ends.
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # New value on every claim; only the worker holding it may finish the job.
    claim_token: Mapped[UUID | None]
    chunk_count: Mapped[int | None]
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
