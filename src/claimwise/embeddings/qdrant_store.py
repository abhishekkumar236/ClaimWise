from itertools import batched

from pydantic import BaseModel
from qdrant_client import AsyncQdrantClient, models


class VectorData(BaseModel):
    id: str  # a UUID; the same document + chunk number always gives the same id, so saving twice overwrites
    vector: list[float]  # one vector per point; its length must equal EMBEDDING_DIM
    payload: dict[str, str | int]

    def to_point_struct(self) -> models.PointStruct:
        return models.PointStruct(id=self.id, vector=self.vector, payload=self.payload)


class QdrantStore:
    _TIMEOUT_SECONDS = 30
    _UPSERT_BATCH = 64  # points per request; 64 x 2048 floats is about 1 MB of JSON

    def __init__(self, url: str, collection: str, dimension: int) -> None:
        self.client = AsyncQdrantClient(url=url, timeout=self._TIMEOUT_SECONDS)
        self.collection = collection
        self.dimension = dimension

    async def initialize(self) -> None:
        exists = await self.client.collection_exists(collection_name=self.collection)

        if not exists:
            await self.client.create_collection(
                collection_name=self.collection,
                vectors_config=models.VectorParams(
                    size=self.dimension,
                    distance=models.Distance.COSINE,
                ),
            )
        # Indexes for filtering by document (search within a file, delete a file's old chunks).
        # Creating an index that already exists is accepted, so this is safe on every start.
        await self.client.create_payload_index(
            self.collection, "document_id", models.PayloadSchemaType.KEYWORD, wait=True
        )
        await self.client.create_payload_index(
            self.collection, "chunk_index", models.PayloadSchemaType.INTEGER, wait=True
        )

    async def save_embeddings(self, data: list[VectorData]) -> None:
        for batch in batched(data, self._UPSERT_BATCH):
            points = [item.to_point_struct() for item in batch]
            await self.client.upsert(
                collection_name=self.collection, wait=True, points=points
            )

    async def delete_chunks_from(self, document_id: str, first_index: int) -> None:
        """Deletes the document's chunks numbered first_index and up (left over when a re-run made fewer)."""
        await self.client.delete(
            collection_name=self.collection,
            points_selector=models.Filter(
                must=[
                    models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id)),
                    models.FieldCondition(key="chunk_index", range=models.Range(gte=first_index)),
                ]
            ),
            wait=True,
        )

    async def close(self) -> None:
        await self.client.close()
