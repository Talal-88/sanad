from __future__ import annotations

import sys

import pytest

from sanad.bge import BGEM3Embedder, EmbedderUnavailableError, pool_sparse
from sanad.embed import FakeEmbedder, make_embedder


def test_pool_sparse_keeps_max_positive_weight_per_token() -> None:
    ids = [0, 42, 7, 42, 2, 1]
    weights = [0.9, 0.2, 0.0, 0.5, 0.3, 0.8]
    assert pool_sparse(ids, weights, skip={0, 1, 2}) == {42: 0.5}


def test_pool_sparse_drops_negative_weights() -> None:
    assert pool_sparse([5, 6], [-0.1, 0.4], skip=set()) == {6: 0.4}


def test_missing_extra_gives_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(EmbedderUnavailableError, match="uv sync --extra embed"):
        BGEM3Embedder()


def test_make_embedder_selects_fake() -> None:
    assert isinstance(make_embedder("fake"), FakeEmbedder)
