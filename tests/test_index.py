from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from sanad.chunk import Chunk
from sanad.embed import FakeEmbedder
from sanad.index import (
    COLLECTION,
    IndexMeta,
    IndexStateError,
    build_index,
    chunks_digest,
    load_indexed_chunks,
    open_index,
    outdated,
    point_id,
    read_meta,
)


def test_point_id_is_stable_and_unique() -> None:
    assert point_id("law:art-38") == point_id("law:art-38")
    assert point_id("law:art-38") != point_id("law:art-39")


def test_build_and_reopen_index(tmp_path: Path, sample_chunks: list[Chunk]) -> None:
    embedder = FakeEmbedder()
    seen: list[int] = []
    meta = build_index(sample_chunks, embedder, tmp_path, batch_size=3, progress=seen.append)

    assert seen == [3, 1]
    assert meta.chunks == 4
    assert json.loads((tmp_path / "index.json").read_text("utf-8")) == {
        "model": "fake",
        "dim": 64,
        "chunks": 4,
        "chunks_digest": chunks_digest(sample_chunks),
    }
    assert not (tmp_path / "qdrant.tmp").exists()

    client = open_index(tmp_path, embedder)
    try:
        assert client.count(COLLECTION).count == 4
        stored = sorted(load_indexed_chunks(client), key=lambda c: c.id)
    finally:
        client.close()
    assert stored == sorted(sample_chunks, key=lambda c: c.id)


def test_rebuild_replaces_old_index(tmp_path: Path, sample_chunks: list[Chunk]) -> None:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path)
    build_index(sample_chunks[:2], embedder, tmp_path)
    client = open_index(tmp_path, embedder)
    try:
        assert client.count(COLLECTION).count == 2
    finally:
        client.close()
    assert read_meta(tmp_path).chunks == 2


def test_an_index_knows_whether_it_holds_the_ingested_chunks(
    tmp_path: Path, sample_chunks: list[Chunk]
) -> None:
    meta = build_index(sample_chunks, FakeEmbedder(), tmp_path)
    assert read_meta(tmp_path) == meta
    assert outdated(meta, sample_chunks) is None
    assert outdated(meta, sample_chunks[::-1]) is None  # order does not matter

    edited = [replace(sample_chunks[0], heading="Fees › Late payment"), *sample_chunks[1:]]
    assert outdated(meta, edited) == (
        "the chunks have changed since the index was built; run `sanad index` again"
    )
    assert "have changed" in (outdated(meta, sample_chunks[:3]) or "")


def test_an_index_from_before_the_fingerprint_is_reported(
    tmp_path: Path, sample_chunks: list[Chunk]
) -> None:
    (tmp_path / "qdrant").mkdir()
    (tmp_path / "index.json").write_text('{"model": "fake", "dim": 64, "chunks": 4}', "utf-8")
    meta = read_meta(tmp_path)
    assert meta == IndexMeta("fake", 64, 4)
    assert "built before version 0.6" in (outdated(meta, sample_chunks) or "")


def test_missing_index_is_reported(tmp_path: Path) -> None:
    with pytest.raises(IndexStateError, match="sanad index"):
        open_index(tmp_path, FakeEmbedder())


def test_mismatched_embedder_is_rejected(tmp_path: Path, sample_chunks: list[Chunk]) -> None:
    build_index(sample_chunks, FakeEmbedder(dim=64), tmp_path)
    with pytest.raises(IndexStateError, match="built with fake"):
        open_index(tmp_path, FakeEmbedder(dim=32))


def test_empty_chunk_list_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(IndexStateError, match="sanad ingest"):
        build_index([], FakeEmbedder(), tmp_path)
