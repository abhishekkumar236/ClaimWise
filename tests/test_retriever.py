"""Running a plan (design 9.4, 10; D33, D35) against a real Qdrant test collection. Vectors are hand-made: each topic
word has its own axis, so "close in meaning" is exact."""

from datetime import date

import pytest
from helpers import DIM, axis, put

from claimwise.core.config import get_settings
from claimwise.embeddings.embedder import Embedder, EmbeddingError
from claimwise.embeddings.qdrant_store import QdrantStore, SearchMode
from claimwise.modules.retrieval.query_planner import (
    Intent,
    Period,
    PlanGroup,
    QueryPlan,
    Scope,
)
from claimwise.modules.retrieval.reference_patterns import ReferencePatterns
from claimwise.modules.retrieval.retriever import (
    GroupResult,
    Retriever,
    SearchGroup,
    SearchOptions,
    SearchUnavailableError,
)

ASHA, RAVI = 1, 2
TODAY = date(2026, 12, 16)
TOPICS = {"cataract": 1, "grievance": 2, "premium": 3, "portability": 4}


class TopicEmbedder(Embedder):
    """A text points along the axis of the first topic word in it; a text with none points along axis 0."""

    def __init__(self, error: EmbeddingError | None = None) -> None:
        self.error = error
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        if self.error is not None:
            raise self.error
        return [axis(next((n for word, n in TOPICS.items() if word in text.lower()), 0)) for text in texts]


def make_retriever(
    store: QdrantStore,
    embedder: Embedder | None = None,
    min_dense_score: float = 0.5,
    max_chunks_per_document: int = 3,
    howto_neighbours: int = 1,
) -> Retriever:
    return Retriever(
        embedder or TopicEmbedder(),
        store,
        ReferencePatterns(),
        candidates=30,
        min_dense_score=min_dense_score,  # 0.5: only chunks on the question's own axis count as close in meaning
        max_chunks_per_document=max_chunks_per_document,
        rrf_k=60,
        keyword_weight_for_references=2.0,
        howto_neighbours=howto_neighbours,
    )


def options(
    mode: SearchMode = SearchMode.HYBRID,
    as_of: date = TODAY,
    variations: bool = True,
    subqueries: bool = True,
    step_back: bool = True,
    limit: int = 10,
) -> SearchOptions:
    return SearchOptions(mode, as_of, variations, subqueries, step_back, limit)


def plan(
    intent: Intent, groups: list[PlanGroup], variations: list[str] | None = None, step_back: str | None = None
) -> QueryPlan:
    return QueryPlan(intent, groups, variations or [], step_back, standalone_question="", fallback=False)


def one(name: str, query: str, scope: Scope = Scope.ALL, period: Period | None = None) -> PlanGroup:
    return PlanGroup(name, query, scope, period)


def texts(result: GroupResult) -> list[str]:
    return [item.chunk.text for item in result.chunks]


@pytest.fixture
def offline() -> QdrantStore:
    """For the parts that never search: no collection is made. (The real address: the client checks the server's
    version in the background when it is created.)"""
    return QdrantStore(get_settings().qdrant_url, "never_searched", DIM)


# --- Which texts each group searches (design 9.4) ---


def test_a_single_group_searches_its_query_the_question_and_the_variations_without_repeats(offline: QdrantStore) -> None:
    question = "free look period?"
    the_plan = plan(Intent.LOOKUP, [one("Free-look", "free-look period")], ["cancellation window", "free look period?"])

    groups = make_retriever(offline).search_groups(the_plan, question, options())

    assert groups == [SearchGroup("Free-look", ["free-look period", question, "cancellation window"], Scope.ALL, None)]


def test_with_several_groups_each_searches_its_query_and_the_question_but_no_variations(offline: QdrantStore) -> None:
    period = Period(date(2022, 1, 1), date(2022, 12, 31))
    the_plan = plan(Intent.COMPARISON, [one("2022", "cataract", period=period), one("Mine", "cataract", Scope.MINE)],
                    ["ignored"])

    groups = make_retriever(offline).search_groups(the_plan, "Q", options())

    assert groups == [SearchGroup("2022", ["cataract", "Q"], Scope.ALL, period),
                      SearchGroup("Mine", ["cataract", "Q"], Scope.MINE, None)]


