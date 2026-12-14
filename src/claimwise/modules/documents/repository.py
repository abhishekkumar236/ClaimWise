from dataclasses import dataclass
from datetime import timedelta
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import func, select, update

from claimwise.db.database import SessionFactory
from claimwise.ingestion.parser import FileType
from claimwise.modules.documents.models import Document, DocumentStatus


@dataclass(frozen=True)
class ClaimedJob:
    """A document a worker has taken. `claim_token` proves the worker still owns it when it finishes."""

    document_id: UUID
    claim_token: UUID
    storage_key: str
    file_name: str
    file_type: FileType
    attempts: int  # including this one: 1 on the first try


class DocumentRepository:
    """All reads and writes of the documents table."""

    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def add(self, document: Document) -> None:
        async with self._sessions.begin() as session:
            session.add(document)

    async def get(self, document_id: UUID) -> Document | None:
        async with self._sessions() as session:
            return await session.get(Document, document_id)

    async def claim_next(self, lease_seconds: int, max_attempts: int) -> ClaimedJob | None:
        """Takes the job that has waited longest, or None. Safe with many workers at once:
        SKIP LOCKED makes each worker skip rows another worker is claiming, so no job is taken twice.
        A `processing` row whose lease ended (its worker crashed) can be claimed again."""
        candidate = (
            select(Document.id)
            .where(
                Document.status.in_((DocumentStatus.QUEUED, DocumentStatus.PROCESSING)),
                Document.run_after <= func.now(),
                Document.attempts < max_attempts,
            )
            .order_by(Document.run_after)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        claim = (
            update(Document)
            .where(Document.id == candidate)
            .values(
                status=DocumentStatus.PROCESSING,
                attempts=Document.attempts + 1,
                claim_token=uuid4(),
                run_after=func.now() + timedelta(seconds=lease_seconds),
            )
            .returning(
                Document.id,
                Document.claim_token,
                Document.storage_key,
                Document.file_name,
                Document.file_type,
                Document.attempts,
            )
        )
        async with self._sessions.begin() as session:
            row = (await session.execute(claim)).one_or_none()
        if row is None:
            return None
        return ClaimedJob(
            document_id=row.id,
            claim_token=row.claim_token,
            storage_key=row.storage_key,
            file_name=row.file_name,
            file_type=cast(FileType, row.file_type),  # the table's CHECK allows only these values
            attempts=row.attempts,
        )

    async def fail_expired(self, max_attempts: int) -> int:
        """Jobs whose worker died on the last allowed attempt are never claimed again: mark them failed."""
        statement = (
            update(Document)
            .where(
                Document.status == DocumentStatus.PROCESSING,
                Document.run_after <= func.now(),
                Document.attempts >= max_attempts,
            )
            .values(
                status=DocumentStatus.FAILED,
                claim_token=None,
                error_code="timed_out",
                error_message="Processing did not finish in time on the last attempt",
            )
            .returning(Document.id)
        )
        async with self._sessions.begin() as session:
            return len((await session.execute(statement)).all())

    async def mark_ready(self, job: ClaimedJob, chunk_count: int) -> bool:
        return await self._finish(
            job,
            status=DocumentStatus.READY,
            chunk_count=chunk_count,
            claim_token=None,
            error_code=None,
            error_message=None,
        )

    async def schedule_retry(self, job: ClaimedJob, delay_seconds: float, error_code: str, error_message: str) -> bool:
        return await self._finish(
            job,
            status=DocumentStatus.QUEUED,
            run_after=func.now() + timedelta(seconds=delay_seconds),
            claim_token=None,
            error_code=error_code,  # the last error, so the status endpoint can show why it is waiting
            error_message=error_message,
        )

    async def mark_failed(self, job: ClaimedJob, error_code: str, error_message: str) -> bool:
        return await self._finish(
            job,
            status=DocumentStatus.FAILED,
            claim_token=None,
            error_code=error_code,
            error_message=error_message,
        )

    async def _finish(self, job: ClaimedJob, **values: object) -> bool:
        """False when the worker lost the job (its lease ended and another worker claimed it)."""
        statement = (
            update(Document)
            .where(Document.id == job.document_id, Document.claim_token == job.claim_token)
            .values(**values)
            .returning(Document.id)
        )
        async with self._sessions.begin() as session:
            return (await session.execute(statement)).one_or_none() is not None
