"""BGE-M3 embeddings: one multilingual model, dense and sparse vectors from one forward pass.

BGE-M3 is an XLM-RoBERTa encoder with two heads used here:

* **dense**: the normalised hidden state of the first token ([CLS]), 1024 numbers. Arabic and
  English text with the same meaning land close together, which is what makes cross-lingual
  retrieval work.
* **sparse**: a small linear layer (``sparse_linear.pt``) scores every input token; ReLU keeps
  the positive scores, and each token id keeps its highest score. This is a learned keyword
  match.

This is the same computation as the FlagEmbedding reference code, written against
``transformers`` directly to keep the dependency tree small. It needs the optional ``embed``
extra (``uv sync --extra embed``) and downloads about 2.3 GB on first use.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from sanad.embed import Embedding, SparseVector

DEFAULT_MODEL = "BAAI/bge-m3"
MAX_LENGTH = 1024
"""Tokens per passage. Chunks are at most about 1500 characters, well under this."""

_MODEL_FILES = [
    "config.json",
    "pytorch_model.bin",
    "sparse_linear.pt",
    "sentencepiece.bpe.model",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
]


class EmbedderUnavailableError(RuntimeError):
    """The model or its libraries are not installed."""


def pool_sparse(
    token_ids: Iterable[int], weights: Iterable[float], skip: set[int]
) -> dict[int, float]:
    """Keep the highest positive weight of each token id, ignoring special tokens."""
    pooled: dict[int, float] = {}
    for token, weight in zip(token_ids, weights, strict=True):
        if token in skip or weight <= 0:
            continue
        if weight > pooled.get(token, 0.0):
            pooled[token] = weight
    return pooled


class BGEM3Embedder:
    """BGE-M3 on CPU (or another torch device)."""

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        *,
        batch_size: int = 8,
        max_length: int = MAX_LENGTH,
        device: str = "cpu",
    ) -> None:
        try:
            import torch
            from huggingface_hub import snapshot_download
            from transformers import AutoModel, AutoTokenizer
        except ImportError as exc:
            raise EmbedderUnavailableError(
                "BGE-M3 needs the optional embed dependencies; run: uv sync --extra embed"
            ) from exc

        self._torch: Any = torch
        self._name = model_name
        self._batch_size = batch_size
        self._max_length = max_length
        self._device = device

        path = Path(snapshot_download(model_name, allow_patterns=_MODEL_FILES))
        self._tokenizer: Any = AutoTokenizer.from_pretrained(path)
        self._model: Any = AutoModel.from_pretrained(path).to(device).eval()
        hidden = self._model.config.hidden_size
        self._sparse: Any = torch.nn.Linear(hidden, 1).to(device).eval()
        state = torch.load(path / "sparse_linear.pt", map_location=device, weights_only=True)
        self._sparse.load_state_dict(state)
        tok = self._tokenizer
        self._skip = {
            i
            for i in (tok.cls_token_id, tok.eos_token_id, tok.pad_token_id, tok.unk_token_id)
            if i is not None
        }

    @property
    def name(self) -> str:
        return self._name

    @property
    def dim(self) -> int:
        return int(self._model.config.hidden_size)

    def embed(self, texts: Sequence[str]) -> list[Embedding]:
        # Batching texts of similar length wastes less work on padding.
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]), reverse=True)
        results: list[Embedding | None] = [None] * len(texts)
        for start in range(0, len(order), self._batch_size):
            batch = order[start : start + self._batch_size]
            for i, emb in zip(batch, self._embed_batch([texts[i] for i in batch]), strict=True):
                results[i] = emb
        return [r for r in results if r is not None]

    def _embed_batch(self, texts: list[str]) -> list[Embedding]:
        torch = self._torch
        encoded = self._tokenizer(
            texts,
            padding=True,
            truncation=True,
            max_length=self._max_length,
            return_tensors="pt",
        ).to(self._device)
        with torch.inference_mode():
            hidden = self._model(**encoded).last_hidden_state
            dense = torch.nn.functional.normalize(hidden[:, 0], dim=-1)
            weights = torch.relu(self._sparse(hidden)).squeeze(-1)
        out = []
        for row in range(len(texts)):
            mask = encoded["attention_mask"][row].bool()
            pooled = pool_sparse(
                encoded["input_ids"][row][mask].tolist(),
                weights[row][mask].tolist(),
                self._skip,
            )
            out.append(
                Embedding(
                    dense=tuple(dense[row].tolist()), sparse=SparseVector.from_weights(pooled)
                )
            )
        return out
