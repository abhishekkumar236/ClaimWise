from pydantic import BaseModel
from qdrant_client import AsyncQdrantClient, models

from claimwise.core.config import get_settings


class VectorData(BaseModel):
    id: int
    vector: list[float]  # one vector per point; its length must equal EMBEDDING_DIM
    payload: dict[str, str]

    def to_point_struct(self) -> models.PointStruct:
        return models.PointStruct(id=self.id, vector=self.vector, payload=self.payload)


class QdrantStore:
    def __init__(self) -> None:
        settings = get_settings()

        self.client = AsyncQdrantClient(url=settings.qdrant_url)
        self.collection = settings.qdrant_collection
        self.dimension = settings.embedding_dim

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

    async def save_embeddings(self, data: list[VectorData]) -> None:
        points = [item.to_point_struct() for item in data]
        await self.client.upsert(
            collection_name=self.collection, wait=True, points=points
        )
