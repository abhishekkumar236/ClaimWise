"""Reciprocal rank fusion (RRF, D35): merges ranked lists into one by rank, never by raw score, because a cosine
similarity (0-1) and a BM25 score (0-20+) can't be compared."""

from collections.abc import Sequence
from dataclasses import dataclass

from claimwise.embeddings.qdrant_store import FoundChunk

RRF_K = 60  # the usual value: it keeps one list's top rank from outweighing being found by several lists


@dataclass(frozen=True)
class RankedList:
    chunks: list[FoundChunk]  # best first
    weight: float = 1.0  # 2 for keyword lists when the question has an exact reference (D33)


@dataclass(frozen=True)
class FusedChunk:
    chunk: FoundChunk
    score: float
    found_by: tuple[int, ...]  # positions of the lists that contain the chunk, e.g. (0, 3)


def fuse_ranks(lists: Sequence[RankedList], k: int = RRF_K) -> list[FusedChunk]:
    """Each list gives a chunk weight / (k + rank) points, rank counted from 1; a chunk's points are added up over the
    lists it is in. Best first; equal scores keep the order in which the chunks were first seen.

    dense [A, B], keyword [B]  ->  B: 1/62 + 1/61 = 0.0325, A: 1/61 = 0.0164  ->  [B, A]
    """
    scores: dict[str, float] = {}
    found_by: dict[str, list[int]] = {}
    chunks: dict[str, FoundChunk] = {}  # the first copy seen; copies differ only in score
    for position, ranked in enumerate(lists):
        for rank, chunk in enumerate(ranked.chunks, start=1):
            scores[chunk.id] = scores.get(chunk.id, 0.0) + ranked.weight / (k + rank)
            found_by.setdefault(chunk.id, []).append(position)
            chunks.setdefault(chunk.id, chunk)
    # Dicts keep insertion order, and sorted() is stable (also with reverse=True), so ties stay in first-seen order.
    best_first = sorted(chunks, key=lambda chunk_id: scores[chunk_id], reverse=True)
    return [FusedChunk(chunks[chunk_id], scores[chunk_id], tuple(found_by[chunk_id])) for chunk_id in best_first]
