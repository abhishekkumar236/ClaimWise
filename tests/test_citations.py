"""The [n] markers of a written answer (R2 design 7)."""

import pytest

from claimwise.modules.retrieval.citations import CitationCheck, check_citations


@pytest.mark.parametrize(
    ("text", "sources", "cited", "unknown"),
    [
        ("A [1]. B [2].", 2, [1, 2], []),
        ("A [2][1]. B [2].", 2, [2, 1], []),
        ("A [1, 3].", 3, [1, 3], []),
        ("A [1,3].", 3, [1, 3], []),
        ("A [7].", 3, [], [7]),
        ("A [0].", 3, [], [0]),
        ("No citation.", 3, [], []),
        ("In [2024] the rule changed [1].", 3, [1], []),
        ("Half written [1", 3, [], []),
        ("A [1]. B [9]. C [9].", 3, [1], [9]),
    ],
    ids=["two", "adjacent", "comma", "comma no space", "made up", "zero", "none", "year", "cut off", "mixed"],
)
def test_markers_are_found_and_sorted_into_cited_and_unknown(
    text: str, sources: int, cited: list[int], unknown: list[int]
) -> None:
    check = check_citations(text, sources, cut_short=False)

    assert check == CitationCheck(cited, unknown, uncited=not cited, cut_short=False)


def test_cut_short_is_passed_on() -> None:
    assert check_citations("A [1].", 1, cut_short=True).cut_short is True


def test_the_event_data_has_the_four_fields() -> None:
    assert check_citations("A [1]. B [4].", 2, cut_short=False).data() == {
        "cited": [1],
        "unknown": [4],
        "uncited": False,
        "cut_short": False,
    }
