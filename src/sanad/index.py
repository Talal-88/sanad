"""Store chunks and their vectors in a local Qdrant collection.

Qdrant runs embedded, inside this process, with its files under ``data/index/qdrant``: there
is no server to start. Each point holds one chunk as its payload plus two named vectors,
``dense`` (cosine distance) and ``sparse``.

The index is always rebuilt from scratch into a temporary folder and swapped in only when
complete, so an interrupted build never leaves a half-written index. ``index.json`` records
which embedder built it, because vectors from different models cannot be compared, and a
fingerprint of the chunks it holds, so a later ``sanad ingest`` that changes them is noticed.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from qdrant_client import QdrantClient, models

from sanad.chunk import Chunk
from sanad.embed import Embedder

COLLECTION = "chunks"
DENSE = "dense"
SPARSE = "sparse"
META_FILE = "index.json"
_QDRANT_DIR = "qdrant"
_NAMESPACE = uuid.UUID("6f1c3c2e-7c0a-4d8e-9a59-5a6e2d0b8f10")

Progress = Callable[[int], None]
"""Called with the number of chunks just indexed."""


class IndexStateError(RuntimeError):
    """The index is missing or was built with a different embedder."""


@dataclass(frozen=True)
class IndexMeta:
    model: str
    dim: int
    chunks: int
    chunks_digest: str | None = None
    """Fingerprint of the indexed chunks (see :func:`chunks_digest`). Indexes built before
    version 0.6 have none."""


def chunks_digest(chunks: Sequence[Chunk]) -> str:
    """A SHA-256 fingerprint of the chunks, in any order: it changes when any text, heading or
    page number does."""
    digest = hashlib.sha256()
    for chunk in sorted(chunks, key=lambda c: c.id):
        record = json.dumps(chunk.to_dict(), ensure_ascii=False, sort_keys=True)
        digest.update(record.encode("utf-8") + b"\n")
    return digest.hexdigest()


def outdated(meta: IndexMeta, chunks: Sequence[Chunk]) -> str | None:
    """Why an index no longer matches the ingested ``chunks``, or None when it does."""
    if meta.chunks_digest is None:
        return (
            "the index does not record which chunks it holds (it was built before version "
            "0.6); run `sanad index` again"
        )
    if meta.chunks_digest != chunks_digest(chunks):
        return "the chunks have changed since the index was built; run `sanad index` again"
    return None


def point_id(chunk_id: str) -> str:
    """A stable UUID for a chunk id, since Qdrant ids must be integers or UUIDs."""
    return str(uuid.uuid5(_NAMESPACE, chunk_id))


def _points(chunks: Sequence[Chunk], embedder: Embedder) -> list[models.PointStruct]:
    embeddings = embedder.embed([c.search_text for c in chunks])
    return [
        models.PointStruct(
            id=point_id(chunk.id),
            vector={
                DENSE: list(emb.dense),
                SPARSE: models.SparseVector(
                    indices=list(emb.sparse.indices), values=list(emb.sparse.values)
                ),
            },
            payload=chunk.to_dict(),
        )
        for chunk, emb in zip(chunks, embeddings, strict=True)
    ]


def build_index(
    chunks: Sequence[Chunk],
    embedder: Embedder,
    index_dir: Path,
    *,
    batch_size: int = 32,
    progress: Progress | None = None,
) -> IndexMeta:
    """Embed every chunk and write a fresh index, replacing any existing one."""
    if not chunks:
        raise IndexStateError("no chunks to index; run `sanad ingest` first")
    index_dir.mkdir(parents=True, exist_ok=True)
    tmp = index_dir / (_QDRANT_DIR + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)

    client = QdrantClient(path=str(tmp))
    try:
        client.create_collection(
            COLLECTION,
            vectors_config={
                DENSE: models.VectorParams(size=embedder.dim, distance=models.Distance.COSINE)
            },
            sparse_vectors_config={SPARSE: models.SparseVectorParams()},
        )
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            client.upsert(COLLECTION, points=_points(batch, embedder))
            if progress:
                progress(len(batch))
    finally:
        client.close()

    final = index_dir / _QDRANT_DIR
    shutil.rmtree(final, ignore_errors=True)
    tmp.rename(final)
    meta = IndexMeta(
        model=embedder.name,
        dim=embedder.dim,
        chunks=len(chunks),
        chunks_digest=chunks_digest(chunks),
    )
    (index_dir / META_FILE).write_text(json.dumps(asdict(meta), indent=2) + "\n", "utf-8")
    return meta


def read_meta(index_dir: Path) -> IndexMeta:
    path = index_dir / META_FILE
    if not path.exists() or not (index_dir / _QDRANT_DIR).exists():
        raise IndexStateError(f"no index in {index_dir}; run `sanad index` first")
    return IndexMeta(**json.loads(path.read_text("utf-8")))


def open_index(index_dir: Path, embedder: Embedder) -> QdrantClient:
    """Open the index for searching with ``embedder``. Close the client when done."""
    meta = read_meta(index_dir)
    if meta.model != embedder.name or meta.dim != embedder.dim:
        raise IndexStateError(
            f"index was built with {meta.model} ({meta.dim} dims) but the configured "
            f"embedder is {embedder.name} ({embedder.dim} dims); run `sanad index` again"
        )
    return QdrantClient(path=str(index_dir / _QDRANT_DIR))


def load_indexed_chunks(client: QdrantClient) -> list[Chunk]:
    """Every chunk stored in the index, in no particular order."""
    chunks: list[Chunk] = []
    offset: models.ExtendedPointId | None = None
    while True:
        points, offset = client.scroll(
            COLLECTION, limit=256, offset=offset, with_payload=True, with_vectors=False
        )
        chunks.extend(Chunk(**p.payload) for p in points if p.payload is not None)
        if offset is None:
            return chunks
