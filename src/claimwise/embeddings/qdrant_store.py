from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from itertools import batched
from typing import ClassVar

from pydantic import BaseModel, field_validator
from qdrant_client import AsyncQdrantClient, models

# The two vectors every chunk has (D9). Names, because a collection with more than one vector must name them.
DENSE = "dense"  # meaning: made by our embedding model
BM25 = "bm25"  # keywords: a sparse vector Qdrant computes itself from the text (no Python package needed)
BM25_MODEL = "Qdrant/bm25"

# effective_to of a version with no end yet (D29): later than any real date, so "in force on D" is just
# effective_from <= D < effective_to.
OPEN_END = 99991231


def day_number(day: date | None) -> int:
    """Dates in the payload are numbers, so date rules are plain number ranges: 2024-05-29 -> 20240529.
    None (no end date yet) -> OPEN_END."""
    return OPEN_END if day is None else day.year * 10000 + day.month * 100 + day.day


def date_of(day: int) -> date | None:
    """The reverse of day_number: 20240529 -> 2024-05-29; OPEN_END -> None."""
    return None if day == OPEN_END else date(day // 10000, day // 100 % 100, day % 100)


class SearchMode(StrEnum):
    """Which lists a question is searched with (the request's `mode`)."""

    HYBRID = "hybrid"  # meaning + keywords, merged (D35)
    DENSE = "dense"  # meaning only
    KEYWORD = "keyword"  # keywords only


@dataclass(frozen=True)
class ChunkFilter:
    """Which chunks a read may return. Every search and fetch takes one: there is no unfiltered read.
    The version must be in effect at some time from `start` to `end` (both included); start == end means "on that day"."""

    user_id: int
    start: date
    end: date
    mine_only: bool = False  # scope `mine`: the user's own documents only, no shared ones

    def __post_init__(self) -> None:
        if self.start > self.end:
            raise ValueError(f"the period starts after it ends: {self.start} > {self.end}")


@dataclass(frozen=True)
class DenseSearch:
    """Chunks nearest in meaning to `vector`, best first; none with a cosine similarity below `min_score`."""

    vector: list[float]
    where: ChunkFilter
    limit: int
    min_score: float | None = None


@dataclass(frozen=True)
class KeywordSearch:
    """Chunks sharing words with `text`, best BM25 score first. A chunk with none of the words never comes back."""

    text: str
    where: ChunkFilter
    limit: int


class FoundChunk(BaseModel):
    """A chunk read back from Qdrant. Built from the stored payload, so a malformed point fails here, loudly."""

    id: str
    score: float  # cosine similarity (dense), BM25 score (keyword), 0 when fetched by number
    document_id: str
    version_id: str
    version_number: int
    title: str
    chunk_index: int
    text: str
    effective_from: date
    effective_to: date | None  # None = open (no newer ready version)
    shared: bool  # True: the shared library; False: the user's own document (K17)

    @field_validator("effective_from", "effective_to", mode="before")
    @classmethod
    def _from_day_number(cls, value: object) -> object:
        return date_of(value) if isinstance(value, int) else value


class CollectionLayoutError(Exception):
    """The collection exists but in another layout. Qdrant can't change a collection's vectors in place (D28)."""


class VectorData(BaseModel):
    id: str  # a UUID; the same document + chunk number always gives the same id, so saving twice overwrites
    vector: list[float]  # the dense vector; its length must equal EMBEDDING_DIM
    text: str  # the chunk: stored in the payload, and Qdrant computes the bm25 vector from it
    payload: dict[str, str | int | bool]

    def to_point_struct(self) -> models.PointStruct:
        return models.PointStruct(
            id=self.id,
            vector={
                DENSE: self.vector,
                # Not a vector yet: Qdrant turns the text into word ids and counts when it saves the point.
                BM25: models.Document(text=self.text, model=BM25_MODEL),
            },
            payload={**self.payload, "text": self.text},
        )


class QdrantStore:
    _TIMEOUT_SECONDS = 30
    _UPSERT_BATCH = 64  # points per request; 64 x 2048 floats is about 1 MB of JSON
    # Every payload field a filter uses needs an index, or Qdrant reads every point to filter.
    _PAYLOAD_INDEXES: ClassVar[dict[str, models.PayloadSchemaType]] = {
        "document_id": models.PayloadSchemaType.KEYWORD,
        "version_id": models.PayloadSchemaType.KEYWORD,
        "owner_id": models.PayloadSchemaType.INTEGER,  # user ids are integers (M1)
        "shared": models.PayloadSchemaType.BOOL,
        "live": models.PayloadSchemaType.BOOL,
        "chunk_index": models.PayloadSchemaType.INTEGER,
        "effective_from": models.PayloadSchemaType.INTEGER,  # dates as YYYYMMDD numbers
        "effective_to": models.PayloadSchemaType.INTEGER,
    }

    def __init__(self, url: str, collection: str, dimension: int) -> None:
        self.client = AsyncQdrantClient(url=url, timeout=self._TIMEOUT_SECONDS)
        self.collection = collection
        self.dimension = dimension

    async def initialize(self) -> None:
        """Creates the collection, or checks that an existing one has our layout (CollectionLayoutError if not).
        Then makes sure every payload index exists: creating one that exists is accepted, so this is safe on every
        start."""
        if await self.client.collection_exists(collection_name=self.collection):
            await self._check_layout()
        else:
            await self.client.create_collection(
                collection_name=self.collection,
                vectors_config={DENSE: models.VectorParams(size=self.dimension, distance=models.Distance.COSINE)},
                # IDF: a word found in few chunks ("cataract") counts more than one found in most ("the").
                # Qdrant keeps those counts itself, per collection, as points are added and removed.
                sparse_vectors_config={BM25: models.SparseVectorParams(modifier=models.Modifier.IDF)},
            )
        for field, schema in self._PAYLOAD_INDEXES.items():
            await self.client.create_payload_index(self.collection, field, schema, wait=True)

    async def _check_layout(self) -> None:
        params = (await self.client.get_collection(self.collection)).config.params
        # Before M3 `vectors` was one unnamed VectorParams; now it is a dict of named ones.
        dense = params.vectors.get(DENSE) if isinstance(params.vectors, dict) else None
        bm25 = (params.sparse_vectors or {}).get(BM25)
        if (
            dense is None
            or dense.size != self.dimension
            or dense.distance != models.Distance.COSINE
            or bm25 is None
            or bm25.modifier != models.Modifier.IDF
        ):
            raise CollectionLayoutError(
                f"Qdrant collection '{self.collection}' has another layout than this code needs "
                f"('{DENSE}': {self.dimension} numbers, cosine; '{BM25}': sparse, IDF). Qdrant can't convert it: "
                "delete the collection, then process its documents again (D28)."
            )

    async def save_embeddings(self, data: list[VectorData]) -> None:
        for batch in batched(data, self._UPSERT_BATCH):
            points = [item.to_point_struct() for item in batch]
            await self.client.upsert(
                collection_name=self.collection, wait=True, points=points
            )

    async def delete_chunks_from(self, version_id: str, first_index: int) -> None:
        """Deletes the version's chunks numbered first_index and up (left over when a re-run made fewer).
        Per version, never per document: the document's other versions keep all their chunks."""
        await self.client.delete(
            collection_name=self.collection,
            points_selector=models.Filter(
                must=[
                    models.FieldCondition(key="version_id", match=models.MatchValue(value=version_id)),
                    models.FieldCondition(key="chunk_index", range=models.Range(gte=first_index)),
                ]
            ),
            wait=True,
        )

    async def search(self, searches: Sequence[DenseSearch | KeywordSearch]) -> list[list[FoundChunk]]:
        """Runs every search in ONE request to Qdrant. Returns one ranked list per search, in the same order."""
        if not searches:
            return []
        responses = await self.client.query_batch_points(
            collection_name=self.collection, requests=[self._request(search) for search in searches]
        )
        return [[self._found(point.id, point.score, point.payload) for point in response.points] for response in responses]

    async def fetch_chunks(self, wanted: dict[str, set[int]], where: ChunkFilter) -> list[FoundChunk]:
        """Chunks by number, {version_id: {chunk numbers}}, still only those `where` allows. Sorted by version, then
        number. For a how-to answer's neighbouring chunks (D33)."""
        count = sum(len(numbers) for numbers in wanted.values())
        if count == 0:
            return []
        by_number = models.Filter(
            should=[
                models.Filter(
                    must=[
                        models.FieldCondition(key="version_id", match=models.MatchValue(value=version_id)),
                        models.FieldCondition(key="chunk_index", match=models.MatchAny(any=sorted(numbers))),
                    ]
                )
                for version_id, numbers in wanted.items()
            ]
        )
        records, _ = await self.client.scroll(
            collection_name=self.collection,
            scroll_filter=models.Filter(must=[self._filter(where), by_number]),
            limit=count,
            with_payload=True,
        )
        chunks = [self._found(record.id, 0.0, record.payload) for record in records]
        return sorted(chunks, key=lambda chunk: (chunk.version_id, chunk.chunk_index))

    def _request(self, search: DenseSearch | KeywordSearch) -> models.QueryRequest:
        if isinstance(search, DenseSearch):
            return models.QueryRequest(
                query=search.vector,
                using=DENSE,
                filter=self._filter(search.where),
                score_threshold=search.min_score,
                limit=search.limit,
                with_payload=True,
            )
        return models.QueryRequest(
            query=models.Document(text=search.text, model=BM25_MODEL),  # Qdrant makes the bm25 vector, as when saving
            using=BM25,
            filter=self._filter(search.where),
            limit=search.limit,
            with_payload=True,
        )

    def _filter(self, where: ChunkFilter) -> models.Filter:
        """The one place that decides what a user may see (D16) and which versions are in effect (5.1, D29)."""
        mine = models.FieldCondition(key="owner_id", match=models.MatchValue(value=where.user_id))
        shared = models.FieldCondition(key="shared", match=models.MatchValue(value=True))
        return models.Filter(
            must=[
                mine if where.mine_only else models.Filter(should=[shared, mine]),  # should = at least one of them
                models.FieldCondition(key="live", match=models.MatchValue(value=True)),  # activated versions only
                # In effect at some time in [start, end]: starts on or before the end, and ends after the start.
                # An open version ends at OPEN_END, later than any real date.
                models.FieldCondition(key="effective_from", range=models.Range(lte=day_number(where.end))),
                models.FieldCondition(key="effective_to", range=models.Range(gt=day_number(where.start))),
            ]
        )

    def _found(self, point_id: models.ExtendedPointId, score: float, payload: dict[str, object] | None) -> FoundChunk:
        return FoundChunk.model_validate({**(payload or {}), "id": str(point_id), "score": score})

    async def update_version(self, version_id: str, fields: dict[str, int | bool]) -> None:
        """Sets these payload fields on every chunk of the version; its other fields stay as they are."""
        await self.client.set_payload(
            collection_name=self.collection,
            payload=fields,
            points=models.Filter(
                must=[models.FieldCondition(key="version_id", match=models.MatchValue(value=version_id))]
            ),
            wait=True,
        )

    async def close(self) -> None:
        await self.client.close()
