from __future__ import annotations

import math

from sanad.chunk import Chunk
from sanad.fusion import rrf
from sanad.search import Hit


def _hits(*ids: str) -> list[Hit]:
    return [Hit(Chunk(id=i, doc_id="d", text=i, page_start=1, page_end=1), 1.0) for i in ids]


def test_chunk_found_by_several_methods_wins() -> None:
    fused = rrf({"dense": _hits("a", "b"), "bm25": _hits("c", "b")})
    assert [h.chunk.id for h in fused] == ["b", "a", "c"]
    assert fused[0].ranks == {"dense": 2, "bm25": 2}
    assert math.isclose(fused[0].score, 2 / 62)


def test_scores_follow_the_formula() -> None:
    (only,) = rrf({"dense": _hits("a")}, k=10)
    assert math.isclose(only.score, 1 / 11)


def test_ties_break_on_best_rank_then_id() -> None:
    fused = rrf({"x": _hits("b", "a"), "y": _hits("a", "b")})
    # Equal scores and equal best ranks: fall back to the id.
    assert [h.chunk.id for h in fused] == ["a", "b"]


def test_weights_scale_a_ranking() -> None:
    fused = rrf({"dense": _hits("a"), "bm25": _hits("b")}, weights={"bm25": 2.0})
    assert [h.chunk.id for h in fused] == ["b", "a"]


def test_repeated_chunk_counts_once_per_ranking() -> None:
    (only,) = rrf({"dense": _hits("a", "a")})
    assert only.ranks == {"dense": 1}
    assert math.isclose(only.score, 1 / 61)


def test_empty_rankings() -> None:
    assert rrf({}) == []
    assert rrf({"dense": []}) == []
