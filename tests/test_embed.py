from __future__ import annotations

import math

import pytest

from sanad.embed import Embedder, FakeEmbedder, SparseVector, tokenize


def _cosine(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_tokenize_folds_arabic_variants_and_case() -> None:
    assert tokenize("مكافأة نهاية الخدمة") == tokenize("مكافاه نهايه الخدمه")
    assert tokenize("Notice PERIOD, 30 days") == ["notice", "period", "30", "days"]
    assert tokenize("المادة ( ٣٨ )") == ["الماده", "38"]


def test_fake_embedder_is_deterministic_and_normalised() -> None:
    embedder = FakeEmbedder(dim=32)
    first, again = embedder.embed(["annual leave"]), embedder.embed(["annual leave"])
    assert first == again
    assert len(first[0].dense) == 32
    assert math.isclose(math.sqrt(sum(x * x for x in first[0].dense)), 1.0)


def test_fake_embedder_ranks_shared_words_higher() -> None:
    embedder = FakeEmbedder()
    query, near, far = embedder.embed(
        ["annual leave days", "workers get annual leave of 30 days", "tuition fee refunds"]
    )
    assert _cosine(query.dense, near.dense) > _cosine(query.dense, far.dense)
    assert set(query.sparse.indices) <= set(near.sparse.indices)


def test_fake_embedder_satisfies_protocol() -> None:
    embedder: Embedder = FakeEmbedder()
    assert embedder.name == "fake"
    assert embedder.dim == 64


def test_empty_text_gives_zero_vector() -> None:
    (emb,) = FakeEmbedder(dim=8).embed([""])
    assert emb.dense == (0.0,) * 8
    assert emb.sparse == SparseVector()


def test_sparse_vector_from_weights_sorts_and_drops_zeros() -> None:
    vec = SparseVector.from_weights({7: 0.5, 2: 1.0, 9: 0.0})
    assert vec.indices == (2, 7)
    assert vec.values == (1.0, 0.5)
    with pytest.raises(ValueError):
        SparseVector((1, 2), (1.0,))