def test_the_step_back_question_is_searched_by_every_group_unless_switched_off(offline: QdrantStore) -> None:
    the_plan = plan(Intent.ELIGIBILITY, [one("Age", "top-up age limit"), one("PED", "pre-existing disease")],
                    step_back="top-up eligibility rules")
    retriever = make_retriever(offline)

    on = retriever.search_groups(the_plan, "Q", options())
    off = retriever.search_groups(the_plan, "Q", options(step_back=False))

    assert [group.texts for group in on] == [["top-up age limit", "Q", "top-up eligibility rules"],
                                             ["pre-existing disease", "Q", "top-up eligibility rules"]]
    assert [group.texts for group in off] == [["top-up age limit", "Q"], ["pre-existing disease", "Q"]]


def test_variations_switched_off_are_not_searched(offline: QdrantStore) -> None:
    the_plan = plan(Intent.LOOKUP, [one("Grace", "grace period")], ["renewal grace days"])

    groups = make_retriever(offline).search_groups(the_plan, "Q", options(variations=False))

    assert groups[0].texts == ["grace period", "Q"]


@pytest.mark.parametrize(("intent", "collapsed"), [(Intent.LOOKUP, True), (Intent.ELIGIBILITY, True),
                                                   (Intent.COMPARISON, False)])
def test_subqueries_off_turns_sub_questions_into_the_question_alone_but_keeps_comparison_sides(
    offline: QdrantStore, intent: Intent, collapsed: bool
) -> None:
    the_plan = plan(intent, [one("Covered?", "cataract coverage"), one("Waiting", "cataract waiting period")])

    groups = make_retriever(offline).search_groups(the_plan, "Is cataract covered, and the wait?", options(subqueries=False))

    if collapsed:
        assert groups == [SearchGroup("Your question", ["Is cataract covered, and the wait?"], Scope.ALL, None)]
    else:
        assert [group.name for group in groups] == ["Covered?", "Waiting"]


# --- Searching (design 10) ---


async def test_every_distinct_text_is_embedded_in_one_request(vector_store: QdrantStore) -> None:
    embedder = TopicEmbedder()
    retriever = make_retriever(vector_store, embedder)
    groups = [SearchGroup("A", ["cataract", "Q"], Scope.ALL, None), SearchGroup("B", ["premium", "Q"], Scope.ALL, None)]

    await retriever.retrieve(groups, Intent.COMPARISON, "Q", RAVI, options())

    assert embedder.calls == [["cataract", "Q", "premium"]]


async def test_keyword_mode_embeds_nothing_and_finds_by_words_only(vector_store: QdrantStore) -> None:
    await put(vector_store, "Cataract surgery waits two years.", axis(1), "a")
    await put(vector_store, "A clouded lens is treated after 24 months.", axis(1), "b")  # same meaning, other words
    embedder = TopicEmbedder()
    group = SearchGroup("Cataract", ["cataract surgery"], Scope.ALL, None)

    keyword = await make_retriever(vector_store, embedder).retrieve([group], Intent.LOOKUP, "Q", RAVI,
                                                                    options(mode=SearchMode.KEYWORD))
    dense = await make_retriever(vector_store, embedder).retrieve([group], Intent.LOOKUP, "Q", RAVI,
                                                                  options(mode=SearchMode.DENSE))

    assert texts(keyword[0]) == ["Cataract surgery waits two years."]
    assert embedder.calls == [["cataract surgery"]]  # only the dense run embedded
    assert sorted(texts(dense[0])) == ["A clouded lens is treated after 24 months.", "Cataract surgery waits two years."]


