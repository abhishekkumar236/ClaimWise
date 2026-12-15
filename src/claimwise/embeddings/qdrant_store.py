from datetime import date
from itertools import batched
from typing import ClassVar

from pydantic import BaseModel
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
