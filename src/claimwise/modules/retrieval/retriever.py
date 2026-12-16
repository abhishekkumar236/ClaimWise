"""Retrieval (design 10; D33, D35): turns a checked plan into searches, runs them all in one Qdrant request and merges
each group's lists by rank."""

from collections import Counter
from dataclasses import dataclass
from datetime import date

from qdrant_client.http.exceptions import ApiException

from claimwise.embeddings.embedder import Embedder, EmbeddingError
from claimwise.embeddings.qdrant_store import (
    ChunkFilter,
    DenseSearch,
    FoundChunk,
    KeywordSearch,
    QdrantStore,
    SearchMode,
)
from claimwise.modules.retrieval.query_planner import (
    Intent,
    Period,
    PlanGroup,
    QueryPlan,
    Scope,
)
from claimwise.modules.retrieval.rank_fusion import RankedList, fuse_ranks
from claimwise.modules.retrieval.reference_patterns import ReferencePatterns

_MIN_PER_GROUP = 3  # every side of a comparison and every sub-question gets some evidence (design 10, step 5)


class SearchUnavailableError(Exception):
    """The embedding API or Qdrant failed. The message names the part that failed, never the question."""


@dataclass(frozen=True)
class SearchOptions:
    """The request's switches (design 12), each already combined with the server's own (config)."""

    mode: SearchMode
    as_of: date  # groups without a period: in effect on this day
    variations: bool
    subqueries: bool
    step_back: bool
    limit: int  # chunks in all, shared between the groups


@dataclass(frozen=True)
class SearchGroup:
    """A plan group with every text it searches (design 9.4)."""

    name: str
    texts: list[str]  # the group's query, the question, then variations and the step-back question; no repeats
    scope: Scope
    period: Period | None  # None: in effect on as_of


@dataclass(frozen=True)
class ResultChunk:
    chunk: FoundChunk
    score: float  # RRF points; 0 for a how-to neighbour
    matched_texts: list[int]  # positions in the group's texts whose lists found it; [] for a how-to neighbour


@dataclass(frozen=True)
class GroupResult:
    group: SearchGroup
    chunks: list[ResultChunk]  # empty: nothing found for this group


@dataclass(frozen=True)
class _ListOwner:
    """Where one ranked list of the batch belongs."""

    group: int  # position in the groups
    text: int  # position in that group's texts
    keyword: bool  # bm25 list (True) or meaning list (False)


