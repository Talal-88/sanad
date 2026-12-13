"""Reciprocal rank fusion: combine several rankings into one.

Dense, sparse and BM25 scores live on different scales, so they are not added. Each ranking
instead gives a chunk ``1 / (k + rank)``, and those are summed. A chunk ranked well by several
methods beats one ranked first by a single method. ``k = 60`` is the value from the original
paper (Cormack, Clarke and Buettcher, SIGIR 2009); it keeps the top few ranks from
dominating.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from sanad.chunk import Chunk
from sanad.search import Hit

RRF_K = 60


@dataclass(frozen=True)
class FusedHit:
    chunk: Chunk
    score: float
    ranks: dict[str, int] = field(default_factory=dict)
    """1-based rank of the chunk in each ranking that found it, e.g. {"dense": 1, "bm25": 4}."""


def rrf(
    rankings: Mapping[str, Sequence[Hit]],
    *,
    k: int = RRF_K,
    weights: Mapping[str, float] | None = None,
) -> list[FusedHit]:
    """Fuse named rankings. Ties go to the chunk with the best single rank, then by id."""
    scores: dict[str, float] = {}
    ranks: dict[str, dict[str, int]] = {}
    chunks: dict[str, Chunk] = {}
    for name, hits in rankings.items():
        weight = 1.0 if weights is None else weights.get(name, 1.0)
        for rank, hit in enumerate(hits, start=1):
            cid = hit.chunk.id
            if name in ranks.get(cid, {}):
                continue  # a ranking that repeats a chunk only counts its best rank
            chunks[cid] = hit.chunk
            scores[cid] = scores.get(cid, 0.0) + weight / (k + rank)
            ranks.setdefault(cid, {})[name] = rank
    order = sorted(scores, key=lambda cid: (-scores[cid], min(ranks[cid].values()), cid))
    return [FusedHit(chunks[cid], scores[cid], ranks[cid]) for cid in order]
