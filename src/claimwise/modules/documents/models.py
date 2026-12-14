from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Enum, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from claimwise.db.base import Base


class DocumentStatus(StrEnum):
    QUEUED = "queued"  # waiting for a worker (new, or waiting to retry)
    PROCESSING = "processing"  # a worker holds it until `run_after` (its lease)
    READY = "ready"  # chunks are in Qdrant
    FAILED = "failed"  # gave up; error_code says why


class Document(Base):
    """An uploaded file. The table is also the job queue for the ingestion worker.

    Claim query (claimwise-worker, about once per poll per idle slot, target < 5 ms):
        status IN ('queued', 'processing') AND run_after <= now() ORDER BY run_after LIMIT 1
        FOR UPDATE SKIP LOCKED  -> uses ix_documents_claimable
    """

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("file_type IN ('pdf', 'docx', 'html')", name="ck_documents_file_type"),
        Index(
            "ix_documents_claimable",
            "run_after",
            postgresql_where="status IN ('queued', 'processing')",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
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
