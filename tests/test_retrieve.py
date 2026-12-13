from __future__ import annotations

from pathlib import Path

from sanad.chunk import Chunk
from sanad.embed import FakeEmbedder
from sanad.index import build_index
from sanad.retrieve import Retriever


def test_retriever_fuses_all_three_methods(tmp_path: Path, sample_chunks: list[Chunk]) -> None:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path)
    with Retriever.open(tmp_path, embedder) as retriever:
        hits = retriever.search("tuition fees refunded", limit=2)
        assert len(hits) == 2
        assert hits[0].chunk.id == "handbook:s002"
        assert set(hits[0].ranks) == {"dense", "sparse", "bm25"}
        assert retriever.search("  ", limit=2) == []


def test_retriever_respects_candidate_limit(tmp_path: Path, sample_chunks: list[Chunk]) -> None:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path)
    with Retriever.open(tmp_path, embedder, candidates=1) as retriever:
        hits = retriever.search("annual leave students", limit=10)
    assert all(rank == 1 for h in hits for rank in h.ranks.values())
