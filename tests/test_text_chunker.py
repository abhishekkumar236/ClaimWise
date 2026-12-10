from itertools import pairwise

import pytest

from claimwise.ingestion.text_chunker import TextChunker

POLICY = "\n\n".join(
    " ".join(f"Clause {p}.{s}: the insurer pays hospital costs for item {s} after approval." for s in range(8))
    for p in range(12)
)


def spans(text: str, chunks: list[str]) -> list[tuple[int, int]]:
    """Where each chunk sits in the text; fails if a chunk is not a piece of the text, in order."""
    result, search_from = [], 0
    for chunk in chunks:
        start = text.find(chunk, search_from)
        assert start >= 0, f"chunk is not a contiguous piece of the text: {chunk[:40]!r}"
        result.append((start, start + len(chunk)))
        search_from = start + 1
    return result


def test_example_in_the_docstring() -> None:
    chunks = TextChunker(chunk_size=20, overlap=8).chunk("Policy covers surgery. Claims need bills.")
    assert chunks == ["Policy covers", "covers surgery.", "Claims need bills."]


def test_short_text_is_one_chunk() -> None:
    assert TextChunker(100, 10).chunk("  Knee surgery claim.  ") == ["Knee surgery claim."]


def test_empty_text_gives_no_chunks() -> None:
    assert TextChunker(100, 10).chunk("") == []
    assert TextChunker(100, 10).chunk(" \n\n \t ") == []


@pytest.mark.parametrize(("size", "overlap"), [(200, 0), (300, 50), (500, 120), (1500, 200)])
def test_chunks_fit_cover_everything_and_overlap(size: int, overlap: int) -> None:
    chunks = TextChunker(size, overlap).chunk(POLICY)

    assert all(len(chunk) <= size for chunk in chunks)
    found = spans(POLICY, chunks)
    # Nothing is lost: every non-space character is inside some chunk.
    covered = set().union(*(range(start, end) for start, end in found))
    assert all(i in covered for i, char in enumerate(POLICY) if not char.isspace())
    if overlap:
        overlapping = sum(1 for (_, end), (start, _) in pairwise(found) if start < end)
        assert overlapping >= len(chunks) // 2  # most neighbours share text (paragraph starts may not)
        # An overlap never starts in the middle of a word.
        assert all(start == 0 or POLICY[start - 1].isspace() for start, _ in found)


def test_cuts_at_sentence_ends_when_it_can() -> None:
    chunks = TextChunker(300, 0).chunk(POLICY)
    assert all(chunk.endswith(".") for chunk in chunks)


def test_a_word_longer_than_a_chunk_is_cut() -> None:
    chunks = TextChunker(200, 20).chunk("x" * 450)
    assert all(len(chunk) <= 200 for chunk in chunks)
    assert "".join(chunks).count("x") >= 450


@pytest.mark.parametrize(("size", "overlap"), [(100, 100), (100, 150), (100, -1)])
def test_rejects_bad_overlap(size: int, overlap: int) -> None:
    with pytest.raises(ValueError, match="overlap"):
        TextChunker(size, overlap)
