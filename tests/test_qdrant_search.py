"""Searching the store (M3 step 4): who may see what, which versions are in effect, meaning vs keyword lists, and
fetching chunks by number. Vectors are hand-made so "close in meaning" is exact: one axis per topic."""

from datetime import date

import pytest
from helpers import axis, put

from claimwise.embeddings.qdrant_store import (
    ChunkFilter,
    DenseSearch,
    KeywordSearch,
    QdrantStore,
)

ASHA, RAVI = 1, 2
TODAY = date(2026, 12, 16)


def on(day: date, user: int = RAVI, mine_only: bool = False) -> ChunkFilter:
    return ChunkFilter(user_id=user, start=day, end=day, mine_only=mine_only)


@pytest.fixture
async def library(vector_store: QdrantStore) -> dict[str, str]:
    """A shared circular in two versions (v1 until 2026-04-01, then v2), a draft not activated yet, Asha's private
    policy and an unrelated shared chunk about cataract."""
    store = vector_store
    return {
        "v1": await put(store, "Section 64VB: no risk is assumed before the premium is received.", axis(0),
                        "circular-v1", document="circular", end=date(2026, 4, 1)),
        "v2": await put(store, "Section 64VB: cover starts only once the premium is received in advance.", axis(0),
                        "circular-v2", document="circular", start=date(2026, 4, 1)),
        "draft": await put(store, "Draft: Section 64VB premium rules.", axis(0), "draft-v1", live=False),
        "asha": await put(store, "Asha's policy: Section 64VB premium paid on 5 January.", axis(0), "asha-v1",
                          owner_id=ASHA),
        "cataract": await put(store, "The waiting period for cataract surgery is two years.", axis(1), "cataract-v1"),
    }


async def found(store: QdrantStore, search: DenseSearch | KeywordSearch) -> list[str]:
    [chunks] = await store.search([search])
    return [chunk.id for chunk in chunks]


async def test_a_version_not_yet_activated_is_never_found(vector_store: QdrantStore, library: dict[str, str]) -> None:
    for user in (ASHA, RAVI):
        by_words = await found(vector_store, KeywordSearch("Section 64VB premium", on(TODAY, user), limit=10))
        by_meaning = await found(vector_store, DenseSearch(axis(0), on(TODAY, user), limit=10))

        assert library["v2"] in by_words and library["v2"] in by_meaning  # the search itself works
        assert library["draft"] not in by_words + by_meaning


async def test_a_private_chunk_reaches_only_its_owner(vector_store: QdrantStore, library: dict[str, str]) -> None:
    words = "Section 64VB premium"

    ravi = await found(vector_store, KeywordSearch(words, on(TODAY, RAVI), limit=10))
    ravi_by_meaning = await found(vector_store, DenseSearch(axis(0), on(TODAY, RAVI), limit=10))
    asha = await found(vector_store, KeywordSearch(words, on(TODAY, ASHA), limit=10))
    asha_mine = await found(vector_store, KeywordSearch(words, on(TODAY, ASHA, mine_only=True), limit=10))
    ravi_mine = await found(vector_store, KeywordSearch(words, on(TODAY, RAVI, mine_only=True), limit=10))

    assert library["asha"] not in ravi + ravi_by_meaning
    assert library["asha"] in asha and library["v2"] in asha  # her own + shared
    assert asha_mine == [library["asha"]]  # scope `mine`: no shared chunks
    assert ravi_mine == []


async def test_keyword_search_finds_an_exact_code_that_meaning_search_misses(
    vector_store: QdrantStore, library: dict[str, str]
) -> None:
    # "What does Section 64VB say?" embedded close to the cataract chunk: meaning search has no idea what 64VB is.
    question_vector = [a + b for a, b in zip(axis(1, 0.9), axis(0, 0.1), strict=True)]

    by_meaning, by_words = await vector_store.search(  # both lists in one request, answered in order
        [
            DenseSearch(question_vector, on(TODAY), limit=10, min_score=0.5),
            KeywordSearch("What does Section 64VB say?", on(TODAY), limit=10),
        ]
    )

    assert [chunk.id for chunk in by_meaning] == [library["cataract"]]  # wrong topic; the 64VB chunks score ~0.11
    assert [chunk.id for chunk in by_words] == [library["v2"]]  # the one in effect today, visible to Ravi


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2023, 12, 31), date(2023, 12, 31), set()),  # the day before v1 starts
        (date(2024, 1, 1), date(2024, 1, 1), {"v1"}),  # v1's first day
        (date(2026, 3, 31), date(2026, 3, 31), {"v1"}),  # v1's last day
        (date(2026, 4, 1), date(2026, 4, 1), {"v2"}),  # v2's first day: v1 has ended
        (date(9999, 12, 30), date(9999, 12, 30), {"v2"}),  # v2 has no end
        (date(2026, 3, 1), date(2026, 4, 30), {"v1", "v2"}),  # a period across the change
        (date(2026, 4, 1), date(2026, 12, 31), {"v2"}),  # a period starting on the change day
        (date(2020, 1, 1), date(2024, 1, 1), {"v1"}),  # a period ending on v1's first day
        (date(2020, 1, 1), date(2023, 12, 31), set()),  # a period before both
    ],
)
async def test_only_versions_in_effect_on_the_date_or_during_the_period_are_found(
    vector_store: QdrantStore, library: dict[str, str], start: date, end: date, expected: set[str]
) -> None:
    where = ChunkFilter(user_id=RAVI, start=start, end=end)
    ids = await found(vector_store, KeywordSearch("Section 64VB", where, limit=10))

    assert {name for name in ("v1", "v2") if library[name] in ids} == expected


async def test_a_found_chunk_carries_its_version_and_real_dates(
    vector_store: QdrantStore, library: dict[str, str]
) -> None:
    [[chunk]] = await vector_store.search([KeywordSearch("Section 64VB", on(date(2025, 6, 1)), limit=10)])

    assert (chunk.id, chunk.version_id, chunk.document_id, chunk.title) == (
        library["v1"], "circular-v1", "circular", "Master circular"
    )
    assert (chunk.effective_from, chunk.effective_to) == (date(2024, 1, 1), date(2026, 4, 1))
    assert chunk.score > 0


async def test_chunks_fetched_by_number_stay_in_their_version_and_obey_the_filter(vector_store: QdrantStore) -> None:
    for number in range(5):
        await put(vector_store, f"Claim step {number}.", axis(2), "claims-v1", chunk_index=number)
    await put(vector_store, "Claim step 2, new wording.", axis(2), "claims-v2", chunk_index=2)
    await put(vector_store, "Asha's note 2.", axis(2), "asha-notes", chunk_index=2, owner_id=ASHA)

    chunks = await vector_store.fetch_chunks({"claims-v1": {3, 1, 2}, "asha-notes": {2}}, on(TODAY, RAVI))

    assert [(chunk.version_id, chunk.chunk_index) for chunk in chunks] == [
        ("claims-v1", 1), ("claims-v1", 2), ("claims-v1", 3)  # not claims-v2's chunk 2; not Asha's private note
    ]
    assert all(chunk.score == 0.0 and chunk.effective_to is None for chunk in chunks)


async def test_nothing_asked_means_no_request(vector_store: QdrantStore) -> None:
    assert await vector_store.search([]) == []
    assert await vector_store.fetch_chunks({}, on(TODAY)) == []


def test_a_period_that_ends_before_it_starts_is_refused() -> None:
    with pytest.raises(ValueError, match="starts after it ends"):
        ChunkFilter(user_id=RAVI, start=date(2026, 2, 1), end=date(2026, 1, 1))
