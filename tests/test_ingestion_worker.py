from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from helpers import (
    FakeEmbedder,
    add_document,
    add_next_version,
    build_docx,
    build_html,
    build_pdf,
    make_pipeline,
    make_worker,
    policy_lines,
    run_until_done,
)
from qdrant_client import models
from sqlalchemy import update

from claimwise.embeddings.embedder import EmbeddingError
from claimwise.embeddings.qdrant_store import (
    ChunkFilter,
    KeywordSearch,
    QdrantStore,
    day_number,
)
from claimwise.modules.documents.models import DocumentStatus, DocumentVersion
from claimwise.modules.documents.repository import Activation, DocumentRepository
from claimwise.modules.users.models import User
from claimwise.storage.local_storage import LocalStorage
from claimwise.workers.cpu_pool import CpuPool
from claimwise.workers.ingestion_worker import IngestionWorker


async def points_of(store: QdrantStore, version_id: UUID) -> list[models.Record]:
    """All chunks of one version."""
    records, _ = await store.client.scroll(
        store.collection,
        scroll_filter=models.Filter(
            must=[models.FieldCondition(key="version_id", match=models.MatchValue(value=str(version_id)))]
        ),
        limit=1000,
        with_payload=True,
    )
    return records


async def make_claimable_now(repository: DocumentRepository, document_id: UUID) -> None:
    """Skip a retry wait or a lease, as if the time had passed."""
    async with repository._sessions.begin() as session:
        await session.execute(update(DocumentVersion).where(DocumentVersion.id == document_id).values(run_after=datetime.now(UTC)))


async def hold_back(repository: DocumentRepository, version_id: UUID) -> None:
    """Not claimable for an hour, so other versions are processed first."""
    async with repository._sessions.begin() as session:
        await session.execute(
            update(DocumentVersion)
            .where(DocumentVersion.id == version_id)
            .values(run_after=datetime.now(UTC) + timedelta(hours=1))
        )


async def state_of(
    repository: DocumentRepository, store: QdrantStore, version_id: UUID
) -> tuple[date | None, set[tuple[bool, int]]]:
    """The version's end date in Postgres, and every different (live, effective_to) its chunks have in Qdrant.
    A consistent version has exactly one pair: (None, {(True, 99991231)}) for a live open one."""
    version = await repository.get(version_id)
    assert version is not None
    pairs = {((p.payload or {})["live"], (p.payload or {})["effective_to"]) for p in await points_of(store, version_id)}
    return version.effective_to, pairs


async def add_three_versions(repository: DocumentRepository, storage: LocalStorage, tag: str = "") -> list[UUID]:
    """One shared document whose versions start 2026-01-01, 2026-04-01 and 2027-01-01."""
    v1 = await add_document(repository, storage, "html", build_html(policy_lines(3, tag=f"{tag}v1-")))
    return [
        v1,
        await add_next_version(repository, storage, v1, build_html(policy_lines(3, tag=f"{tag}v2-")), date(2026, 4, 1)),
        await add_next_version(repository, storage, v1, build_html(policy_lines(3, tag=f"{tag}v3-")), date(2027, 1, 1)),
    ]


