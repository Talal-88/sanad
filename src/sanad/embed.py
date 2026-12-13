"""Turn text into vectors for retrieval.

Every embedder returns two vectors per text:

* a **dense** vector, which captures meaning and works across languages, and
* a **sparse** vector of token weights, which rewards exact term matches.

The real embedder is BGE-M3 (see :mod:`sanad.bge`), a 2 GB model. Tests and CI use
:class:`FakeEmbedder`, which is deterministic and needs no download.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from sanad.normalize import normalize_for_search

FAKE_MODEL = "fake"
"""Setting ``SANAD_EMBEDDING_MODEL=fake`` selects :class:`FakeEmbedder`."""

_TOKEN = re.compile(r"\w+")


@dataclass(frozen=True)
class SparseVector:
    """Token ids and their weights, sorted by id."""

    indices: tuple[int, ...] = ()
    values: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if len(self.indices) != len(self.values):
            raise ValueError("indices and values must have the same length")

    @classmethod
    def from_weights(cls, weights: dict[int, float]) -> SparseVector:
        items = sorted((i, w) for i, w in weights.items() if w > 0)
        return cls(tuple(i for i, _ in items), tuple(w for _, w in items))


@dataclass(frozen=True)
class Embedding:
    dense: tuple[float, ...]
    sparse: SparseVector = field(default_factory=SparseVector)


class Embedder(Protocol):
    """Anything that can embed passages and queries."""

    @property
    def name(self) -> str:
        """Model id, stored with the index so a mismatched embedder is caught."""
        ...

    @property
    def dim(self) -> int:
        """Length of the dense vectors."""
        ...

    def embed(self, texts: Sequence[str]) -> list[Embedding]:
        """Embed a batch of texts, in order."""
        ...


def tokenize(text: str) -> list[str]:
    """Split normalised text into word tokens (Arabic and Latin)."""
    return _TOKEN.findall(normalize_for_search(text))


def _bucket(token: str, size: int) -> int:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % size


class FakeEmbedder:
    """A deterministic stand-in for BGE-M3, for tests and CI.

    Dense vectors are hashed bags of words, so texts that share words are close. There is no
    cross-lingual understanding: it checks the plumbing, not retrieval quality.
    """

    def __init__(self, dim: int = 64, vocab: int = 2**20) -> None:
        self._dim = dim
        self._vocab = vocab

    @property
    def name(self) -> str:
        return FAKE_MODEL

    @property
    def dim(self) -> int:
        return self._dim

    def embed(self, texts: Sequence[str]) -> list[Embedding]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> Embedding:
        counts = Counter(tokenize(text))
        dense = [0.0] * self._dim
        for token, n in counts.items():
            dense[_bucket(token, self._dim)] += n
        norm = math.sqrt(sum(x * x for x in dense)) or 1.0
        weights: dict[int, float] = {}
        for token, n in counts.items():
            idx = _bucket(token, self._vocab)
            weights[idx] = weights.get(idx, 0.0) + 1.0 + math.log(n)
        return Embedding(
            dense=tuple(x / norm for x in dense), sparse=SparseVector.from_weights(weights)
        )


def make_embedder(model_name: str) -> Embedder:
    """The fake embedder for ``"fake"``; otherwise BGE-M3 loaded from ``model_name``."""
    if model_name == FAKE_MODEL:
        return FakeEmbedder()
    from sanad.bge import BGEM3Embedder

    return BGEM3Embedder(model_name)
