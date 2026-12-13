"""Hybrid retrieval: dense, sparse and BM25 search over the index, fused with RRF."""

from __future__ import annotations

from pathlib import Path
from types import TracebackType

from qdrant_client import QdrantClient

from sanad.bm25 import BM25Index
from sanad.embed import Embedder
from sanad.fusion import FusedHit, rrf
from sanad.index import load_indexed_chunks, open_index
from sanad.search import dense_search, sparse_search

CANDIDATES = 30
"""How many results each method contributes before fusion."""


class Retriever:
    """Searches one index. Use it as a context manager, or call :meth:`close`."""

    def __init__(
        self, client: QdrantClient, embedder: Embedder, *, candidates: int = CANDIDATES
    ) -> None:
        self._client = client
        self._embedder = embedder
        self._candidates = candidates
        self._bm25 = BM25Index(load_indexed_chunks(client))

    @classmethod
    def open(cls, index_dir: Path, embedder: Embedder, **kwargs: int) -> Retriever:
        return cls(open_index(index_dir, embedder), embedder, **kwargs)

    def search(self, query: str, limit: int) -> list[FusedHit]:
        if not query.strip():
            return []
        (embedding,) = self._embedder.embed([query])
        n = self._candidates
        rankings = {
            "dense": dense_search(self._client, embedding.dense, n),
            "sparse": sparse_search(self._client, embedding.sparse, n),
            "bm25": self._bm25.search(query, n),
        }
        return rrf(rankings)[:limit]

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Retriever:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
