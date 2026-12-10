import asyncio
import logging
import signal
from pathlib import Path
from types import FrameType

from claimwise.core.config import get_settings
from claimwise.db.database import Database
from claimwise.documents.document_repository import DocumentRepository
from claimwise.embeddings.openrouter_embedder import OpenRouterEmbedder
from claimwise.embeddings.qdrant_store import QdrantStore
from claimwise.ingestion.chunk_extractor import ChunkExtractor
from claimwise.ingestion.text_chunker import TextChunker
from claimwise.storage.local_storage import LocalStorage
from claimwise.workers.cpu_pool import CpuPool
from claimwise.workers.ingestion_pipeline import IngestionPipeline
from claimwise.workers.ingestion_worker import IngestionWorker

logger = logging.getLogger(__name__)


async def run_worker() -> None:
    settings = get_settings()
    database = Database(settings.database_url)
    vector_store = QdrantStore(settings.qdrant_url, settings.qdrant_collection, settings.embedding_dim)
    cpu_pool = CpuPool(settings.worker_cpu_percent)
    try:
        await vector_store.initialize()
        pipeline = IngestionPipeline(
            storage=LocalStorage(Path("data")),  # the same folder the API saves uploads to
            cpu_pool=cpu_pool,
            extractor=ChunkExtractor(TextChunker(settings.chunk_size, settings.chunk_overlap)),
            embedder=OpenRouterEmbedder(settings.openrouter_api_key, settings.embedding_model, settings.embedding_dim),
            vector_store=vector_store,
            embedding_batch_size=settings.embedding_batch_size,
            embedding_concurrency=settings.embedding_concurrency,
        )
        worker = IngestionWorker(
            repository=DocumentRepository(database.sessions),
            pipeline=pipeline,
            concurrency=settings.worker_concurrency,
            poll_seconds=settings.worker_poll_seconds,
            lease_seconds=settings.job_lease_seconds,
            max_attempts=settings.job_max_attempts,
        )
        _stop_on_signals(worker)
        logger.info("CPU pool: %d processes (%d%% of CPUs)", cpu_pool.size, settings.worker_cpu_percent)
        await worker.run()
    finally:
        cpu_pool.close()
        await vector_store.close()
        await database.close()


def _stop_on_signals(worker: IngestionWorker) -> None:
    """First Ctrl+C (or SIGTERM from Docker) finishes the jobs in progress, then exits.
    A second Ctrl+C exits at once; unfinished jobs are taken again when their lease ends."""
    loop = asyncio.get_running_loop()

    def handle(signum: int, frame: FrameType | None) -> None:
        logger.info("stopping after the jobs in progress (press Ctrl+C again to quit now)")
        signal.signal(signal.SIGINT, signal.default_int_handler)
        loop.call_soon_threadsafe(worker.stop)

    signal.signal(signal.SIGINT, handle)
    signal.signal(signal.SIGTERM, handle)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(run_worker())


if __name__ == "__main__":  # `python -m claimwise.workers.main`; pool processes re-import this file on Windows
    main()
