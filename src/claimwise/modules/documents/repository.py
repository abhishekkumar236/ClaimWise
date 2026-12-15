from dataclasses import dataclass
from datetime import timedelta
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError

from claimwise.db.database import SessionFactory
from claimwise.db.errors import violated_constraint
from claimwise.ingestion.parser import FileType
from claimwise.modules.documents.models import Document, DocumentStatus, DocumentVersion


@dataclass(frozen=True)
class ClaimedJob:
    """A document a worker has taken. `claim_token` proves the worker still owns it when it finishes."""

    document_id: UUID
    claim_token: UUID
    storage_key: str
    file_name: str
    file_type: FileType
    attempts: int  # including this one: 1 on the first try


class DuplicateFileError(Exception):
    """This owner (or the shared library) already holds a file with the same SHA-256."""


class DocumentRepository:
    """All reads and writes of the documents and document_versions tables."""

    _DUPLICATE_FILE = "uq_document_versions_owner_id_sha256"

    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def add(self, document: Document, version: DocumentVersion) -> None:
        """A new document and its first version, in one transaction. DuplicateFileError when the unique index finds
        the same file for the same owner: the database decides, so two identical uploads at once can't both pass."""
        try:
            async with self._sessions.begin() as session:
                session.add(document)
                await session.flush()  # INSERT the document now: the version's foreign key needs its row
                session.add(version)
        except IntegrityError as error:
            if violated_constraint(error) == self._DUPLICATE_FILE:
                raise DuplicateFileError from error
            raise

    async def get_visible(self, document_id: UUID, user_id: int) -> tuple[Document, list[DocumentVersion]] | None:
        """The document with its versions (1, 2, 3, ...) if `user_id` may see it, else None. Not yours and not found
        give the same None, so nobody can find out which ids exist."""
        async with self._sessions() as session:
            document = await session.scalar(
                select(Document).where(Document.id == document_id, self._visible_to(user_id))
            )
            if document is None:
                return None
            versions = await session.scalars(
                select(DocumentVersion)
                .where(DocumentVersion.document_id == document_id)
                .order_by(DocumentVersion.version_number)
            )
            return document, list(versions)

    async def list_visible(
        self, user_id: int, offset: int, limit: int
    ) -> list[tuple[Document, DocumentVersion | None]]:
        """Shared documents and the user's own, newest first, each with its latest version (highest number).
        Two queries per page whatever its size: one for the documents, one for all their latest versions."""
        async with self._sessions() as session:
            documents = list(
                await session.scalars(
                    select(Document)
                    .where(self._visible_to(user_id))
                    .order_by(Document.created_at.desc(), Document.id.desc())  # id: a fixed order for equal times
                    .offset(offset)
                    .limit(limit)
                )
            )
            # DISTINCT ON keeps the first row per document_id; sorting by version_number DESC makes that the latest.
            latest = await session.scalars(
                select(DocumentVersion)
                .ext(distinct_on(DocumentVersion.document_id))
                .where(DocumentVersion.document_id.in_([document.id for document in documents]))
                .order_by(DocumentVersion.document_id, DocumentVersion.version_number.desc())
            )
            latest_by_document = {version.document_id: version for version in latest}
        # None only for a document without versions, which the API never creates (both are added in one transaction).
        return [(document, latest_by_document.get(document.id)) for document in documents]

    async def get(self, version_id: UUID) -> DocumentVersion | None:
        """One version by its id, with NO ownership check: for the worker's side only, never for an API route."""
        async with self._sessions() as session:
            return await session.get(DocumentVersion, version_id)

    def _visible_to(self, user_id: int) -> ColumnElement[bool]:
        """The ownership rule (D16), in one place: shared documents (no owner) plus the user's own.
        Admins get nothing more: they manage shared documents, not other users' private ones."""
        return or_(Document.owner_id.is_(None), Document.owner_id == user_id)

    async def claim_next(self, lease_seconds: int, max_attempts: int) -> ClaimedJob | None:
        """Takes the job that has waited longest, or None. Safe with many workers at once:
        SKIP LOCKED makes each worker skip rows another worker is claiming, so no job is taken twice.
        A `processing` row whose lease ended (its worker crashed) can be claimed again."""
        candidate = (
            select(DocumentVersion.id)
            .where(
                DocumentVersion.status.in_((DocumentStatus.QUEUED, DocumentStatus.PROCESSING)),
                DocumentVersion.run_after <= func.now(),
                DocumentVersion.attempts < max_attempts,
            )
            .order_by(DocumentVersion.run_after)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        claim = (
            update(DocumentVersion)
            .where(DocumentVersion.id == candidate)
            .values(
                status=DocumentStatus.PROCESSING,
                attempts=DocumentVersion.attempts + 1,
                claim_token=uuid4(),
                run_after=func.now() + timedelta(seconds=lease_seconds),
            )
            .returning(
                DocumentVersion.id,
                DocumentVersion.claim_token,
                DocumentVersion.storage_key,
                DocumentVersion.file_name,
                DocumentVersion.file_type,
                DocumentVersion.attempts,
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
            update(DocumentVersion)
            .where(
                DocumentVersion.status == DocumentStatus.PROCESSING,
                DocumentVersion.run_after <= func.now(),
                DocumentVersion.attempts >= max_attempts,
            )
            .values(
                status=DocumentStatus.FAILED,
                claim_token=None,
                error_code="timed_out",
                error_message="Processing did not finish in time on the last attempt",
            )
            .returning(DocumentVersion.id)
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
            update(DocumentVersion)
            .where(DocumentVersion.id == job.document_id, DocumentVersion.claim_token == job.claim_token)
            .values(**values)
            .returning(DocumentVersion.id)
        )
        async with self._sessions.begin() as session:
            return (await session.execute(statement)).one_or_none() is not None
