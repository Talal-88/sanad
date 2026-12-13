from __future__ import annotations

from pathlib import Path

import pytest

from sanad.chunk import Chunk
from sanad.config import SearchMethod
from sanad.embed import FakeEmbedder
from sanad.index import build_index
from sanad.retrieve import Retriever


def test_retriever_fuses_all_three_methods(tmp_path: Path, sample_chunks: list[Chunk]) -> None:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path)
    methods: tuple[SearchMethod, ...] = ("dense", "sparse", "bm25")
    with Retriever.open(tmp_path, embedder, methods=methods) as retriever:
        hits = retriever.search("tuition fees refunded", limit=2)
        assert len(hits) == 2
        assert hits[0].chunk.id == "handbook:s002"
        assert set(hits[0].ranks) == {"dense", "sparse", "bm25"}
        assert retriever.search("  ", limit=2) == []


def test_retriever_respects_candidate_limit(tmp_path: Path, sample_chunks: list[Chunk]) -> None:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path)
    methods: tuple[SearchMethod, ...] = ("dense", "bm25")
    with Retriever.open(tmp_path, embedder, methods=methods, candidates=1) as retriever:
        hits = retriever.search("annual leave students", limit=10)
    assert all(rank == 1 for h in hits for rank in h.ranks.values())


def test_dense_only_by_default(tmp_path: Path, sample_chunks: list[Chunk]) -> None:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path)
    with Retriever.open(tmp_path, embedder) as retriever:
        assert retriever.methods == ("dense",)
        hits = retriever.search("annual leave", limit=4)
    assert len(hits) == 4
    assert all(set(h.ranks) == {"dense"} for h in hits)


def test_methods_are_required(tmp_path: Path, sample_chunks: list[Chunk]) -> None:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path)
    with pytest.raises(ValueError, match="at least one"):
        Retriever.open(tmp_path, embedder, methods=())
