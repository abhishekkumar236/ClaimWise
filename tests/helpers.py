"""Shared test helpers: sample files, a fake embedder, and builders for the pipeline and worker."""

import asyncio
import hashlib
import json
import time
from collections.abc import AsyncGenerator
from datetime import date
from io import BytesIO
from uuid import UUID, uuid4

from docx import Document as DocxDocument

from claimwise.embeddings.embedder import Embedder, EmbeddingError
from claimwise.embeddings.qdrant_store import QdrantStore, VectorData, day_number
from claimwise.ingestion.chunk_extractor import ChunkExtractor
from claimwise.ingestion.parser import FileType
from claimwise.ingestion.text_chunker import TextChunker
from claimwise.modules.documents.models import Document, DocumentStatus, DocumentVersion
from claimwise.modules.documents.repository import DocumentRepository
from claimwise.modules.retrieval.chat_model import (
    ChatModel,
    ChatModelError,
    ChatReply,
    StreamEnd,
    StreamItem,
    TextPiece,
    TextStreamModel,
)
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


class FakeChatModel(ChatModel):
    """Answers with a fixed reply (a dict is sent as JSON) or raises a fixed error. Records every call."""

    def __init__(self, reply: dict[str, object] | str | ChatModelError) -> None:
        self.reply = reply
        self.calls: list[tuple[str, str]] = []  # (system, user)

    async def json_reply(self, system: str, user: str, schema_name: str, schema: dict[str, object]) -> ChatReply:
        self.calls.append((system, user))
        if isinstance(self.reply, ChatModelError):
            raise self.reply
        text = self.reply if isinstance(self.reply, str) else json.dumps(self.reply)
        return ChatReply(text=text, input_tokens=600, output_tokens=150)


class FakeAnswerModel(TextStreamModel):
    """Streams fixed pieces, or fails. Counts the pieces it was asked for and whether it was closed, to prove the writer
    stops the model when the browser leaves (R2 design 6.4)."""

    def __init__(
        self,
        pieces: list[str] | ChatModelError,
        fail_after: int | None = None,  # raise ChatModelError instead of piece number fail_after (0-based)
        cut_short: bool = False,
        delay_seconds: float = 0,
    ) -> None:
        self.pieces = pieces
        self.fail_after = fail_after
        self.cut_short = cut_short
        self.delay_seconds = delay_seconds
        self.calls: list[tuple[str, str]] = []  # (system, user)
        self.requested = 0
        self.closed = False

    async def stream_text(self, system: str, user: str, max_tokens: int) -> AsyncGenerator[StreamItem]:
        self.calls.append((system, user))
        try:
            if isinstance(self.pieces, ChatModelError):
                raise self.pieces
            for position, piece in enumerate(self.pieces):
                if position == self.fail_after:
                    raise ChatModelError("model failed half-way")
                await asyncio.sleep(self.delay_seconds)
                self.requested += 1
                yield TextPiece(piece)
            yield StreamEnd(self.cut_short, input_tokens=4500, output_tokens=200)
        finally:
            self.closed = True


def plan_reply(
    intent: str = "lookup",
    groups: list[dict[str, str]] | None = None,
    variations: list[str] | None = None,
    step_back: str = "",
    label: str = "in_scope",
    standalone_question: str = "",  # "": the typed question (the planner treats empty as unchanged)
) -> dict[str, object]:
    """A model answer in the planner's schema. Groups default to one search for "free-look period"."""
    if groups is None:
        groups = [group("Free-look period", "free-look period")]
    return {
        "label": label,
        "intent": intent,
        "groups": groups,
        "variations": variations or [],
        "step_back": step_back,
        "standalone_question": standalone_question,
    }


def group(name: str, query: str, scope: str = "all", start: str = "", end: str = "") -> dict[str, str]:
    return {"name": name, "query": query, "scope": scope, "period_from": start, "period_to": end}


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


# Chunks put straight into Qdrant (search tests: M3 store, M5 retriever and /ask).


def axis(n: int, length: float = 1.0) -> list[float]:
    """A vector along axis n. Two different axes are unrelated in meaning (cosine similarity 0)."""
    return [length if i == n else 0.0 for i in range(DIM)]


async def put(
    store: QdrantStore,
    text: str,
    vector: list[float],
    version: str,
    *,
    document: str = "",
    chunk_index: int = 0,
    owner_id: int | None = None,
    live: bool = True,
    start: date = date(2024, 1, 1),
    end: date | None = None,
    version_number: int = 1,
    title: str = "Master circular",
) -> str:
    """Saves one chunk with the payload the worker writes (design 11.2); returns its point id."""
    payload: dict[str, str | int | bool] = {
        "document_id": document or version,
        "version_id": version,
        "version_number": version_number,
        "title": title,
        "file_type": "pdf",
        "shared": owner_id is None,
        "live": live,
        "effective_from": day_number(start),
        "effective_to": day_number(end),
        "chunk_index": chunk_index,
    }
    if owner_id is not None:
        payload["owner_id"] = owner_id
    point_id = str(uuid4())
    await store.save_embeddings([VectorData(id=point_id, vector=vector, text=text, payload=payload)])
    return point_id
