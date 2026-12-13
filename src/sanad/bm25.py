"""BM25 keyword search over normalised tokens.

BM25 scores a passage by how many query words it contains, weighting rare words more and
long passages less. It complements the learned vectors: article numbers, names and exact
legal terms are matched literally.

Arabic attaches the definite article and some prepositions to the word ("العامل",
"للعامل", "وبالعامل"), so a light prefix strip lets "عامل" match all of them. This is not full
stemming: suffixes and broken plurals are left to the dense vectors.
"""

from __future__ import annotations

from collections.abc import Sequence

from rank_bm25 import BM25Okapi

from sanad.chunk import Chunk
from sanad.embed import tokenize
from sanad.search import Hit

# Longest first. Text is already folded, so "أ"/"إ" variants are not needed.
_ARABIC_PREFIXES = ("وبال", "وال", "بال", "كال", "فال", "لل", "ال")
_MIN_STEM = 3


def strip_prefix(token: str) -> str:
    """Remove one attached article or preposition, keeping at least three letters."""
    for prefix in _ARABIC_PREFIXES:
        if token.startswith(prefix) and len(token) - len(prefix) >= _MIN_STEM:
            return token[len(prefix) :]
    return token


def bm25_tokens(text: str) -> list[str]:
    return [strip_prefix(t) for t in tokenize(text)]


class BM25Index:
    """An in-memory BM25 index over chunks. Building it for a few thousand chunks is fast."""

    def __init__(self, chunks: Sequence[Chunk]) -> None:
        self._chunks = list(chunks)
        corpus = [bm25_tokens(c.search_text) for c in self._chunks]
        self._bm25 = BM25Okapi(corpus) if corpus else None

    def __len__(self) -> int:
        return len(self._chunks)

    def search(self, query: str, limit: int) -> list[Hit]:
        """Chunks that share at least one word with ``query``, best first."""
        tokens = bm25_tokens(query)
        if self._bm25 is None or not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked = sorted(range(len(self._chunks)), key=lambda i: scores[i], reverse=True)
        return [Hit(self._chunks[i], float(scores[i])) for i in ranked[:limit] if scores[i] > 0]
