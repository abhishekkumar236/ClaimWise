"""The clauses the answer model reads (R2 design 4): numbered 1..N in the order the screen shows them, and trimmed to
a size budget before the results event, so the model reads exactly what the user sees."""

from dataclasses import dataclass

from claimwise.embeddings.qdrant_store import FoundChunk
from claimwise.modules.retrieval.retriever import GroupResult, ResultChunk

_CHARACTERS_PER_TOKEN = 4  # a rough estimate; good enough for a budget about 3x what today's defaults use


@dataclass(frozen=True)
class Source:
    number: int  # 1..N
    chunk: FoundChunk
    group: str  # the name of the first group it appeared in


@dataclass(frozen=True)
class NumberedResults:
    groups: list[GroupResult]  # what the results event shows
    sources: list[Source]  # what the model reads, in number order
    numbers: dict[str, int]  # chunk id -> number, for the results event


def estimated_tokens(groups: list[list[ResultChunk]]) -> int:
    """The clauses' text, each distinct clause counted once."""
    texts = {item.chunk.id: item.chunk.text for chunks in groups for item in chunks}
    return sum(len(text) for text in texts.values()) // _CHARACTERS_PER_TOKEN


def trim_to_budget(results: list[GroupResult], budget_tokens: int) -> list[GroupResult]:
    """While over budget: take the group with the most clauses (the first one on a tie) and remove its weakest clause
    (lowest score; the later one on a tie, so a how-to neighbour, score 0, goes before a hit). A group never loses its
    last clause, so every side of a comparison keeps some evidence; when every group is down to one, stop."""
    groups = [list(result.chunks) for result in results]
    while estimated_tokens(groups) > budget_tokens:
        largest = max(range(len(groups)), key=lambda position: len(groups[position]))
        chunks = groups[largest]
        if len(chunks) <= 1:
            break
        weakest = min(range(len(chunks)), key=lambda position: (chunks[position].score, -position))
        del chunks[weakest]
    return [GroupResult(result.group, chunks) for result, chunks in zip(results, groups, strict=True)]


def number_sources(results: list[GroupResult]) -> NumberedResults:
    """Group by group, in the order the retriever gives (best first; how-to in reading order; trend oldest first).
    A clause already numbered in an earlier group keeps its number."""
    numbers: dict[str, int] = {}
    sources: list[Source] = []
    for result in results:
        for item in result.chunks:
            if item.chunk.id in numbers:
                continue
            numbers[item.chunk.id] = len(numbers) + 1
            sources.append(Source(numbers[item.chunk.id], item.chunk, result.group.name))
    return NumberedResults(results, sources, numbers)
