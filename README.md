# Sanad (سند)

[![CI](https://github.com/Talal-88/sanad/actions/workflows/ci.yml/badge.svg)](https://github.com/Talal-88/sanad/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Cross-lingual question answering over Oman Vision 2040, with exact citations.

Ask a question in Arabic or English. Sanad finds the relevant passages in the official Oman
Vision 2040 document, published in Arabic and in English, and answers in your language. Every
claim cites the document, section and page it came from.

> Status: early development. See the roadmap below.

## The problem

Oman Vision 2040 sets the country's national priorities, goals and targets, and is the reference
point for government plans, investment and policy. Its documents are long, and the Arabic and
English versions differ in detail and in how they are organised. Students, researchers, business
owners and expats who want a specific answer, such as the target for a sector or the priority
behind a programme, have to read through both.

## The approach

An English question has to find the right passage in the Arabic document, and the reverse.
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

The documents Sanad indexes are listed in [sources.yaml](sources.yaml): the Oman Vision 2040
document in Arabic and in English, as published by the Oman Vision 2040 Implementation
Follow-up Unit.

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
2. **Arabic repair.** Some Arabic PDFs use fonts with broken character maps: ligatures come
   out in the wrong order ("املادة" for "المادة"), hamza glyphs come out as `�`, and words are
   drawn out of order. `sanad.pdf_arabic` rebuilds the text from glyph positions; it repairs
   this damage in the Arabic Vision 2040 document.
3. **OCR fallback.** Pages that are only a scanned image go through Tesseract (Arabic and
   English) when it is installed, and are reported as skipped when it is not.
4. **Normalisation.** Presentation forms, tatweel and invisible marks are cleaned for display;
   a stronger form (no diacritics, unified alef/yaa/taa marbuta, Western digits) is used only
   for keyword matching.
5. **Chunking.** Documents are split by heading, found from font size and numbering, and each
   chunk keeps its heading path ("أولوياتنا الوطنية › التنويع الاقتصادي والاستدامة المالية").
   Running headers, page numbers and tables of contents are removed. Every chunk records its
   document, heading and page range, which is what citations use. (Splitting legal texts by
   article is also supported, for `kind: law` sources.)

To enable OCR on Windows, install Tesseract, then check it with `uv run sanad doctor`:

```powershell
winget install --id UB-Mannheim.TesseractOCR
```

### Known limitations

- Where a PDF draws a glyph with no character mapping at all, the letter cannot be recovered.
- Some policy headings keep a sibling heading in their path, for example a Vision 2040
  section under "الرفاه والحماية الاجتماعيَّة › التنويع الاقتصادي والاستدامة المالية".
- The cover pages and the partners' logo pages (pages 7 and 48 in Arabic, 6 and 49 in English)
  are scanned artwork that OCR turns into noise, so they are listed as `skip_pages` in
  `sources.yaml` and left out. This also drops the short acknowledgements paragraph on English
  page 49.
- Heading paths in the English document are not always right: many sections sit under
  "Performance Indicators", and some indicator values ("Value: 64.4") are taken as headings.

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
uv run sanad search "What are the goals for the health sector?"
```

Each result shows its citation (document and pages), its heading, and which search methods
found it.

On the development machine (8 CPU threads, no GPU), indexing the 138 chunks took 166 s and a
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
fused. These are smoke tests, not a benchmark; the evaluation phase measures this properly.

Tests and CI use a small deterministic fake embedder (`SANAD_EMBEDDING_MODEL=fake`), so they
never download the model.

## Answering

Answers are written by a small language model that runs locally in
[Ollama](https://ollama.com), so questions and documents never leave the machine. Install
Ollama, then pull the default model (about 2.5 GB):

```powershell
ollama pull qwen3:4b
```

Ask in Arabic or English:

```powershell
uv run sanad ask "What are the goals for the health sector?"
```

```powershell
uv run sanad ask "ما أولويات قطاع التعليم؟"
```

The answer is printed as it is written, in the language of the question, with numbered
citations such as `[2]`. The cited sources follow, each with its document, pages and heading.
`--show-thinking` prints the model's reasoning as it goes, `--model qwen3:1.7b` tries another
model, and `-k` sets how many passages the model sees.

### How answering works

1. **Retrieval.** The question is searched as in `sanad search`, and the top passages
   (`SANAD_TOP_K`, 8 by default) become numbered sources.
2. **Prompt.** The model sees each source's heading and text, numbered `[1]` to `[n]` in rank
   order, up to 12,000 characters. It is told to use only the sources, cite each sentence by
   number, answer in the question's language, and reply `NOT_FOUND` if the sources do not
   answer. Page numbers stay out of the prompt: the model cites numbers and Sanad turns them
   into exact citations.
3. **Generation.** `qwen3:4b` reasons before it answers. Ollama returns the reasoning apart
   from the answer, so only the answer is shown. The context window is set explicitly
   (`SANAD_LLM_CONTEXT`, 8,192 tokens), because Ollama silently cuts a prompt that does not fit.
4. **Citation check.** Citation markers are rewritten in one form (`[1][3]`, also from Arabic
   digits or `[1-3]`), and numbers that point to no source are removed, while the answer
   streams. Each answer is marked *answered* (cites at least one source), *uncited* (cites
   none; the CLI warns) or *not found* (the model replied `NOT_FOUND`, or nothing was
   retrieved), which prints a plain message in the question's language instead.

Tests and CI use a scripted fake model, so they never need Ollama.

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
