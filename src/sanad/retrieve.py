"""Retrieval over the index: any of dense, sparse and BM25 search, fused with RRF.

Dense search is the default and the only method that matches across languages. Sparse and
BM25 match tokens, so for an English question over an Arabic document they can only return
English passages, and in the fusion they outvote the dense ranking. In small hand-checked tests
this pushed correct passages in the other language out of the top 20 (see the README). They
stay available for same-language keyword queries, and ``sanad eval retrieval`` measures every
combination.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from types import TracebackType

from qdrant_client import QdrantClient

from sanad.bm25 import BM25Index
from sanad.config import SearchMethod
from sanad.embed import Embedder
from sanad.fusion import FusedHit, rrf
from sanad.index import load_indexed_chunks, open_index
from sanad.search import Hit, dense_search, sparse_search

CANDIDATES = 30
"""How many results each method contributes before fusion."""
DEFAULT_METHODS: tuple[SearchMethod, ...] = ("dense",)


class Retriever:
    """Searches one index. Use it as a context manager, or call :meth:`close`."""

    def __init__(
        self,
        client: QdrantClient,
        embedder: Embedder,
        *,
        methods: Sequence[SearchMethod] = DEFAULT_METHODS,
        candidates: int = CANDIDATES,
    ) -> None:
        if not methods:
            raise ValueError("at least one search method is needed")
        self._client = client
        self._embedder = embedder
        self._methods = tuple(dict.fromkeys(methods))
        self._candidates = candidates
        self._bm25 = BM25Index(load_indexed_chunks(client)) if "bm25" in methods else None

    @classmethod
    def open(
        cls,
        index_dir: Path,
        embedder: Embedder,
        *,
        methods: Sequence[SearchMethod] = DEFAULT_METHODS,
        candidates: int = CANDIDATES,
    ) -> Retriever:
        client = open_index(index_dir, embedder)
        return cls(client, embedder, methods=methods, candidates=candidates)

    @property
    def methods(self) -> tuple[SearchMethod, ...]:
        return self._methods

    def search(self, query: str, limit: int) -> list[FusedHit]:
        return rrf(self.rankings(query))[:limit]

    def rankings(self, query: str) -> dict[str, list[Hit]]:
        """Each method's own ranking of the query, before fusion. The evaluation fuses them in
        every combination without searching again."""
        if not query.strip():
            return {}
        (embedding,) = self._embedder.embed([query])
        n = self._candidates
        rankings: dict[str, list[Hit]] = {}
        for method in self._methods:
            if method == "dense":
                rankings[method] = dense_search(self._client, embedding.dense, n)
            elif method == "sparse":
                rankings[method] = sparse_search(self._client, embedding.sparse, n)
            elif self._bm25 is not None:
                rankings[method] = self._bm25.search(query, n)
        return rankings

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
