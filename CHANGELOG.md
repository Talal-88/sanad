# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-15

Phase 8: release. Fixes the extraction faults the evaluation found, measures their effect,
and adds a quick start to the README.

### Added

- A README quick start, from `git clone` to a cited answer and the web app, followed on a
  fresh clone; an architecture diagram; and two screenshots of the web app.
- The event stream of `POST /api/ask` can send `withdrawn`, which means the text streamed so
  far is not an answer (see Fixed).

### Changed

- The version 0.7.0 evaluation results moved to `eval/results/0.7.0/`; `eval/results/` holds
  the results of this version.

### Fixed

- Swapped letters in Arabic ligatures: a word drawn as one glyph ("الله") and a lam-alef glyph
  after a plain lam ("اللامركزية", "للابتكار", "للأراضي"). About 28 Arabic words changed, all
  corrections.
- Number pairs in Arabic tables are read in the order the table sets them, so the security
  rank reads "4/140" instead of "140/4". All 36 Arabic number pairs now match the English
  edition.
- Text the page paints over is left out: the old footers on Arabic pages 21 to 43, an older
  copy of the table on Arabic page 21, an old heading on Arabic page 8 that gave His Majesty
  Sultan Haitham bin Tarik an earlier title, and the Arabic paragraph hidden on English
  page 16. It is found only under opaque shapes with straight edges.
- A reply that wrote a sentence and then `NOT_FOUND` counted as an answer without a citation.
  A reply that ends with the marker now counts as not found: the CLI marks the streamed text
  withdrawn, and the web app clears it.

### Upgrading

- Run `sanad ingest` and `sanad index` again: the chunks have changed (116, from 117).
- Clients of `POST /api/ask` should clear the answer text when a `withdrawn` event arrives.

### Notes

- Measured against 0.7.0 on the development machine (CPU only), `qwen3:4b-instruct`, default
  settings: dense search still put an answering page in the top 8 for 95% of the 60
  answerable questions, and hit@1 went from 70% to 68%, one question whose old first hit was
  hidden text. 29 of 30 figure questions stated the expected figures, against 28; 9 of 10
  unanswerable questions got the not-found reply, against 10, because the model answered the
  question about the cost of the vision with the public spending target. The other counts
  were unchanged. The median answer took 126 s, against 90 s, with prompts of the same length;
  the cause was not measured.
- Arabic passages are still found less often than English ones, by the same margin as in
  0.7.0, so the fixed extraction errors do not explain it.

## [0.7.0] - 2026-12-15

Phase 7: evaluation.

### Added

- A question set, `eval/questions.yaml`: 70 questions, of which the documents answer 60
  (30 Arabic, 30 English; 30 ask for a figure from the indicator tables) and do not answer 10.
  Each answerable question lists its answering pages in both editions and the figures a
  correct answer states. `sanad eval questions` validates it against the ingested text.
- `sanad eval retrieval` measures hit@1, hit@5, hit@8 and MRR@10 for every combination of
  search methods, against either edition, the question's language and the other language.
- `sanad eval answers` asks every question through the model and checks citations, expected
  figures, not-found replies and answer language, and records time and prompt length. Results
  are written per question, so a run can be resumed with `--resume`.
- Results of the retrieval run and of two answer runs in `eval/results/`, and a hand check of
  twelve answers, sentence by sentence, in `eval/faithfulness.md`.

### Notes

- Measured on the development machine (CPU only), `qwen3:4b-instruct`, default settings:
  dense search put an answering page in the top 8 for 95% of the 60 answerable questions;
  56 of 60 answers cited a passage from an answering page; 28 of 30 figure questions stated
  the expected figures; all 10 unanswerable questions got the not-found reply; the median
  answer took 90 s.
- The defaults are unchanged. Dense + BM25 with five passages did slightly better on this
  question set, but cited the other-language edition in 1 answer against 40; see "Comparing
  two settings" in the README. No score separates answerable from unanswerable questions, so
  there is no score cut-off for not-found.
- The evaluation found extraction faults, now listed as known limitations: swapped lam-alef
  letters in Arabic, Arabic table ranks written in two orders, and a hidden Arabic paragraph
  on English page 16.

## [0.6.0] - 2026-12-14

Phase 6: polish.

### Added

