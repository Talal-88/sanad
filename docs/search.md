# Search

Retrieval uses [BGE-M3](https://huggingface.co/BAAI/bge-m3), a multilingual embedding model.
Its libraries are an optional extra, and the model (about 2.3 GB) downloads from Hugging Face
the first time it is used:

```powershell
uv sync --extra embed
```

Build the index from the ingested chunks, then search it in either language:

```powershell
uv run sanad index
```

```powershell
uv run sanad search "What are the goals for the health sector?"
```

Each result shows its citation (document and pages), its heading, and which search methods
found it.

The index keeps the chunks it was built from. Run `sanad index` again after every
`sanad ingest`, and after upgrading Sanad, since a new version may read or split the documents
differently; version 0.6 does. `sanad index` records a fingerprint of the chunks, and
`sanad search`, `sanad ask`, `sanad serve` and `sanad doctor` warn when it no longer matches
the ingested chunks, or when an index built by an older version has none.

On the development machine (8 CPU threads, no GPU), indexing the 116 chunks of version 1.0 took
106 and 109 s in two runs (the 117 chunks of version 0.6 took 141 to 165 s), and a search takes
about 0.2 s once the model is loaded. Loading the model from the local cache
took 30 s.

## How retrieval works

1. **Embedding.** Each chunk, with its heading, gets two vectors from BGE-M3: a dense vector
   that captures meaning across Arabic and English, and a sparse vector of learned token
   weights that rewards exact terms.
2. **Index.** Chunks and vectors are stored in [Qdrant](https://qdrant.tech) running embedded
   in the process, under `data/index/`. No server is needed. The index records which model
   built it, and search refuses to use an index built by a different model.
3. **Search.** By default a query runs a dense search only. Sparse search and a BM25 keyword
   search over normalised tokens are also built in (BM25 strips attached Arabic articles and
   prepositions, so "عامل" matches "العامل" and "للعامل"). Turn them on per query with
   `--method`, or for every query with `SANAD_SEARCH_METHODS`:

   ```powershell
   uv run sanad search "economic diversification" --method dense --method bm25
   ```

4. **Fusion.** When several methods run, their rankings are combined with reciprocal rank
   fusion (RRF, k = 60): each method gives a chunk `1 / (60 + rank)`, and the sums decide the
   order.

**Why dense only by default.** Sparse and BM25 match tokens, so they cannot match an English
question to an Arabic passage. They only find passages in the language of the question, and
they outvote the dense ranking in the fusion. On six hand-picked questions about Vision 2040
priorities (three in English, three in Arabic), every method combination put a correct section
first, but only dense search alone also returned the matching section of the *other* language
document, at ranks 2 to 6; with all three methods fused it fell out of the top 20. An earlier
check on a corpus that included an Arabic law showed the same effect more sharply: English
questions found the right article first with dense search alone and at 13th to 18th place when
fused. The [evaluation](evaluation.md#retrieval) measured the same effect on 60 questions: dense search put
an answering page of the other edition in the top 8 for 77% of them, dense + BM25 for 5%. Run
through the model, dense + BM25 answered slightly better on this corpus, whose documents exist
in both languages, which is why it is an option and not the default
([comparison](evaluation.md#comparing-two-settings)).

Tests and CI use a small deterministic fake embedder (`SANAD_EMBEDDING_MODEL=fake`), so they
never download the model.
