"""Shared test helpers: sample files, a fake embedder, and builders for the pipeline and worker."""

import asyncio
import hashlib
import time
from datetime import date
from io import BytesIO
from uuid import UUID, uuid4

from docx import Document as DocxDocument

from claimwise.embeddings.embedder import Embedder, EmbeddingError
from claimwise.embeddings.qdrant_store import QdrantStore
from claimwise.ingestion.chunk_extractor import ChunkExtractor
from claimwise.ingestion.parser import FileType
from claimwise.ingestion.text_chunker import TextChunker
from claimwise.modules.documents.models import Document, DocumentStatus, DocumentVersion
from claimwise.modules.documents.repository import DocumentRepository
from claimwise.storage.storage import Storage
from claimwise.workers.cpu_pool import CpuPool
from claimwise.workers.ingestion_pipeline import IngestionPipeline
from claimwise.workers.ingestion_worker import IngestionWorker

DIM = 8  # small vectors keep the test collections fast
CLAUSE = "The insurer shall reimburse hospitalisation expenses up to the sum insured subject to clause"


def build_pdf(lines: list[str], lines_per_page: int = 45) -> bytes:
    """A real text PDF built by hand. An empty `lines` gives one page with no text (like a scan)."""
    pages = [lines[i : i + lines_per_page] for i in range(0, len(lines), lines_per_page)] or [[]]
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for page_lines in pages:
        shown = b" ".join(b"(" + line.encode() + b") '" for line in page_lines)
        stream = b"BT /F1 9 Tf 40 800 Td 11 TL " + shown + b" ET" if page_lines else b""
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content_id = len(objects)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >>"
            b" /Contents %d 0 R >>" % content_id
        )
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [" + b" ".join(kids) + b"] /Count %d >>" % len(pages)
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def policy_lines(count: int, tag: str = "") -> list[str]:
    return [f"{CLAUSE} {tag}{n}." for n in range(count)]


def build_docx(paragraphs: list[str]) -> bytes:
    document = DocxDocument()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_html(paragraphs: list[str]) -> bytes:
    body = "".join(f"<p>{paragraph}</p>" for paragraph in paragraphs)
    return f"<html><head><script>var hidden = 1;</script></head><body>{body}</body></html>".encode()


class FakeEmbedder(Embedder):
    """Deterministic vectors without the network. Records every call; can fail on purpose."""

    def __init__(self, error: EmbeddingError | None = None) -> None:
        self.error = error
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        await asyncio.sleep(0)  # let other jobs run, like a real network call would
        if self.error is not None:
            raise self.error
        return [[byte / 255 + 0.01 for byte in hashlib.sha256(text.encode()).digest()[:DIM]] for text in texts]


def make_pipeline(
    storage: Storage,
    cpu_pool: CpuPool,
    embedder: Embedder,
    vector_store: QdrantStore,
    chunk_size: int = 300,
    batch_size: int = 4,
) -> IngestionPipeline:
    return IngestionPipeline(
        storage=storage,
        cpu_pool=cpu_pool,
        extractor=ChunkExtractor(TextChunker(chunk_size, overlap=50)),
        embedder=embedder,
        vector_store=vector_store,
        embedding_batch_size=batch_size,
        embedding_concurrency=2,
    )


def make_worker(
    repository: DocumentRepository,
    pipeline: IngestionPipeline,
    concurrency: int = 2,
    lease_seconds: int = 600,
    max_attempts: int = 3,
) -> IngestionWorker:
    return IngestionWorker(
        repository=repository,
        pipeline=pipeline,
        concurrency=concurrency,
        poll_seconds=0.1,
        lease_seconds=lease_seconds,
        max_attempts=max_attempts,
        retry_base_seconds=60,
    )


async def add_document(
    repository: DocumentRepository, storage: Storage, file_type: FileType, content: bytes, owner_id: int | None = None
) -> UUID:
    """What an upload does: save the file, then add a document with the file as version 1 (status queued).
    Returns the version's id. Shared (no owner) unless `owner_id` is given, so worker tests need no users;
    files of one owner must differ (duplicate rule)."""
    version_id = uuid4()
    key = f"uploads/{version_id.hex}.{file_type}"
    await storage.save(content, key)
    document = Document(id=uuid4(), owner_id=owner_id, created_by=owner_id, title=f"policy.{file_type}")
    version = DocumentVersion(
        id=version_id,
        document_id=document.id,
        owner_id=owner_id,
        version_number=1,
        sha256=hashlib.sha256(content).hexdigest(),
        effective_from=date(2026, 1, 1),
        storage_key=key,
        file_name=f"policy.{file_type}",
        file_type=file_type,
        size_bytes=len(content),
    )
    await repository.add(document, version)
    return version_id


async def add_next_version(
    repository: DocumentRepository, storage: Storage, version_id: UUID, content: bytes, effective_from: date
) -> UUID:
    """What POST /documents/{id}/versions does, for the document of `version_id` (an HTML file). Returns the new
    version's id. Skips the upload service's rules: tests choose the dates."""
    first = await repository.get(version_id)
    assert first is not None
    new_id = uuid4()
    key = f"uploads/{new_id.hex}.html"
    await storage.save(content, key)

    def build(document: Document, versions: list[DocumentVersion]) -> DocumentVersion:
        return DocumentVersion(
            id=new_id,
            document_id=document.id,
            owner_id=document.owner_id,
            version_number=len(versions) + 1,
            sha256=hashlib.sha256(content).hexdigest(),
            effective_from=effective_from,
            storage_key=key,
            file_name="policy.html",
            file_type="html",
            size_bytes=len(content),
        )

    await repository.add_version(first.document_id, 0, build)  # user 0: fine for shared documents (visible to all)
    return new_id


async def run_until_done(
    workers: list[IngestionWorker], repository: DocumentRepository, ids: list[UUID], timeout: float = 60
) -> list[DocumentVersion]:
    """Runs the workers until every document is ready or failed, then stops them."""
    tasks = [asyncio.create_task(worker.run()) for worker in workers]
    deadline = time.monotonic() + timeout
    try:
        while True:
            documents = [await repository.get(document_id) for document_id in ids]
            finished = [d for d in documents if d is not None and d.status in (DocumentStatus.READY, DocumentStatus.FAILED)]
            if len(finished) == len(ids):
                return finished
            if time.monotonic() > deadline:
                raise TimeoutError(f"not finished: {[(d.id, d.status) for d in documents if d is not None]}")
            await asyncio.sleep(0.1)
    finally:
        for worker in workers:
            worker.stop()
        await asyncio.gather(*tasks)
