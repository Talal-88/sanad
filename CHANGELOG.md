# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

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

[0.3.0]: https://github.com/Talal-88/sanad/releases/tag/v0.3.0
[0.2.0]: https://github.com/Talal-88/sanad/releases/tag/v0.2.0
[0.1.0]: https://github.com/Talal-88/sanad/releases/tag/v0.1.0
