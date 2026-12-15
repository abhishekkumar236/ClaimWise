from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import pairwise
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
    """A version a worker has taken, with what its chunks must carry in Qdrant.
    `claim_token` proves the worker still owns it when it finishes."""

    version_id: UUID
    document_id: UUID
    claim_token: UUID
    storage_key: str
    file_name: str
    file_type: FileType
    attempts: int  # including this one: 1 on the first try
    version_number: int
    title: str  # the document's
    owner_id: int | None  # None = shared
    effective_from: date
    effective_to: date | None  # None while it is the newest version


@dataclass(frozen=True)
class Activation:
    """What Qdrant must show before Postgres records a version as ready (design 5.3)."""

    version_id: UUID  # its chunks become live
    effective_to: date | None  # its end date; None = open (no newer ready version)
    other_ends: dict[UUID, date | None]  # other ready versions of the document whose end date changed


# Brings Qdrant to the state in `Activation`. Raising stops the activation: Postgres rolls back.
Publisher = Callable[[Activation], Awaitable[None]]


class DuplicateFileError(Exception):
    """This owner (or the shared library) already holds a file with the same SHA-256.
    `document_id`: the document holding it (None only if it was deleted in the meantime)."""

    def __init__(self, document_id: UUID | None) -> None:
        super().__init__(f"duplicate file, held by document {document_id}")
        self.document_id = document_id


class DocumentNotFoundError(Exception):
    """No document with this id that the user may see (unknown and someone else's look the same)."""


# Gets the locked document and its versions (1, 2, 3, ...); returns the new version, or raises to refuse it.
VersionBuilder = Callable[[Document, list[DocumentVersion]], DocumentVersion]


