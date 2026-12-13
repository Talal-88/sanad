# Sanad (سند)

[![CI](https://github.com/Talal-88/sanad/actions/workflows/ci.yml/badge.svg)](https://github.com/Talal-88/sanad/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Cross-lingual question answering over Omani public documents, with exact citations.

Ask a question in Arabic or English. Sanad finds the relevant passages in official documents,
such as the Omani Labour Law, Oman Vision 2040 and university policies, and answers in your
language. Every claim cites the document, article and page it came from.

> Status: early development. See the roadmap below.

## The problem

Much official Omani material is long, mostly in Arabic, and hard to search by keyword. Students,
job seekers, business owners and expats who don't read Arabic well often can't find the answer
inside it.

## The approach

An English question has to find the right passage in an Arabic document, and the reverse.
Keyword search can't do this, because the words share no letters. Sanad uses a multilingual
embedding model (BGE-M3) that places Arabic and English text in the same meaning space, combines
it with keyword search, and has a small local language model write a cited answer.

## Development

Requirements: Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
```

```powershell
uv run ruff check .
```

```powershell
uv run ruff format --check .
```

```powershell
uv run mypy
```

```powershell
uv run pytest
```

GitHub Actions runs the same checks on Python 3.11 and 3.12 for every pull request and every
push to `main`.

## Usage

```powershell
uv run sanad --version
```

Show the active settings:

```powershell
uv run sanad config
```

Check that Ollama is running and the configured model has been pulled:

```powershell
uv run sanad doctor
```

## Documents

The documents Sanad indexes are listed in [sources.yaml](sources.yaml): the Omani Labour Law
(Royal Decree 53/2023, Arabic), the Oman Vision 2040 document (Arabic and English) and two
National University of Science and Technology handbooks (English).

The PDFs are not stored in this repository. Download them from their official publishers into
`data/raw/`; each file is checked against the SHA-256 recorded in `sources.yaml`:

```powershell
uv run sanad download
```

The documents belong to their publishers. Sanad indexes them locally to search and quote short
passages with citations; check each publisher's terms before redistributing them.

Then extract and chunk them:

```powershell
uv run sanad ingest
```

This writes `data/processed/chunks.jsonl` (one cited chunk per line) and the cleaned text of
every page under `data/processed/pages/`.

### How ingestion works

1. **Extraction** (PyMuPDF) reads each page with the position of every character.
2. **Arabic repair.** The Official Gazette PDF uses fonts with broken character maps: ligatures
   come out in the wrong order ("املادة" for "المادة"), hamza glyphs come out as `�`, and words
   are drawn out of order. `sanad.pdf_arabic` rebuilds the text from glyph positions. The same
   repair also fixed damage in the Arabic Vision 2040 document.
3. **OCR fallback.** Pages that are only a scanned image go through Tesseract (Arabic and
   English) when it is installed, and are reported as skipped when it is not.
4. **Normalisation.** Presentation forms, tatweel and invisible marks are cleaned for display;
   a stronger form (no diacritics, unified alef/yaa/taa marbuta, Western digits) is used only
   for keyword matching.
5. **Chunking.** Laws are split by article ("المادة ( 38 )"), and keep their part and chapter
   as a heading. Policies and strategy documents are split by heading, found from font size and
   numbering. Running headers, page numbers and tables of contents are removed. Every chunk
   records its document, article or heading, and page range, which is what citations use.

To enable OCR on Windows, install Tesseract, then check it with `uv run sanad doctor`:

```powershell
winget install --id UB-Mannheim.TesseractOCR
```

### Known limitations

- The Labour Law copy is the original text published in July 2023. Later amendments are not
  included.
- Where the Gazette PDF draws a glyph with no character mapping at all, the letter cannot be
  recovered (for example "الاطلاع" extracts as "لاطلاع").
- Some policy headings keep a sibling heading in their path, for example a Vision 2040
  section under "الرفاه والحماية الاجتماعيَّة › التنويع الاقتصادي والاستدامة المالية".
- The NU College of Engineering handbook is marked "Final Draft" by its publisher. A few of its
  pages, and the cover pages of the Vision documents, are scanned images that need OCR.

## Search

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
uv run sanad search "notice period before ending an employment contract"
```

Each result shows its citation (document, article, pages), its heading, and which search
methods found it.

On the development machine (8 CPU threads, no GPU), indexing the 477 chunks took 436 s and a
search takes about 0.2 s once the model is loaded. Loading the model from the local cache
took 30 s.

### How retrieval works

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
   uv run sanad search "attendance policy" --method dense --method bm25
   ```

4. **Fusion.** When several methods run, their rankings are combined with reciprocal rank
   fusion (RRF, k = 60): each method gives a chunk `1 / (60 + rank)`, and the sums decide the
   order.

**Why dense only by default.** Sparse and BM25 match tokens, so they cannot match an English
question to an Arabic article. Instead they return English passages that share words like
"leave" or "days". In a small check of eight hand-picked queries, fusing all three methods with
equal weight pushed the correct Labour Law article for each English question from first place
(dense alone) to between 13th and 18th. Dense search alone ranked a correct passage first for 7
of the 8 queries. Eight queries is a smoke test, not a benchmark; the evaluation phase measures
this properly.

Tests and CI use a small deterministic fake embedder (`SANAD_EMBEDDING_MODEL=fake`), so they
never download the model.

## Configuration

Settings come from environment variables prefixed `SANAD_`, or from a `.env` file in the
project root. Copy the example to start:

```powershell
Copy-Item .env.example .env
```

See [.env.example](.env.example) for every setting and its default.

## Roadmap

1. Setup
2. Corpus and ingestion
3. Retrieval core
4. Cross-lingual answering
5. API and web UI
6. Polish
7. Evaluation
8. Release

## License

[MIT](LICENSE)
