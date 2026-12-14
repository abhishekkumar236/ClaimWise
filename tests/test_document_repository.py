import asyncio
from datetime import UTC, datetime

from helpers import add_document, build_html

from claimwise.modules.documents.models import DocumentStatus
from claimwise.modules.documents.repository import DocumentRepository
from claimwise.storage.local_storage import LocalStorage


async def test_nothing_to_claim(repository: DocumentRepository) -> None:
    assert await repository.claim_next(lease_seconds=600, max_attempts=3) is None


async def test_claims_the_oldest_and_marks_it_processing(repository: DocumentRepository, storage: LocalStorage) -> None:
    first = await add_document(repository, storage, "html", build_html(["one"]))
    await asyncio.sleep(0.01)
    await add_document(repository, storage, "html", build_html(["two"]))

    job = await repository.claim_next(lease_seconds=600, max_attempts=3)

    assert job is not None and job.document_id == first and job.attempts == 1
    document = await repository.get(first)
    assert document is not None
    assert document.status == DocumentStatus.PROCESSING
    assert document.claim_token == job.claim_token
    assert document.run_after > datetime.now(UTC)  # the lease


async def test_concurrent_claims_never_return_the_same_job(repository: DocumentRepository, storage: LocalStorage) -> None:
    for round_number in range(5):  # a race shows up only sometimes: repeat it
        ids = {await add_document(repository, storage, "html", build_html([f"r{round_number} d{n}"])) for n in range(20)}

        jobs = await asyncio.gather(*(repository.claim_next(600, 3) for _ in range(40)))

        claimed = [job.document_id for job in jobs if job is not None]
        assert len(claimed) == len(set(claimed)) == 20, f"round {round_number}"
        assert set(claimed) == ids


async def test_a_job_whose_lease_ended_is_claimed_again(repository: DocumentRepository, storage: LocalStorage) -> None:
    document_id = await add_document(repository, storage, "html", build_html(["crash"]))
    crashed = await repository.claim_next(lease_seconds=1, max_attempts=3)
    assert crashed is not None
    assert await repository.claim_next(1, 3) is None  # still leased

    await asyncio.sleep(1.2)
    retaken = await repository.claim_next(600, 3)

    assert retaken is not None and retaken.document_id == document_id
    assert retaken.attempts == 2 and retaken.claim_token != crashed.claim_token
    assert await repository.mark_ready(crashed, 5) is False  # the old worker no longer owns it
    assert await repository.mark_ready(retaken, 5) is True


async def test_last_attempt_that_never_finished_is_marked_failed(
    repository: DocumentRepository, storage: LocalStorage
) -> None:
    document_id = await add_document(repository, storage, "html", build_html(["hang"]))
    assert await repository.claim_next(lease_seconds=1, max_attempts=1) is not None
    await asyncio.sleep(1.2)

    assert await repository.fail_expired(max_attempts=1) == 1
    document = await repository.get(document_id)
    assert document is not None
    assert (document.status, document.error_code) == (DocumentStatus.FAILED, "timed_out")
    assert await repository.claim_next(600, 1) is None


async def test_a_job_waiting_to_retry_is_not_claimed_early(repository: DocumentRepository, storage: LocalStorage) -> None:
    document_id = await add_document(repository, storage, "html", build_html(["retry"]))
    job = await repository.claim_next(600, 3)
    assert job is not None

    assert await repository.schedule_retry(job, 60, "embedding_failed", "Creating embeddings failed")

    document = await repository.get(document_id)
    assert document is not None
    assert (document.status, document.error_code) == (DocumentStatus.QUEUED, "embedding_failed")
    assert await repository.claim_next(600, 3) is None