- The indicator tables (24 pages, both documents) are rebuilt from the boxes drawn behind
  their headers and row names, and each row becomes one line that keeps the indicator with
  its values and column names, in reading order for Arabic and English.
- `sanad index` records a fingerprint of the chunks it indexed. `sanad search`, `sanad ask`
  and `sanad serve` warn when the ingested chunks have changed since, or when the index was
  built by an older version, and `sanad doctor` reports the state of the index.

### Changed

- Extracted lines keep their positions; text drawn twice is dropped, and a line with a wide
  gap is split in two.
- Heading paths now name the priority or section of every chunk. The body size is measured
  per page; multi-line headings are joined by position; a heading stored after its text is
  read first; headings repeated on many pages ("Performance Indicators") are labels; sibling
  headings set 2 pt apart are one level; title pages start a new part; running footers are
  found in the page margins; and labels and numbers inside figures are no longer taken for
  headings.

### Fixed

- Whole pages of text were dropped as if they were an index, because 11 pt text counted as
  heading-sized against a 9 pt body: in English the Royal Directives, the vision statement,
  parts of the address by His Majesty, the introduction and the closing chapter (pages 7, 8,
  11, 12, 14 and 44), and in Arabic pages 6 and 14.
- An answer gave 40% as the target for the non-oil share of GDP, a figure from another row
  of a table that was extracted column by column. Asked again, it gives no figure, and
  questions about table figures (non-oil share, public debt, Global Innovation Index) were
  answered with the right values.

### Upgrading

- Run `sanad ingest` and `sanad index` again: the chunks have changed.

### Notes

- Measured on both documents against 0.5.0: chunks on the priority pages that name their
  priority went from 9 of 39 to 37 of 37 (Arabic) and 32 of 56 to 42 of 42 (English), and
  page text found in no chunk from 873 to 71 characters (Arabic) and 6,385 to 18 (English).

## [0.5.0] - 2026-12-14

Phase 5: API and web UI.

### Added

- HTTP API (FastAPI). `GET /api/health` reports the index, the documents and whether Ollama
  has the model; `POST /api/ask` streams an answer as server-sent events (sources, thinking,
  text, then done or error); `GET /api/documents/{id}` serves the source PDFs. The models are
  loaded once, and one question is answered at a time.
- Web chat page (React, Vite, TypeScript) that shows the answer as the model writes it, right
  to left for Arabic. Each `[n]` is a button that opens the cited passage, with a link that
  opens the PDF at its page. The page shows progress while the model reads, warns about
  uncited or cut-off answers, shows a banner when Ollama is not ready, and offers Stop and
  Ask again.
- Stopping a question stops the model at once, even while it is still reading the prompt and
  has sent nothing back: the connection to Ollama is shut down.
- `sanad serve` (`--host`, `--port`), which runs the API and serves the built page, and the
  setting `SANAD_WEB_DIR`.
- A CI job that lints, type-checks, tests and builds the web app.

### Notes

- Measured in one session on a CPU with `qwen3:4b-instruct`: loading the models took 23.6 s
  and 25.4 s on two starts; an English question was done after 64.3 s (first words after
  43.9 s) and an Arabic one after 113.5 s (first words after 79.5 s); a second question sent
  during an answer was refused as busy in 5 ms. After a stop, Ollama takes some seconds to
  let go: a tiny request sent straight after took 17.4 s, against 2.2 to 2.6 s when idle.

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

[1.0.0]: https://github.com/Talal-88/sanad/releases/tag/v1.0.0
[0.7.0]: https://github.com/Talal-88/sanad/releases/tag/v0.7.0
[0.6.0]: https://github.com/Talal-88/sanad/releases/tag/v0.6.0
[0.5.0]: https://github.com/Talal-88/sanad/releases/tag/v0.5.0
[0.4.0]: https://github.com/Talal-88/sanad/releases/tag/v0.4.0
[0.3.1]: https://github.com/Talal-88/sanad/releases/tag/v0.3.1
[0.3.0]: https://github.com/Talal-88/sanad/releases/tag/v0.3.0
[0.2.0]: https://github.com/Talal-88/sanad/releases/tag/v0.2.0
[0.1.0]: https://github.com/Talal-88/sanad/releases/tag/v0.1.0
