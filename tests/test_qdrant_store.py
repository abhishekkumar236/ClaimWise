"""The Qdrant layout (M3): two vectors per chunk, the payload indexes, and refusing a collection in another layout."""

from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from helpers import DIM
from qdrant_client import models

from claimwise.core.config import get_settings
from claimwise.embeddings.qdrant_store import (
    BM25,
    BM25_MODEL,
    DENSE,
    CollectionLayoutError,
    QdrantStore,
    VectorData,
)


@pytest.fixture
async def unused_store() -> AsyncIterator[QdrantStore]:
    """A store whose collection doesn't exist yet; deleted afterwards whatever the test made."""
    store = QdrantStore(get_settings().qdrant_url, f"claimwise_test_{uuid4().hex[:8]}", DIM)
    yield store
    if await store.client.collection_exists(store.collection):
        await store.client.delete_collection(store.collection)
    await store.close()


async def test_a_new_collection_gets_a_dense_and_a_bm25_vector_and_every_payload_index(
    unused_store: QdrantStore,
) -> None:
    await unused_store.initialize()

    info = await unused_store.client.get_collection(unused_store.collection)
    assert isinstance(info.config.params.vectors, dict)
    dense = info.config.params.vectors[DENSE]
    assert (dense.size, dense.distance) == (DIM, models.Distance.COSINE)
    assert (info.config.params.sparse_vectors or {})[BM25].modifier == models.Modifier.IDF
    assert set(info.payload_schema) == {
        "document_id", "version_id", "owner_id", "shared", "live", "chunk_index", "effective_from", "effective_to"
    }


async def test_starting_again_on_our_own_layout_is_fine(unused_store: QdrantStore) -> None:
    await unused_store.initialize()
    await unused_store.initialize()  # every worker start does this


@pytest.mark.parametrize(
    "old_layout",
    [
        models.VectorParams(size=DIM, distance=models.Distance.COSINE),  # before M3: one unnamed vector
        {DENSE: models.VectorParams(size=DIM + 1, distance=models.Distance.COSINE)},  # another embedding size
    ],
    ids=["unnamed vector", "other size"],
)
async def test_a_collection_in_another_layout_is_refused_and_left_alone(
    unused_store: QdrantStore, old_layout: models.VectorParams | dict[str, models.VectorParams]
) -> None:
    await unused_store.client.create_collection(unused_store.collection, vectors_config=old_layout)

    with pytest.raises(CollectionLayoutError, match="delete the collection"):
        await unused_store.initialize()

    info = await unused_store.client.get_collection(unused_store.collection)
    assert info.config.params.vectors == old_layout  # not deleted, not changed (D28)
    assert info.payload_schema == {}


async def test_a_saved_chunk_can_be_found_by_its_exact_words_and_by_meaning(vector_store: QdrantStore) -> None:
    texts = [
        "Section 45 of the Insurance Act: no claim can be questioned after three years.",
        "The waiting period for cataract surgery is two years.",
        "Room rent is capped at one percent of the sum insured.",
    ]
    await vector_store.save_embeddings(
        [
            VectorData(id=str(uuid4()), vector=[1.0] * (DIM - 1) + [float(n)], text=text, payload={"chunk_index": n})
            for n, text in enumerate(texts)
        ]
    )

    by_words = await vector_store.client.query_points(
        vector_store.collection, query=models.Document(text="Section 45", model=BM25_MODEL), using=BM25, with_payload=True
    )
    by_meaning = await vector_store.client.query_points(
        vector_store.collection, query=[1.0] * (DIM - 1) + [2.0], using=DENSE, limit=1, with_payload=True
    )

    assert [(point.payload or {})["text"] for point in by_words.points] == [texts[0]]  # only the chunk with the words
    assert [(point.payload or {})["chunk_index"] for point in by_meaning.points] == [2]  # the nearest vector
