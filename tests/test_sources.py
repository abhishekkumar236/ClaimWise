"""Numbering the clauses and trimming them to the size budget (R2 design 4)."""

from datetime import date

from claimwise.embeddings.qdrant_store import FoundChunk
from claimwise.modules.retrieval.query_planner import Scope
from claimwise.modules.retrieval.retriever import GroupResult, ResultChunk, SearchGroup
from claimwise.modules.retrieval.sources import (
    estimated_tokens,
    number_sources,
    trim_to_budget,
)


def clause(name: str, score: float = 0.5, characters: int = 400) -> ResultChunk:
    """A clause whose text is `characters` long: 400 characters = 100 estimated tokens."""
    chunk = FoundChunk(
        id=name,
        score=score,
        document_id="document",
        version_id="version",
        version_number=1,
        title="Master circular",
        chunk_index=0,
        text=name[0] * characters,
        effective_from=date(2024, 1, 1),
        effective_to=None,
        shared=True,
    )
    return ResultChunk(chunk, score, [0])


def group(name: str, *clauses: ResultChunk) -> GroupResult:
    return GroupResult(SearchGroup(name, ["query"], Scope.ALL, None), list(clauses))


def ids(results: list[GroupResult]) -> list[list[str]]:
    return [[item.chunk.id for item in result.chunks] for result in results]


def test_clauses_are_numbered_group_by_group_in_the_order_given() -> None:
    numbered = number_sources([group("2018", clause("a"), clause("b")), group("2025", clause("c"))])

    assert [(source.number, source.chunk.id, source.group) for source in numbered.sources] == [
        (1, "a", "2018"),
        (2, "b", "2018"),
        (3, "c", "2025"),
    ]
    assert numbered.numbers == {"a": 1, "b": 2, "c": 3}


def test_a_clause_in_two_groups_keeps_one_number() -> None:
    shared = clause("s")
    numbered = number_sources([group("Mine", shared, clause("m")), group("Standard", clause("x"), shared)])

    assert numbered.numbers == {"s": 1, "m": 2, "x": 3}
    assert [source.chunk.id for source in numbered.sources] == ["s", "m", "x"]
    assert ids(numbered.groups) == [["s", "m"], ["x", "s"]]  # the screen still shows it in both groups


def test_a_clause_in_two_groups_is_counted_once_in_the_estimate() -> None:
    shared = clause("s")
    assert estimated_tokens([[shared], [shared]]) == 100


def test_under_budget_nothing_is_removed() -> None:
    results = [group("one", clause("a"), clause("b"))]
    assert ids(trim_to_budget(results, budget_tokens=200)) == [["a", "b"]]


def test_over_budget_the_weakest_clause_of_the_largest_group_goes_first() -> None:
    results = [
        group("small", clause("a", 0.9)),
        group("large", clause("b", 0.8), clause("c", 0.2), clause("d", 0.5)),
    ]

    assert ids(trim_to_budget(results, budget_tokens=300)) == [["a"], ["b", "d"]]
    assert ids(trim_to_budget(results, budget_tokens=200)) == [["a"], ["b"]]


def test_on_a_tie_in_size_the_first_group_loses_a_clause() -> None:
    results = [group("one", clause("a", 0.9), clause("b", 0.1)), group("two", clause("c", 0.9), clause("d", 0.1))]
    assert ids(trim_to_budget(results, budget_tokens=300)) == [["a"], ["c", "d"]]


def test_every_group_keeps_one_clause_even_over_budget() -> None:
    results = [group("one", clause("a"), clause("b")), group("two", clause("c"))]
    assert ids(trim_to_budget(results, budget_tokens=10)) == [["a"], ["c"]]


def test_an_empty_group_stays_empty_and_trimming_ends() -> None:
    results = [group("one", clause("a", characters=4000)), group("two")]
    assert ids(trim_to_budget(results, budget_tokens=10)) == [["a"], []]


def test_a_howto_neighbour_goes_before_a_hit_of_the_same_group() -> None:
    neighbour = clause("n", score=0.0)
    results = [group("steps", clause("h", 0.03), neighbour, clause("k", 0.02))]
    assert ids(trim_to_budget(results, budget_tokens=200)) == [["h", "k"]]


def test_among_equal_scores_the_later_clause_goes_first() -> None:
    results = [group("steps", clause("a", 0.0), clause("b", 0.0), clause("c", 0.0))]
    assert ids(trim_to_budget(results, budget_tokens=200)) == [["a", "b"]]
