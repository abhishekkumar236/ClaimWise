import asyncio
import logging
import random
import time

from claimwise.modules.documents.repository import ClaimedJob, DocumentRepository
from claimwise.workers.ingestion_pipeline import IngestionPipeline, JobError

logger = logging.getLogger(__name__)


class IngestionWorker:
    """Takes queued versions from Postgres and runs the pipeline on them, `concurrency` at a time.

    1. Each slot claims one job (Postgres decides who gets it, so many workers can run at once).
    2. The job runs; the result is written only if this worker still owns the job.
    3. A failed job is retried later with a growing wait, up to max_attempts, then marked failed.
    4. If the worker dies, its jobs' leases run out and another worker takes them.
    """

    def __init__(
        self,
        repository: DocumentRepository,
        pipeline: IngestionPipeline,
        concurrency: int,
        poll_seconds: float,
        lease_seconds: int,
        max_attempts: int,
        retry_base_seconds: float = 30.0,
        retry_max_seconds: float = 900.0,
    ) -> None:
        self._repository = repository
        self._pipeline = pipeline
        self._concurrency = concurrency
        self._poll_seconds = poll_seconds
        self._lease_seconds = lease_seconds
        self._max_attempts = max_attempts
        self._retry_base_seconds = retry_base_seconds
        self._retry_max_seconds = retry_max_seconds
        self._stopping = asyncio.Event()

    def stop(self) -> None:
        """Stop taking new jobs; run() returns once the jobs in progress are finished."""
        self._stopping.set()

    async def run(self) -> None:
        logger.info("worker started: %d slots", self._concurrency)
        await asyncio.gather(*(self._slot() for _ in range(self._concurrency)))
        logger.info("worker stopped")

    async def _slot(self) -> None:
        while not self._stopping.is_set():
            job = await self._next_job()
            if job is None:
                await self._sleep(self._poll_seconds)
                continue
            try:
                await self.process(job)
            except Exception:
                # Writing the result failed (database down). Keep the slot alive: when the lease
                # ends, the job is claimed again and re-run, which is safe.
                logger.exception("version %s: could not record the result", job.version_id)
                await self._sleep(self._poll_seconds)

    async def _next_job(self) -> ClaimedJob | None:
        try:
            await self._repository.fail_expired(self._max_attempts)
            return await self._repository.claim_next(self._lease_seconds, self._max_attempts)
        except Exception:
            logger.exception("could not claim a job (database unavailable?)")
            return None

    async def process(self, job: ClaimedJob) -> None:
        logger.info("version %s: attempt %d started", job.version_id, job.attempts)
        started = time.perf_counter()
        try:
            chunk_count = await self._pipeline.run(job)
            # Makes the version searchable; publish() is the Qdrant part, run while the document is locked.
            activated = await self._repository.activate(job, chunk_count, self._pipeline.publish)
        except JobError as error:
            await self._record_failure(job, error)
            return
        except Exception:
            # A bug, or the database failing during activation: keep the traceback and treat it as retryable.
            logger.exception("version %s: unexpected error", job.version_id)
            await self._record_failure(job, JobError("internal_error", "Processing failed", retryable=True))
            return
        if activated:
            logger.info(
                "version %s: ready, %d chunks in %.1fs", job.version_id, chunk_count, time.perf_counter() - started
            )
        else:
            logger.warning(
                "version %s: finished, but no longer this worker's job (lease ended, or document deleted)",
                job.version_id,
            )

    async def _record_failure(self, job: ClaimedJob, error: JobError) -> None:
        if error.retryable and job.attempts < self._max_attempts:
            delay = self._retry_delay(job.attempts)
            await self._repository.schedule_retry(job, delay, error.code, error.message)
            logger.warning("version %s: %s, retry in %.0fs", job.version_id, error.code, delay)
        else:
            await self._repository.mark_failed(job, error.code, error.message)
            logger.error("version %s: failed: %s", job.version_id, error.code)

    def _retry_delay(self, attempts: int) -> float:
        """30s, 60s, 120s, ... up to 15 min, times a random 0.5-1.0 so failed jobs don't all return at once."""
        delay = min(self._retry_max_seconds, self._retry_base_seconds * 2.0 ** (attempts - 1))
        return delay * random.uniform(0.5, 1.0)

    async def _sleep(self, seconds: float) -> None:
        """Like asyncio.sleep, but wakes up at once when stop() is called."""
        try:
            await asyncio.wait_for(self._stopping.wait(), timeout=seconds)
        except TimeoutError:
            pass