async def test_a_chunk_found_by_meaning_and_by_keywords_ranks_first_and_shows_which_texts_found_it(
    vector_store: QdrantStore,
) -> None:
    await put(vector_store, "Notes on the grievance desk.", axis(2), "meaning-only")  # no shared words
    await put(vector_store, "File a grievance with the insurer first.", axis(2), "both")
    await put(vector_store, "Insurer contact list.", axis(0), "words-only")
    group = SearchGroup("Grievance", ["grievance", "complain to the insurer"], Scope.ALL, None)

    [result] = await make_retriever(vector_store).retrieve([group], Intent.LOOKUP, "Q", RAVI, options())

    assert texts(result)[0] == "File a grievance with the insurer first."
    assert result.chunks[0].matched_texts == [0, 1]  # "grievance" (meaning + words) and "... insurer" (words)
    assert {item.chunk.text: item.matched_texts for item in result.chunks}["Insurer contact list."] == [1]


async def test_an_exact_reference_makes_keyword_lists_count_twice(vector_store: QdrantStore) -> None:
    # The search text points along the premium axis. The meaning list finds only the first chunk (same axis, no shared
    # words); the keyword list finds only the second (shares "Section 64VB", on another axis).
    await put(vector_store, "Rules on collection by agents.", axis(3), "meaning")
    await put(vector_store, "Section 64VB applies to every policy.", axis(0), "words")
    group = SearchGroup("64VB", ["premium Section 64VB"], Scope.ALL, None)
    retriever = make_retriever(vector_store)

    plain = await retriever.retrieve([group], Intent.LOOKUP, "premium rules", RAVI, options())
    with_reference = await retriever.retrieve([group], Intent.LOOKUP, "Is Section 64VB about premium?", RAVI, options())

    # Equal points (1/61 each): first seen wins, and the meaning list comes first. Weight 2: 2/61 beats 1/61.
    assert texts(plain[0]) == ["Rules on collection by agents.", "Section 64VB applies to every policy."]
    assert texts(with_reference[0]) == ["Section 64VB applies to every policy.", "Rules on collection by agents."]


async def test_at_most_max_chunks_per_document_then_the_next_documents(vector_store: QdrantStore) -> None:
    for index in range(4):
        await put(vector_store, f"Cataract rule part {index}.", axis(1), "big-v1", document="big", chunk_index=index)
    await put(vector_store, "Cataract note.", axis(1), "small-v1", document="small")
    group = SearchGroup("Cataract", ["cataract"], Scope.ALL, None)

    [result] = await make_retriever(vector_store, max_chunks_per_document=2).retrieve(
        [group], Intent.LOOKUP, "Q", RAVI, options())

    documents = [item.chunk.document_id for item in result.chunks]
    assert documents.count("big") == 2 and documents.count("small") == 1


@pytest.mark.parametrize(("groups", "limit", "expected"), [(3, 10, [4, 3, 3]), (5, 10, [3, 3, 3, 3, 3]),
                                                           (2, 10, [5, 5]), (1, 2, [2])])
async def test_the_limit_is_shared_between_groups_with_at_least_3_each(
    vector_store: QdrantStore, groups: int, limit: int, expected: list[int]
) -> None:
    for index in range(8):  # 8 documents, so the per-document cap never decides
        await put(vector_store, f"Cataract clause {index}.", axis(1), f"v{index}")
    search_groups = [SearchGroup(f"G{n}", ["cataract", f"cataract {n}"], Scope.ALL, None) for n in range(groups)]

    results = await make_retriever(vector_store).retrieve(search_groups, Intent.COMPARISON, "Q", RAVI,
                                                          options(limit=limit))

    assert [len(result.chunks) for result in results] == expected


async def test_how_to_hits_bring_their_neighbours_from_the_same_version_in_reading_order(
    vector_store: QdrantStore,
) -> None:
    steps = ["Step one: call the TPA.", "Step two: fill the portability form.", "Step three: submit documents.",
             "Step four: wait for approval."]
    for index, text in enumerate(steps):
        await put(vector_store, text, axis(0), "guide-v2", document="guide", chunk_index=index)
    await put(vector_store, "Old guide: step three was by post.", axis(0), "guide-v1", document="guide", chunk_index=2,
              end=date(2025, 1, 1))  # not in effect any more
    group = SearchGroup("Porting", ["portability form"], Scope.ALL, None)

    [result] = await make_retriever(vector_store).retrieve([group], Intent.HOWTO, "Q", RAVI, options())

    assert texts(result) == steps[0:3]  # the hit (step two) with one neighbour on each side, in order
    neighbours = [item for item in result.chunks if item.chunk.chunk_index != 1]
    assert all(item.score == 0 and item.matched_texts == [] for item in neighbours)