class DocumentRepository:
    """All reads and writes of the documents and document_versions tables."""

    _DUPLICATE_FILE = "uq_document_versions_owner_id_sha256"

    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def add(self, document: Document, version: DocumentVersion) -> None:
        """A new document and its first version, in one transaction. DuplicateFileError when the unique index finds
        the same file for the same owner: the database decides, so two identical uploads at once can't both pass."""
        owner_id, sha256 = version.owner_id, version.sha256  # plain values, still readable after a rollback
        try:
            async with self._sessions.begin() as session:
                session.add(document)
                await session.flush()  # INSERT the document now: the version's foreign key needs its row
                session.add(version)
        except IntegrityError as error:
            raise await self._duplicate_or_same(error, owner_id, sha256) from error

    async def add_version(self, document_id: UUID, user_id: int, build: VersionBuilder) -> DocumentVersion:
        """Adds a version to a document `user_id` may see, while holding a lock on the document row.

        Two uploads to one document at the same time take turns at the lock: the second one waits, then sees the
        first one's version, so they become versions 2 and 3, never two 2s. The unique index on
        (document_id, version_number) is the backstop if a future code path forgets the lock.
        DocumentNotFoundError: no such document for this user. DuplicateFileError: as in add()."""
        owner_id: int | None = None
        sha256 = ""
        try:
            async with self._sessions.begin() as session:
                # FOR UPDATE: other transactions that want this row wait here until we commit or roll back.
                document = await session.scalar(
                    select(Document).where(Document.id == document_id, self._visible_to(user_id)).with_for_update()
                )
                if document is None:
                    raise DocumentNotFoundError
                versions = await session.scalars(
                    select(DocumentVersion)
                    .where(DocumentVersion.document_id == document_id)
                    .order_by(DocumentVersion.version_number)
                )
                version = build(document, list(versions))  # the service's rules; raising here rolls back
                owner_id, sha256 = version.owner_id, version.sha256  # plain values, still readable after a rollback
                session.add(version)
            return version  # the commit (and so the INSERT) ran when the `with` block ended
        except IntegrityError as error:
            raise await self._duplicate_or_same(error, owner_id, sha256) from error

    async def _duplicate_or_same(self, error: IntegrityError, owner_id: int | None, sha256: str) -> Exception:
        """DuplicateFileError (with the document holding the file) if the duplicate rule refused the write; any
        other IntegrityError is a bug or a race we don't expect, so it goes up unchanged."""
        if violated_constraint(error) != self._DUPLICATE_FILE:
            return error
        # NULL never equals NULL in SQL, so a shared file (owner_id NULL) needs IS NULL. Both forms use the
        # unique index (owner_id, sha256).
        same_owner = DocumentVersion.owner_id.is_(None) if owner_id is None else DocumentVersion.owner_id == owner_id
        async with self._sessions() as session:
            holder = await session.scalar(
                select(DocumentVersion.document_id).where(same_owner, DocumentVersion.sha256 == sha256)
            )
        return DuplicateFileError(holder)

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
            # Naming a second table in WHERE makes this "UPDATE document_versions ... FROM documents": the document's
            # row joins in, so RETURNING can hand back its title in the same single statement.
            .where(DocumentVersion.id == candidate, DocumentVersion.document_id == Document.id)
            .values(
                status=DocumentStatus.PROCESSING,
                attempts=DocumentVersion.attempts + 1,
                claim_token=uuid4(),
                run_after=func.now() + timedelta(seconds=lease_seconds),
            )
            .returning(
                DocumentVersion.id,
                DocumentVersion.document_id,
                DocumentVersion.claim_token,
                DocumentVersion.storage_key,
                DocumentVersion.file_name,
                DocumentVersion.file_type,
                DocumentVersion.attempts,
                DocumentVersion.version_number,
                Document.title,
                DocumentVersion.owner_id,
                DocumentVersion.effective_from,
                DocumentVersion.effective_to,
            )
        )
        async with self._sessions.begin() as session:
            row = (await session.execute(claim)).one_or_none()
        if row is None:
            return None
        return ClaimedJob(
            version_id=row.id,
            document_id=row.document_id,
            claim_token=row.claim_token,
            storage_key=row.storage_key,
            file_name=row.file_name,
            file_type=cast(FileType, row.file_type),  # the table's CHECK allows only these values
            attempts=row.attempts,
            version_number=row.version_number,
            title=row.title,
            owner_id=row.owner_id,
            effective_from=row.effective_from,
            effective_to=row.effective_to,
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

    async def activate(self, job: ClaimedJob, chunk_count: int, publish: Publisher) -> bool:
        """Makes a processed version searchable (design 5.3, D30), holding locks on the document and its versions:
        1. checks that this worker still owns the job (False, nothing changed, if not);
        2. works out every end date from the ready versions plus this one;
        3. publish() updates Qdrant; if it raises, everything here rolls back;
        4. records this version as ready, and the new end dates, in Postgres.
        Two versions of one document finishing at once take turns at the locks, so the second sees the first."""
        async with self._sessions.begin() as session:
            # Same order as add_version (document, then versions), so the two can never deadlock.
            await session.execute(select(Document.id).where(Document.id == job.document_id).with_for_update())
            # Locked too: claim_next skips locked rows, so no worker can take this version in the meantime.
            versions = list(
                await session.scalars(
                    select(DocumentVersion).where(DocumentVersion.document_id == job.document_id).with_for_update()
                )
            )
            this = next((version for version in versions if version.id == job.version_id), None)
            if this is None or this.claim_token != job.claim_token:
                return False  # the lease ended and another worker owns it, or the document was deleted
            timeline = sorted(
                (version for version in versions if version.status == DocumentStatus.READY or version is this),
                key=lambda version: version.effective_from,  # unique: uploads require later dates (5.2)
            )
            # Each version ends where the next one starts; the last one stays open.
            # [v1 2024-05-29, v2 2026-04-01] -> {v1: 2026-04-01, v2: None}
            new_ends = {
                version.id: following.effective_from for version, following in pairwise(timeline)
            } | {timeline[-1].id: None}
            await publish(
                Activation(
                    version_id=this.id,
                    effective_to=new_ends[this.id],
                    other_ends={
                        version.id: new_ends[version.id]
                        for version in timeline
                        if version is not this and version.effective_to != new_ends[version.id]
                    },
                )
            )
            for version in timeline:
                version.effective_to = new_ends[version.id]  # SQLAlchemy writes only the values that changed
            this.status = DocumentStatus.READY
            this.chunk_count = chunk_count
            this.claim_token = None
            this.error_code = None
            this.error_message = None
        return True  # the commit ran when the `with` block ended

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
            .where(DocumentVersion.id == job.version_id, DocumentVersion.claim_token == job.claim_token)
            .values(**values)
            .returning(DocumentVersion.id)
        )
        async with self._sessions.begin() as session:
            return (await session.execute(statement)).one_or_none() is not None
