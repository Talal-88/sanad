# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [0.4.0] - 2026-12-14

Phase 4: cross-lingual answering.

### Added

- Ollama client that streams replies, keeps a reasoning model's thinking apart from its answer,
  always sends the context size, and reports a stopped server or a missing model clearly. A
  scripted fake model keeps tests and CI free of Ollama.
- Grounded prompt: the question's language (Arabic or English) is detected from its letters,
  and the retrieved passages become numbered sources that the model must use alone, cite as
  `[n]`, and answer from in the question's language, or reply `NOT_FOUND`.
- Citation checks that rewrite markers in any common form (`[1, 3]`, `[2-4]`, Arabic-Indic
  digits) as `[1][3]` and drop numbers that point to no source, also while the answer streams.
- Answer pipeline that emits the sources, the model's thinking and the answer as events, and
  marks every answer as answered, uncited or not found.
- `sanad ask`, which streams the answer and then lists the cited sources with their document,
  pages and heading, and a line of timings and token counts.
- Settings `SANAD_LLM_CONTEXT`, `SANAD_LLM_MAX_TOKENS` and `SANAD_LLM_THINK`.

### Changed

- The default model is `qwen3:4b-instruct`. Ollama's `qwen3:4b` tag is now a reasoning-only
  build; on a real question it spent all 2,048 output tokens reasoning and wrote no answer
  after 392 s on a CPU.

### Notes

- Hand-checked on eight questions on a CPU: six Vision 2040 questions were answered in the
  question's language, each citing a passage from the other-language document; 23 of their
  27 sentences are fully supported by the passages they cite and none states anything absent
  from the passages; two questions the documents cannot answer got the not-found reply. An
  answer took 80 to 130 s. Figures taken from flattened tables can be wrong; see the README.

## [0.3.1] - 2026-12-13

### Changed

- The corpus is now Oman Vision 2040 only, in Arabic and English. The Omani Labour Law and the
  two NU handbooks are removed; university policies move to a separate project. Splitting
  legal texts by article is still supported for `kind: law` sources.

### Fixed

- OCR of cover and logo pages produced chunks of noise. Sources can list `skip_pages`, which
  are never extracted; the Vision documents skip their cover and partners' logo pages.

### Notes

- Re-measured locally on 8 CPU threads: 138 chunks, indexing took 166 s, a search takes about
  0.2 s. On six hand-picked Vision 2040 questions, dense search alone put a correct section
  first every time and found the matching section of the other-language document at ranks
  2 to 6; fusing in sparse and BM25 pushed that section out of the top 20.

## [0.3.0] - 2026-12-13

Phase 3: retrieval core.

### Added

- Embedder interface returning dense and sparse vectors, with BGE-M3 run through
  `transformers` (optional `embed` extra) and a deterministic fake embedder for tests and CI.
- Local Qdrant index under `data/index/`, rebuilt atomically and tagged with the embedder
  that built it.
- Dense and sparse vector search, BM25 keyword search over normalised tokens with light Arabic
  prefix stripping, and reciprocal rank fusion (k = 60).
- `sanad index` and `sanad search`, printing each result's citation, heading and the methods
  that found it. `--method` and `SANAD_SEARCH_METHODS` choose the search methods.

### Changed

- Chunk headings are embedded and indexed together with the chunk text.

### Notes

- Search uses dense vectors only by default. In eight hand-checked queries, fusing the lexical
  methods with equal weight pushed correct Arabic articles for English questions from first
  place to 13th-18th. This is a smoke test, not a benchmark; Phase 7 evaluates it properly.
- Measured locally on 8 CPU threads: indexing 477 chunks took 436 s, a search takes about
  0.2 s, and loading the model from cache took 30 s.

## [0.2.0] - 2026-12-13

Phase 2: corpus and ingestion.

### Added

- `sources.yaml` listing five official documents (Omani Labour Law RD 53/2023 in Arabic,
  Oman Vision 2040 in Arabic and English, two NU handbooks) with URLs and SHA-256 checksums.
- `sanad download`: fetches the documents into `data/raw/`, verifies they are PDFs and match
  their checksums, and skips files already present.
- Page-by-page PDF extraction with PyMuPDF, keeping font size and bold as heading hints.
- Repair of Arabic text from PDFs with broken font maps: reversed ligatures, unmapped hamza
  glyphs and out-of-order words are rebuilt from glyph positions.
- Tesseract OCR fallback (Arabic and English) for scanned pages, with skipped pages reported
  when Tesseract is not installed. `sanad doctor` now checks for Tesseract.
- Arabic normalisation for display and for keyword matching.
- Structure-aware chunking: laws by article with part and chapter headings, policies and
  strategy documents by heading. Running headers, page numbers and tables of contents are
  removed.
- `sanad ingest`: writes `data/processed/chunks.jsonl` and per-page text.

### Changed

- CI installs Tesseract so the OCR test runs.

## [0.1.0] - 2026-12-13

Phase 1: project setup.

### Added

- Python package with a `src/` layout, managed with uv.
- Development tooling: ruff (lint and format), mypy in strict mode, and pytest with coverage.
- Typed settings read from `SANAD_` environment variables or a `.env` file, with an
  `.env.example`.
- `sanad` command-line tool with `--version`, `config` and `doctor`. The `doctor` command checks
  that Ollama is reachable and that the configured model has been pulled.
- GitHub Actions CI running lint, format, type checks and tests on Python 3.11 and 3.12.

[0.4.0]: https://github.com/Talal-88/sanad/releases/tag/v0.4.0
[0.3.1]: https://github.com/Talal-88/sanad/releases/tag/v0.3.1
[0.3.0]: https://github.com/Talal-88/sanad/releases/tag/v0.3.0
[0.2.0]: https://github.com/Talal-88/sanad/releases/tag/v0.2.0
[0.1.0]: https://github.com/Talal-88/sanad/releases/tag/v0.1.0
