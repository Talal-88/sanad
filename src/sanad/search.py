"""Search the index. Each function returns chunks ranked best first.

* :func:`dense_search` finds passages with similar *meaning*, in either language.
* :func:`sparse_search` finds passages that share heavily weighted *tokens* with the query.
"""

from __future__ import annotations

from dataclasses import dataclass

from qdrant_client import QdrantClient, models

from sanad.chunk import Chunk
from sanad.embed import SparseVector
from sanad.index import COLLECTION, DENSE, SPARSE


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float
    """Higher is better. Scores from different searches are not comparable."""


def _hits(points: list[models.ScoredPoint]) -> list[Hit]:
    return [Hit(Chunk(**p.payload), p.score) for p in points if p.payload is not None]


def dense_search(client: QdrantClient, vector: tuple[float, ...], limit: int) -> list[Hit]:
    """Nearest chunks by cosine similarity of dense vectors."""
    result = client.query_points(
        COLLECTION, query=list(vector), using=DENSE, limit=limit, with_payload=True
    )
    return _hits(result.points)


def sparse_search(client: QdrantClient, vector: SparseVector, limit: int) -> list[Hit]:
    """Chunks with the highest dot product of sparse token weights."""
    if not vector.indices:
        return []
    query = models.SparseVector(indices=list(vector.indices), values=list(vector.values))
    result = client.query_points(
        COLLECTION, query=query, using=SPARSE, limit=limit, with_payload=True
    )
    return _hits(result.points)
