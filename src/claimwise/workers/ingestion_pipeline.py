import asyncio
import logging
from concurrent.futures.process import BrokenProcessPool
from itertools import batched
from uuid import uuid5

from claimwise.documents.document_repository import ClaimedJob
from claimwise.embeddings.embedder import Embedder, EmbeddingError
from claimwise.embeddings.qdrant_store import QdrantStore, VectorData
from claimwise.ingestion.chunk_extractor import ChunkExtractor
from claimwise.storage.storage import Storage
from claimwise.workers.cpu_pool import CpuPool

logger = logging.getLogger(__name__)


class JobError(Exception):
    """A step failed. `code` is stored on the document and shown to clients, so it never changes.
    `message` is written by us (never raw exception text) because clients see it too."""

    def __init__(self, code: str, message: str, retryable: bool) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class IngestionPipeline:
    """One document, start to end: read file -> parse + chunk (CPU pool) -> embed -> save to Qdrant.

    Safe to run twice for the same document: chunk ids are fixed per document + chunk number,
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
            logger.warning("document %s: parsing failed: %r", job.document_id, error)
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
        document_id = str(job.document_id)
        points = [
            VectorData(
                id=str(uuid5(job.document_id, str(index))),
                vector=vector,
                payload={
                    "document_id": document_id,
                    "chunk_index": index,
                    "text": chunk,
                    "file_name": job.file_name,
                    "file_type": job.file_type,
                },
            )
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
        ]
        try:
            await self._vector_store.save_embeddings(points)
            await self._vector_store.delete_chunks_from(document_id, first_index=len(points))
        except Exception as error:
            # Qdrant down, timeout, ... Upserts are idempotent, so trying the whole step again is safe.
            logger.warning("document %s: saving to Qdrant failed: %r", job.document_id, error)
            raise JobError("vector_store_failed", "Saving the chunks failed", retryable=True) from error
