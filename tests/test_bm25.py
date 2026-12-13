from __future__ import annotations

import pytest

from sanad.bm25 import BM25Index, bm25_tokens, strip_prefix
from sanad.chunk import Chunk


@pytest.mark.parametrize(
    ("token", "stem"),
    [
        ("العامل", "عامل"),
        ("للعامل", "عامل"),
        ("والعامل", "عامل"),
        ("وبالعامل", "عامل"),
        ("الى", "الى"),  # too short to strip
        ("leave", "leave"),
    ],
)
def test_strip_prefix(token: str, stem: str) -> None:
    assert strip_prefix(token) == stem


def test_bm25_tokens_normalise_then_strip() -> None:
    assert bm25_tokens("الإجازة السنوية") == ["اجازه", "سنويه"]


def test_search_matches_arabic_across_prefixes(sample_chunks: list[Chunk]) -> None:
    hits = BM25Index(sample_chunks).search("للإجازة السنوية", limit=3)
    assert hits[0].chunk.id == "law:art-63"


def test_search_uses_heading_words(sample_chunks: list[Chunk]) -> None:
    hits = BM25Index(sample_chunks).search("attendance policy", limit=3)
    assert [h.chunk.id for h in hits] == ["handbook:s001"]


def test_search_ranks_and_limits(sample_chunks: list[Chunk]) -> None:
    hits = BM25Index(sample_chunks).search("students fees refunded", limit=1)
    assert len(hits) == 1
    assert hits[0].chunk.id == "handbook:s002"


def test_no_overlap_or_empty_index_returns_nothing(sample_chunks: list[Chunk]) -> None:
    assert BM25Index(sample_chunks).search("قرصان", limit=5) == []
    assert BM25Index(sample_chunks).search("   ", limit=5) == []
    assert BM25Index([]).search("leave", limit=5) == []
    assert len(BM25Index(sample_chunks)) == 4