async def test_a_how_to_hit_on_the_first_chunk_has_only_a_next_neighbour(vector_store: QdrantStore) -> None:
    for index, text in enumerate(["Portability starts with a form.", "Then send it 45 days before renewal."]):
        await put(vector_store, text, axis(0), "guide", chunk_index=index)
    group = SearchGroup("Porting", ["portability form"], Scope.ALL, None)

    [result] = await make_retriever(vector_store).retrieve([group], Intent.HOWTO, "Q", RAVI, options())

    assert [item.chunk.chunk_index for item in result.chunks] == [0, 1]


async def test_a_trend_lists_the_versions_in_effect_during_the_period_oldest_first(vector_store: QdrantStore) -> None:
    # The newest version is the best match in both lists (on the search's own axis; "free-look" twice), so without
    # sorting it would come first.
    weaker = [0.6 if i == 0 else 0.8 if i == 5 else 0.0 for i in range(DIM)]  # cosine 0.6 with the search
    await put(vector_store, "2024: free-look 30 days; the free-look period starts on receipt.", axis(0), "v3",
              document="rule", version_number=3, start=date(2024, 6, 1))
    await put(vector_store, "2020: free-look 15 days.", weaker, "v1", document="rule", version_number=1,
              start=date(2020, 1, 1), end=date(2022, 3, 1))
    await put(vector_store, "2022: free-look 15 days, 30 online.", weaker, "v2", document="rule", version_number=2,
              start=date(2022, 3, 1), end=date(2024, 6, 1))
    period = Period(date(2021, 12, 16), TODAY)  # "over the past five years": v1 is still in effect at the start
    group = SearchGroup("Free-look", ["free-look"], Scope.ALL, period)
    retriever = make_retriever(vector_store)

    [as_found] = await retriever.retrieve([group], Intent.LOOKUP, "Q", RAVI, options())
    [trend] = await retriever.retrieve([group], Intent.TREND, "Q", RAVI, options())

    assert as_found.chunks[0].chunk.version_number == 3  # the data really is out of date order
    assert [item.chunk.version_number for item in trend.chunks] == [1, 2, 3]


async def test_another_users_private_chunk_is_never_found_and_scope_mine_finds_only_mine(
    vector_store: QdrantStore,
) -> None:
    await put(vector_store, "Cataract: shared circular.", axis(1), "shared")
    await put(vector_store, "Cataract: Asha's own policy.", axis(1), "asha", owner_id=ASHA)
    await put(vector_store, "Cataract: Ravi's own policy.", axis(1), "ravi", owner_id=RAVI)
    retriever = make_retriever(vector_store)

    [everything] = await retriever.retrieve([SearchGroup("All", ["cataract"], Scope.ALL, None)], Intent.LOOKUP, "Q",
                                            ASHA, options())
    [mine] = await retriever.retrieve([SearchGroup("Mine", ["cataract"], Scope.MINE, None)], Intent.LOOKUP, "Q",
                                      ASHA, options())

    assert sorted(texts(everything)) == ["Cataract: Asha's own policy.", "Cataract: shared circular."]
    assert texts(mine) == ["Cataract: Asha's own policy."]


async def test_a_failed_embedding_or_qdrant_call_is_search_unavailable(vector_store: QdrantStore) -> None:
    group = SearchGroup("G", ["cataract"], Scope.ALL, None)
    broken_embedder = make_retriever(vector_store, TopicEmbedder(EmbeddingError("model answered HTTP 503", True)))
    missing_collection = make_retriever(QdrantStore(get_settings().qdrant_url, "no_such_collection", DIM))

    with pytest.raises(SearchUnavailableError, match="embedding failed: model answered HTTP 503"):
        await broken_embedder.retrieve([group], Intent.LOOKUP, "Q", RAVI, options())
    with pytest.raises(SearchUnavailableError, match="qdrant failed: UnexpectedResponse"):
        await missing_collection.retrieve([group], Intent.LOOKUP, "Q", RAVI, options())