class Retriever:
    def __init__(
        self,
        embedder: Embedder,
        store: QdrantStore,
        references: ReferencePatterns,
        candidates: int,
        min_dense_score: float,
        max_chunks_per_document: int,
        rrf_k: int,
        keyword_weight_for_references: float,
        howto_neighbours: int,
    ) -> None:
        self._embedder = embedder
        self._store = store
        self._references = references
        self._candidates = candidates
        self._min_dense_score = min_dense_score
        self._max_chunks_per_document = max_chunks_per_document
        self._rrf_k = rrf_k
        self._keyword_weight_for_references = keyword_weight_for_references
        self._howto_neighbours = howto_neighbours

    def search_groups(self, plan: QueryPlan, question: str, options: SearchOptions) -> list[SearchGroup]:
        """The plan's groups with the texts each one searches (design 9.4). With subqueries off, a lookup or
        eligibility plan split into sub-questions becomes one group that searches the question alone."""
        groups = plan.groups
        if not options.subqueries and len(groups) > 1 and plan.intent in (Intent.LOOKUP, Intent.ELIGIBILITY):
            groups = [PlanGroup("Your question", question, groups[0].scope, groups[0].period)]
        variations = plan.variations if options.variations and len(groups) == 1 else []
        step_back = [plan.step_back] if options.step_back and plan.step_back else []
        return [
            SearchGroup(group.name, _unique([group.query, question, *variations, *step_back]), group.scope, group.period)
            for group in groups
        ]

    async def retrieve(
        self, groups: list[SearchGroup], intent: Intent, question: str, user_id: int, options: SearchOptions
    ) -> list[GroupResult]:
        """One embedding request, one Qdrant batch (+ one fetch for how-to neighbours). Raises SearchUnavailableError."""
        filters = [self._where(group, user_id, options.as_of) for group in groups]
        try:
            vectors = await self._embed(groups, options.mode)
            owners, searches = self._searches(groups, filters, vectors, options.mode)
            lists = await self._store.search(searches)
            # Meaning search is weak at codes like "Section 64VB": then keyword lists count more (D33).
            keyword_weight = self._keyword_weight_for_references if self._references.find(question) else 1.0
            quotas = self._quotas(len(groups), options.limit)
            results = [
                self._merge(position, group, owners, lists, keyword_weight, quotas[position])
                for position, group in enumerate(groups)
            ]
            if intent == Intent.HOWTO:
                results = [await self._with_neighbours(result, where) for result, where in zip(results, filters, strict=True)]
        except EmbeddingError as error:
            raise SearchUnavailableError(f"embedding failed: {error}") from error
        except ApiException as error:
            raise SearchUnavailableError(f"qdrant failed: {type(error).__name__}") from error
        if intent == Intent.TREND:
            # Oldest version first, so the change over time reads in order.
            results = [
                GroupResult(r.group, sorted(r.chunks, key=lambda c: (c.chunk.effective_from, c.chunk.chunk_index)))
                for r in results
            ]
        return results

    def _where(self, group: SearchGroup, user_id: int, as_of: date) -> ChunkFilter:
        start, end = (group.period.start, group.period.end) if group.period else (as_of, as_of)
        return ChunkFilter(user_id, start, end, mine_only=group.scope == Scope.MINE)

    async def _embed(self, groups: list[SearchGroup], mode: SearchMode) -> dict[str, list[float]]:
        """Every distinct text in ONE request; none in keyword mode."""
        if mode == SearchMode.KEYWORD:
            return {}
        texts = _unique([text for group in groups for text in group.texts])
        return dict(zip(texts, await self._embedder.embed(texts), strict=True))

    def _searches(
        self,
        groups: list[SearchGroup],
        filters: list[ChunkFilter],
        vectors: dict[str, list[float]],
        mode: SearchMode,
    ) -> tuple[list[_ListOwner], list[DenseSearch | KeywordSearch]]:
        """Two searches per (group, text): meaning and keywords (one of them in dense or keyword mode)."""
        owners: list[_ListOwner] = []
        searches: list[DenseSearch | KeywordSearch] = []
        for group_position, (group, where) in enumerate(zip(groups, filters, strict=True)):
            for text_position, text in enumerate(group.texts):
                if mode != SearchMode.KEYWORD:
                    owners.append(_ListOwner(group_position, text_position, keyword=False))
                    searches.append(DenseSearch(vectors[text], where, self._candidates, self._min_dense_score))
                if mode != SearchMode.DENSE:
                    owners.append(_ListOwner(group_position, text_position, keyword=True))
                    searches.append(KeywordSearch(text, where, self._candidates))
        return owners, searches

    def _quotas(self, groups: int, limit: int) -> list[int]:
        """The limit split evenly, at least 3 per group even past the limit: 10 for 3 groups -> [4, 3, 3];
        10 for 5 groups -> [3, 3, 3, 3, 3]."""
        share, left_over = divmod(limit, groups)
        least = min(_MIN_PER_GROUP, limit)
        return [max(least, share + (1 if position < left_over else 0)) for position in range(groups)]

    def _merge(
        self,
        position: int,
        group: SearchGroup,
        owners: list[_ListOwner],
        lists: list[list[FoundChunk]],
        keyword_weight: float,
        quota: int,
    ) -> GroupResult:
        """One RRF over the group's lists, then at most max_chunks_per_document per document, then the quota."""
        own = [(owner, found) for owner, found in zip(owners, lists, strict=True) if owner.group == position]
        fused = fuse_ranks(
            [RankedList(found, keyword_weight if owner.keyword else 1.0) for owner, found in own], self._rrf_k
        )
        per_document: Counter[str] = Counter()
        chunks: list[ResultChunk] = []
        for item in fused:
            if len(chunks) == quota:
                break
            if per_document[item.chunk.document_id] == self._max_chunks_per_document:
                continue
            per_document[item.chunk.document_id] += 1
            texts = sorted({own[list_position][0].text for list_position in item.found_by})
            chunks.append(ResultChunk(item.chunk, item.score, texts))
        return GroupResult(group, chunks)

    async def _with_neighbours(self, result: GroupResult, where: ChunkFilter) -> GroupResult:
        """How-to steps continue in the next chunk: adds chunk_index ± howto_neighbours of the same version, then
        orders by document (best hit first) and chunk number, so the steps read in order."""
        if self._howto_neighbours == 0 or not result.chunks:
            return result
        have = {(item.chunk.version_id, item.chunk.chunk_index) for item in result.chunks}
        wanted: dict[str, set[int]] = {}
        for item in result.chunks:
            index, reach = item.chunk.chunk_index, self._howto_neighbours
            for number in range(max(index - reach, 0), index + reach + 1):
                if (item.chunk.version_id, number) not in have:
                    wanted.setdefault(item.chunk.version_id, set()).add(number)
        neighbours = await self._store.fetch_chunks(wanted, where)
        document_rank: dict[str, int] = {}
        for rank, item in enumerate(result.chunks):
            document_rank.setdefault(item.chunk.document_id, rank)
        chunks = result.chunks + [ResultChunk(chunk, 0.0, []) for chunk in neighbours]
        chunks.sort(key=lambda c: (document_rank[c.chunk.document_id], c.chunk.version_number, c.chunk.chunk_index))
        return GroupResult(result.group, chunks)


def _unique(texts: list[str]) -> list[str]:
    """Exact repeats dropped, order kept: ["a", "b", "a"] -> ["a", "b"]."""
    return list(dict.fromkeys(texts))