async def test_pdf_docx_and_html_end_up_in_qdrant(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    embedder = FakeEmbedder()
    worker = make_worker(repository, make_pipeline(storage, cpu_pool, embedder, vector_store))
    ids = [
        await add_document(repository, storage, "pdf", build_pdf(policy_lines(60))),
        await add_document(repository, storage, "docx", build_docx(policy_lines(12))),
        await add_document(repository, storage, "html", build_html(policy_lines(12))),
    ]

    documents = await run_until_done([worker], repository, ids)

    for document in documents:
        assert document.status == DocumentStatus.READY, document.error_code
        assert document.attempts == 1 and document.error_code is None and document.claim_token is None
        assert document.chunk_count is not None and document.chunk_count > 1
        points = await points_of(vector_store, document.id)
        assert len(points) == document.chunk_count
        payloads = sorted((p.payload or {} for p in points), key=lambda payload: int(payload["chunk_index"]))
        assert [p["chunk_index"] for p in payloads] == list(range(document.chunk_count))
        assert all(p["file_type"] == document.file_type and p["text"] for p in payloads)
    assert "hidden" not in str([call for call in embedder.calls])  # HTML script text is not embedded
    assert all(len(call) <= 4 for call in embedder.calls)  # embedding_batch_size


async def test_unreadable_files_fail_without_retrying(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    worker = make_worker(repository, make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store))
    scanned = await add_document(repository, storage, "pdf", build_pdf([]))
    broken = await add_document(repository, storage, "pdf", b"%PDF-1.4 this is not really a pdf")
    missing = await add_document(repository, storage, "html", build_html(["gone"]))
    document = await repository.get(missing)
    assert document is not None
    await storage.delete(document.storage_key)

    documents = {d.id: d for d in await run_until_done([worker], repository, [scanned, broken, missing])}

    assert (documents[scanned].status, documents[scanned].error_code) == (DocumentStatus.FAILED, "no_text")
    assert (documents[broken].status, documents[broken].error_code) == (DocumentStatus.FAILED, "parse_failed")
    assert (documents[missing].status, documents[missing].error_code) == (DocumentStatus.FAILED, "file_missing")
    assert all(d.attempts == 1 for d in documents.values())


async def test_rate_limited_embedding_is_retried_later_then_fails(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    embedder = FakeEmbedder(error=EmbeddingError("HTTP 429", retryable=True))
    worker = make_worker(repository, make_pipeline(storage, cpu_pool, embedder, vector_store), max_attempts=2)
    document_id = await add_document(repository, storage, "html", build_html(policy_lines(3)))

    job = await repository.claim_next(600, 2)
    assert job is not None
    await worker.process(job)

    waiting = await repository.get(document_id)
    assert waiting is not None
    assert (waiting.status, waiting.error_code, waiting.attempts) == (DocumentStatus.QUEUED, "embedding_failed", 1)
    assert waiting.run_after > datetime.now(UTC)  # waits before the next try

    await make_claimable_now(repository, document_id)
    job = await repository.claim_next(600, 2)
    assert job is not None
    await worker.process(job)

    failed = await repository.get(document_id)
    assert failed is not None
    assert (failed.status, failed.error_code, failed.attempts) == (DocumentStatus.FAILED, "embedding_failed", 2)


async def test_retry_succeeds_when_the_embedding_api_recovers(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    embedder = FakeEmbedder(error=EmbeddingError("HTTP 503", retryable=True))
    worker = make_worker(repository, make_pipeline(storage, cpu_pool, embedder, vector_store))
    document_id = await add_document(repository, storage, "html", build_html(policy_lines(3)))
    job = await repository.claim_next(600, 3)
    assert job is not None
    await worker.process(job)

    embedder.error = None  # the outage is over
    await make_claimable_now(repository, document_id)
    [document] = await run_until_done([worker], repository, [document_id])

    assert (document.status, document.attempts, document.error_code) == (DocumentStatus.READY, 2, None)


async def test_a_bad_request_to_the_embedding_api_is_not_retried(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    embedder = FakeEmbedder(error=EmbeddingError("HTTP 401", retryable=False))
    worker = make_worker(repository, make_pipeline(storage, cpu_pool, embedder, vector_store))
    document_id = await add_document(repository, storage, "html", build_html(policy_lines(3)))

    [document] = await run_until_done([worker], repository, [document_id])

    assert (document.status, document.error_code, document.attempts) == (DocumentStatus.FAILED, "embedding_failed", 1)


async def test_running_a_version_again_leaves_no_duplicates_or_leftovers_and_spares_other_versions(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    document_id = await add_document(repository, storage, "pdf", build_pdf(policy_lines(40)))
    version_2 = await add_next_version(repository, storage, document_id, build_html(policy_lines(8)), date(2027, 1, 1))

    async def run_again(chunk_size: int) -> int:
        """A new worker each time: a stopped worker does not start again."""
        worker = make_worker(repository, make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store, chunk_size))
        async with repository._sessions.begin() as session:
            await session.execute(
                update(DocumentVersion)
                .where(DocumentVersion.id == document_id)
                .values(status=DocumentStatus.QUEUED, attempts=0, run_after=datetime.now(UTC))
            )
        [document] = await run_until_done([worker], repository, [document_id])
        assert document.chunk_count is not None
        return document.chunk_count

    first = await run_again(chunk_size=300)
    [processed_2] = await run_until_done(
        [make_worker(repository, make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store))], repository, [version_2]
    )
    assert len(await points_of(vector_store, document_id)) == first
    assert await run_again(chunk_size=300) == first
    assert len(await points_of(vector_store, document_id)) == first  # same ids: overwritten, not added

    fewer = await run_again(chunk_size=900)
    assert fewer < first
    assert len(await points_of(vector_store, document_id)) == fewer  # the extra old chunks were deleted
    assert len(await points_of(vector_store, version_2)) == processed_2.chunk_count  # same document, other version


async def test_each_chunk_carries_its_version_document_owner_and_dates_and_starts_hidden(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    async with repository._sessions.begin() as session:
        asha = User(username="asha", email="asha@example.com", password_hash="not-used")
        session.add(asha)
    shared_v1 = await add_document(repository, storage, "html", build_html(["Master circular, 2024."]))
    shared_v2 = await add_next_version(repository, storage, shared_v1, build_html(["Master circular, 2026."]), date(2026, 4, 1))
    private = await add_document(repository, storage, "html", build_html(["Asha's policy."]), owner_id=asha.id)

    pipeline = make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store)
    for _ in range(3):  # the pipeline alone: chunks saved, no activation yet
        job = await repository.claim_next(600, 3)
        assert job is not None
        await pipeline.run(job)

    first = await repository.get(shared_v1)
    assert first is not None
    [one_v1], [one_v2], [mine] = [await points_of(vector_store, v) for v in (shared_v1, shared_v2, private)]
    assert one_v1.payload == {
        "document_id": str(first.document_id),
        "version_id": str(shared_v1),
        "version_number": 1,
        "title": "policy.html",
        "file_type": "html",
        "shared": True,  # and no owner_id key at all
        "live": False,  # hidden until activation
        "effective_from": 20260101,
        "effective_to": 99991231,  # no end yet (D29)
        "chunk_index": 0,
        "text": "Master circular, 2024.",
    }
    assert (one_v2.payload or {})["version_number"] == 2 and (one_v2.payload or {})["effective_from"] == 20260401
    assert one_v1.id != one_v2.id  # chunk 0 of each version: different points
    assert ((mine.payload or {})["owner_id"], (mine.payload or {})["shared"]) == (asha.id, False)


async def test_a_version_is_found_by_search_only_once_it_is_activated(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    version_id = await add_document(repository, storage, "html", build_html(["The free-look period is 30 days."]))
    pipeline = make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store)
    job = await repository.claim_next(600, 3)
    assert job is not None
    chunk_count = await pipeline.run(job)  # saved, hidden
    today = date(2026, 12, 16)
    search = KeywordSearch("free-look period", ChunkFilter(user_id=1, start=today, end=today), limit=10)

    assert await vector_store.search([search]) == [[]]

    assert await repository.activate(job, chunk_count, pipeline.publish)
    [[chunk]] = await vector_store.search([search])
    assert chunk.version_id == str(version_id)


async def test_versions_finishing_out_of_order_still_get_the_right_dates(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    v1, v2, v3 = await add_three_versions(repository, storage)
    await hold_back(repository, v2)

    def new_worker() -> IngestionWorker:
        return make_worker(repository, make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store))

    await run_until_done([new_worker()], repository, [v1, v3])  # v2 still waiting
    assert await state_of(repository, vector_store, v1) == (date(2027, 1, 1), {(True, 20270101)})  # v3 ends it
    assert await state_of(repository, vector_store, v3) == (None, {(True, 99991231)})

    await make_claimable_now(repository, v2)
    await run_until_done([new_worker()], repository, [v2])  # v2 slots in between
    assert await state_of(repository, vector_store, v1) == (date(2026, 4, 1), {(True, 20260401)})
    assert await state_of(repository, vector_store, v2) == (date(2027, 1, 1), {(True, 20270101)})
    assert await state_of(repository, vector_store, v3) == (None, {(True, 99991231)})


async def test_a_qdrant_failure_while_activating_changes_nothing_and_is_retried(
    repository: DocumentRepository,
    storage: LocalStorage,
    cpu_pool: CpuPool,
    vector_store: QdrantStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    v1, v2, v3 = await add_three_versions(repository, storage)
    await hold_back(repository, v2)
    await hold_back(repository, v3)  # never processed here
    worker = make_worker(repository, make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store))
    await run_until_done([worker], repository, [v1])

    async def qdrant_down(*args: object, **kwargs: object) -> None:
        raise ConnectionError("Qdrant unreachable")

    monkeypatch.setattr(vector_store.client, "set_payload", qdrant_down)  # saving works, activating fails
    worker = make_worker(repository, make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store))
    await make_claimable_now(repository, v2)
    job = await repository.claim_next(600, 3)
    assert job is not None and job.version_id == v2
    await worker.process(job)

    waiting = await repository.get(v2)
    assert waiting is not None
    assert (waiting.status, waiting.error_code) == (DocumentStatus.QUEUED, "vector_store_failed")
    assert await state_of(repository, vector_store, v1) == (None, {(True, 99991231)})  # untouched in both
    assert await state_of(repository, vector_store, v2) == (None, {(False, 99991231)})  # saved, still hidden

    monkeypatch.undo()  # Qdrant is back
    await make_claimable_now(repository, v2)
    job = await repository.claim_next(600, 3)
    assert job is not None and job.version_id == v2
    await worker.process(job)

    assert await state_of(repository, vector_store, v1) == (date(2026, 4, 1), {(True, 20260401)})
    assert await state_of(repository, vector_store, v2) == (None, {(True, 99991231)})


async def test_a_crash_between_qdrant_and_postgres_heals_when_the_job_runs_again(
    repository: DocumentRepository,
    storage: LocalStorage,
    cpu_pool: CpuPool,
    vector_store: QdrantStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    v1, v2, v3 = await add_three_versions(repository, storage)
    await hold_back(repository, v2)
    await hold_back(repository, v3)  # never processed here
    pipeline = make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store)
    await run_until_done([make_worker(repository, pipeline)], repository, [v1])
    publish = pipeline.publish

    async def publish_then_crash(activation: Activation) -> None:
        await publish(activation)  # Qdrant shows the new state ...
        raise ConnectionError("database connection lost")  # ... and Postgres never records it

    monkeypatch.setattr(pipeline, "publish", publish_then_crash)
    worker = make_worker(repository, pipeline)
    await make_claimable_now(repository, v2)
    job = await repository.claim_next(600, 3)
    assert job is not None and job.version_id == v2
    await worker.process(job)

    assert await state_of(repository, vector_store, v1) == (None, {(True, 20260401)})  # Qdrant ahead of Postgres
    after_crash = await repository.get(v2)
    assert after_crash is not None and after_crash.status == DocumentStatus.QUEUED  # will run again

    monkeypatch.undo()
    await make_claimable_now(repository, v2)
    job = await repository.claim_next(600, 3)
    assert job is not None and job.version_id == v2
    await worker.process(job)

    healed = await repository.get(v2)
    assert healed is not None and (healed.status, healed.attempts) == (DocumentStatus.READY, 2)
    assert await state_of(repository, vector_store, v1) == (date(2026, 4, 1), {(True, 20260401)})
    assert await state_of(repository, vector_store, v2) == (None, {(True, 99991231)})


async def test_versions_of_one_document_activating_at_the_same_time_take_turns(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    # Many versions of few documents, all queued at once: activations of one document overlap in time.
    chains = [await add_three_versions(repository, storage, tag=f"d{n}") for n in range(5)]
    workers = [
        make_worker(repository, make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store), concurrency=4)
        for _ in range(2)
    ]

    await run_until_done(workers, repository, [version for chain in chains for version in chain])

    ends = [date(2026, 4, 1), date(2027, 1, 1), None]
    for chain in chains:
        for version_id, end in zip(chain, ends, strict=True):
            assert await state_of(repository, vector_store, version_id) == (end, {(True, day_number(end))})


async def test_job_of_a_crashed_worker_is_finished_by_another(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    document_id = await add_document(repository, storage, "html", build_html(policy_lines(5)))
    assert await repository.claim_next(lease_seconds=1, max_attempts=3) is not None  # then the worker "dies"

    worker = make_worker(repository, make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store))
    [document] = await run_until_done([worker], repository, [document_id])

    assert (document.status, document.attempts) == (DocumentStatus.READY, 2)


async def test_two_workers_process_each_document_exactly_once(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    embedder = FakeEmbedder()
    workers = [
        make_worker(repository, make_pipeline(storage, cpu_pool, embedder, vector_store), concurrency=3) for _ in range(2)
    ]
    ids = [await add_document(repository, storage, "html", build_html(policy_lines(6, tag=f"doc{n}-"))) for n in range(12)]

    documents = await run_until_done(workers, repository, ids)

    assert all(d.status == DocumentStatus.READY and d.attempts == 1 for d in documents)
    embedded = [text for call in embedder.calls for text in call]
    assert len(embedded) == sum(d.chunk_count or 0 for d in documents)  # no chunk embedded twice


async def test_stop_finishes_running_jobs_and_takes_no_new_ones(
    repository: DocumentRepository, storage: LocalStorage, cpu_pool: CpuPool, vector_store: QdrantStore
) -> None:
    worker = make_worker(repository, make_pipeline(storage, cpu_pool, FakeEmbedder(), vector_store), concurrency=1)
    worker.stop()
    document_id = await add_document(repository, storage, "html", build_html(["after stop"]))

    await worker.run()  # returns at once

    document = await repository.get(document_id)
    assert document is not None and document.status == DocumentStatus.QUEUED
