import asyncio
import logging
from concurrent.futures.process import BrokenProcessPool
from itertools import batched
from uuid import uuid5

from claimwise.embeddings.embedder import Embedder, EmbeddingError
from claimwise.embeddings.qdrant_store import QdrantStore, VectorData, day_number
from claimwise.ingestion.chunk_extractor import ChunkExtractor
from claimwise.modules.documents.repository import Activation, ClaimedJob
from claimwise.storage.storage import Storage
from claimwise.workers.cpu_pool import CpuPool

logger = logging.getLogger(__name__)


class JobError(Exception):
    """A step failed. `code` is stored on the version and shown to clients, so it never changes.
    `message` is written by us (never raw exception text) because clients see it too."""

    def __init__(self, code: str, message: str, retryable: bool) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class IngestionPipeline:
    """One version (one uploaded file), start to end: read file -> parse + chunk (CPU pool) -> embed -> save to Qdrant.

    Safe to run twice for the same version: chunk ids are fixed per version + chunk number,
    so a re-run overwrites the same points and deletes any extra ones left from before.
    """

    def __init__(
        self,
        storage: Storage,
        cpu_pool: CpuPool,
        extractor: ChunkExtractor,
        embedder: Embedder,
        vector_store: QdrantStore,
        embedding_batch_size: int,
        embedding_concurrency: int,
    ) -> None:
        self._storage = storage
        self._cpu_pool = cpu_pool
        self._extractor = extractor
        self._embedder = embedder
        self._vector_store = vector_store
        self._batch_size = embedding_batch_size
        # Shared by every job in this worker: the embedding API's rate limit is per API key, not per job.
        self._embedding_slots = asyncio.Semaphore(embedding_concurrency)

    async def run(self, job: ClaimedJob) -> int:
        """Returns the number of chunks saved. Raises JobError."""
        content = await self._read(job)
        chunks = await self._chunk(job, content)
        vectors = await self._embed(chunks)
        await self._save(job, chunks, vectors)
        return len(chunks)

    async def _read(self, job: ClaimedJob) -> bytes:
        try:
            return await self._storage.get(job.storage_key)
        except FileNotFoundError as error:
            raise JobError("file_missing", "The uploaded file is no longer in storage", retryable=False) from error

    async def _chunk(self, job: ClaimedJob, content: bytes) -> list[str]:
        try:
            chunks = await self._cpu_pool.run(self._extractor.extract, job.file_type, content)
        except BrokenProcessPool as error:
            raise JobError("worker_crashed", "A parsing process stopped unexpectedly", retryable=True) from error
        except Exception as error:
            # The parsers raise many types (PdfReadError, BadZipFile, ...): any of them means a broken file.
            logger.warning("version %s: parsing failed: %r", job.version_id, error)
            raise JobError(
                "parse_failed", f"The file could not be read as {job.file_type.upper()}", retryable=False
            ) from error
        if not chunks:
            raise JobError(
                "no_text",
                "No text was found in the file (scanned documents need OCR, which is not supported yet)",
                retryable=False,
            )
        return chunks

    async def _embed(self, chunks: list[str]) -> list[list[float]]:
        batches = [list(batch) for batch in batched(chunks, self._batch_size)]
        try:
            results = await asyncio.gather(*(self._embed_batch(batch) for batch in batches))
        except EmbeddingError as error:
            raise JobError("embedding_failed", "Creating embeddings failed", error.retryable) from error
        return [vector for batch_vectors in results for vector in batch_vectors]

    async def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        async with self._embedding_slots:
            return await self._embedder.embed(batch)

    async def _save(self, job: ClaimedJob, chunks: list[str], vectors: list[list[float]]) -> None:
        version_id = str(job.version_id)
        # The same for every chunk of this version. The search filters read these (design 11.2).
        common: dict[str, str | int | bool] = {
            "document_id": str(job.document_id),
            "version_id": version_id,
            "version_number": job.version_number,
            "title": job.title,
            "file_type": job.file_type,
            "shared": job.owner_id is None,
            "live": False,  # hidden from searches until activation (publish) shows the whole version at once
            "effective_from": day_number(job.effective_from),
            "effective_to": day_number(job.effective_to),  # a placeholder: activation writes the real end (D30)
        }
        if job.owner_id is not None:
            common["owner_id"] = job.owner_id  # shared chunks have no owner_id at all
        points = [
            VectorData(
                # From the version, so version 2's chunk 0 never overwrites version 1's chunk 0.
                id=str(uuid5(job.version_id, str(index))),
                vector=vector,
                text=chunk,
                payload={**common, "chunk_index": index},
            )
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
        ]
        try:
            await self._vector_store.save_embeddings(points)
            await self._vector_store.delete_chunks_from(version_id, first_index=len(points))
        except Exception as error:
            # Qdrant down, timeout, ... Upserts are idempotent, so trying the whole step again is safe.
            logger.warning("version %s: saving to Qdrant failed: %r", job.version_id, error)
            raise JobError("vector_store_failed", "Saving the chunks failed", retryable=True) from error

    async def publish(self, activation: Activation) -> None:
        """The Qdrant part of activation (design 5.3), called by the repository while it holds the document lock.
        Safe to repeat: setting the same values again changes nothing."""
        try:
            # This version first, shown and given its end date in one call; then the older versions' new ends.
            # In between, a date can have two versions in force, never none (D30).
            await self._vector_store.update_version(
                str(activation.version_id), {"live": True, "effective_to": day_number(activation.effective_to)}
            )
            for version_id, end in activation.other_ends.items():
                await self._vector_store.update_version(str(version_id), {"effective_to": day_number(end)})
        except Exception as error:
            logger.warning("version %s: activating in Qdrant failed: %r", activation.version_id, error)
            raise JobError("vector_store_failed", "Making the chunks searchable failed", retryable=True) from error
