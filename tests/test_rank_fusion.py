"""Merging ranked lists with RRF in our code (D35): exact points, weights, ties."""

from datetime import date

import pytest

from claimwise.embeddings.qdrant_store import FoundChunk
from claimwise.modules.retrieval.rank_fusion import FusedChunk, RankedList, fuse_ranks


def chunk(name: str) -> FoundChunk:
    return FoundChunk(
        id=name,
        score=0.0,
        document_id="document",
        version_id="version",
        version_number=1,
        title="Master circular",
        chunk_index=0,
        text=name,
        effective_from=date(2026, 1, 1),
        effective_to=None,
        shared=True,
    )


A, B, C = chunk("A"), chunk("B"), chunk("C")


def ids(fused: list[FusedChunk]) -> list[str]:
    return [item.chunk.id for item in fused]


def test_ranks_count_from_one_with_k_60() -> None:
    [only] = fuse_ranks([RankedList([A])])
    assert only.score == pytest.approx(1 / 61)


def test_a_chunk_found_by_two_lists_beats_one_found_by_one() -> None:
    fused = fuse_ranks([RankedList([A, B]), RankedList([B])])

    assert ids(fused) == ["B", "A"]
    assert [item.score for item in fused] == [pytest.approx(1 / 62 + 1 / 61), pytest.approx(1 / 61)]
    assert [item.found_by for item in fused] == [(0, 1), (0,)]


def test_a_keyword_weight_of_two_doubles_that_lists_points_and_can_change_the_order() -> None:
    dense, keyword = [A, C], [C, B]

    plain = fuse_ranks([RankedList(dense), RankedList(keyword)])
    weighted = fuse_ranks([RankedList(dense), RankedList(keyword, weight=2)])

    assert ids(plain) == ["C", "A", "B"]  # A, 1st by meaning (1/61), beats B, 2nd by keywords (1/62)
    assert ids(weighted) == ["C", "B", "A"]  # now B gets 2/62 = 0.0323, more than A's 1/61 = 0.0164
    assert weighted[1].score == pytest.approx(2 / 62)


def test_equal_scores_keep_the_order_first_seen() -> None:
    assert ids(fuse_ranks([RankedList([A]), RankedList([B])])) == ["A", "B"]
    assert ids(fuse_ranks([RankedList([B]), RankedList([A])])) == ["B", "A"]


def test_no_lists_or_empty_lists_give_nothing() -> None:
    assert fuse_ranks([]) == []
    assert fuse_ranks([RankedList([]), RankedList([])]) == []
