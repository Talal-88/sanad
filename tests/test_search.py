from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from qdrant_client import QdrantClient

from sanad.chunk import Chunk
from sanad.embed import FakeEmbedder, SparseVector
from sanad.index import build_index, open_index
from sanad.search import dense_search, sparse_search


@pytest.fixture
def client(tmp_path: Path, sample_chunks: list[Chunk]) -> Iterator[QdrantClient]:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path)
    client = open_index(tmp_path, embedder)
    yield client
    client.close()


def test_dense_search_ranks_matching_chunk_first(client: QdrantClient) -> None:
    (query,) = FakeEmbedder().embed(["tuition fees refunded"])
    hits = dense_search(client, query.dense, limit=3)
    assert len(hits) == 3
    assert hits[0].chunk.id == "handbook:s002"
    assert hits[0].chunk.heading == "Fees › Refunds"
    assert hits[0].score >= hits[1].score >= hits[2].score


def test_sparse_search_matches_folded_arabic(client: QdrantClient) -> None:
    # "اجازه سنويه" has no hamza or taa marbuta, unlike the stored text.
    (query,) = FakeEmbedder().embed(["اجازه سنويه"])
    hits = sparse_search(client, query.sparse, limit=5)
    assert hits[0].chunk.id == "law:art-63"
    assert hits[0].chunk.article == "63"


def test_sparse_search_returns_only_overlapping_chunks(client: QdrantClient) -> None:
    (query,) = FakeEmbedder().embed(["absence warnings"])
    assert [h.chunk.id for h in sparse_search(client, query.sparse, limit=5)] == ["handbook:s001"]


def test_empty_sparse_query_returns_nothing(client: QdrantClient) -> None:
    assert sparse_search(client, SparseVector(), limit=5) == []
