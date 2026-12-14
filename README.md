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
embedding model (BGE-M3) that places Arabic and English text in the same meaning space, and a
small language model, run locally, writes an answer that cites the passages it used.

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

The web app in `web/` (React, Vite and TypeScript) needs Node.js 24:

```powershell
npm ci --prefix web
```

```powershell
npm run --prefix web lint
```

```powershell
npm run --prefix web format:check
```

```powershell
npm run --prefix web typecheck
```

```powershell
npm test --prefix web
```

GitHub Actions runs the same checks for every pull request and every push to `main`: the
Python checks on Python 3.11 and 3.12, and the web checks plus a production build.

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
Ollama, then pull the default model, `qwen3:4b-instruct` (about 2.5 GB):

```powershell
ollama pull qwen3:4b-instruct
```

Ask in Arabic or English:

```powershell
uv run sanad ask "What are the goals for the health sector?"
```

```powershell
uv run sanad ask "ما أولويات قطاع التعليم؟"
```

The answer is printed as it is written, in the language of the question, with numbered
citations such as `[2]`. The cited sources follow, each with its document, pages and the end of its heading.
`--model qwen3:1.7b` tries another model, `-k` sets how many passages the model sees, and
`--show-thinking` prints the reasoning of models that reason before answering.

### How answering works

1. **Retrieval.** The question is searched as in `sanad search`, and the top passages
   (`SANAD_TOP_K`, 8 by default) become numbered sources.
2. **Prompt.** The model sees each source's text and the last two levels of its heading,
   numbered `[1]` to `[n]` in rank order, up to 12,000 characters. It is told to use only the sources, cite each sentence by
   number, answer in the question's language, and reply `NOT_FOUND` if the sources do not
   answer. Page numbers stay out of the prompt: the model cites numbers and Sanad turns them
   into exact citations.
3. **Generation.** The model streams its answer through Ollama. The context window is set
   explicitly (`SANAD_LLM_CONTEXT`, 8,192 tokens), because Ollama silently cuts a prompt that
   does not fit. Reasoning models also work: Ollama returns their reasoning apart from the
   answer, and only the answer is shown.
4. **Citation check.** Citation markers are rewritten in one form (`[1][3]`, also from Arabic
   digits or `[1-3]`), and numbers that point to no source are removed, while the answer
   streams. Each answer is marked *answered* (cites at least one source), *uncited* (cites
   none; the CLI warns) or *not found* (the model replied `NOT_FOUND`, or nothing was
   retrieved), which prints a plain message in the question's language instead.

Tests and CI use a scripted fake model, so they never need Ollama.

### Measured

A hand-checked smoke test on the development machine (CPU only) with `qwen3:4b-instruct` and
the default settings: six questions about Vision 2040 priorities (health, education, economic
diversification, the labour market, the environment, and governance; three asked in English and
three in Arabic) and two questions the documents cannot answer.

- All six were answered in the language of the question, and every answer cited at least one
  passage from the document in the other language.
- Each of the 27 sentences in those answers was checked against the passages it cites. 23 are
  fully supported by them. 4 also draw on another passage the model was shown but did not cite
  for that sentence. No sentence stated anything that is not in the passages.
- Both questions the documents cannot answer ("Who won the 2022 FIFA World Cup?", and an
  Arabic question about the capital of Japan) got the not-found reply.
- Two of the three Arabic answers have a language slip: one misspelled word, and one
  grammatical agreement error.
- An answer took 80 to 130 s, and 57 and 72 s for the two not found. Most of that is the model
  reading the prompt (1,853 to 3,706 tokens, at 36 to 41 tokens per second); writing the answer
  (126 to 235 tokens) took 21 to 35 s. Retrieval took about 0.3 s. Starting `sanad ask` also
  loads the embedding model, which took 30 to 60 s.

The planned default was `qwen3:4b`, but Ollama's `qwen3:4b` tag is now Qwen3-4B-Thinking-2507,
which always reasons before it answers. On the health question it read the prompt in 54 s, spent
all 2,048 output tokens reasoning (328 s), and wrote no answer. `qwen3:4b-instruct` is the same
model without the reasoning step. Showing only the last two heading levels of each source cut
that question's prompt from 2,088 to 1,853 tokens.

One more question, asked through `sanad ask` to try the command end to end (2 min 5 s, model
loading included), exposed a wrong figure. Asked about the private sector, the model gave 40%
as the target for the non-oil share of GDP. 40% is the 2040 target for Omanis' share of new
private-sector jobs; the documents give 91.6% for the non-oil share (English p. 31). The cited
passage is a table whose labels and values were extracted as two separate lists.

Eight questions are a smoke test, not an evaluation; the evaluation phase measures answer
quality on a larger question set.

### Limitations

- An answer takes one and a half to two minutes on a CPU, most of it spent reading the prompt.
  Fewer passages (`-k`) shorten it. The API in the next phase keeps both models loaded, so the
  embedding model's start-up cost is paid once.
- Figures from tables are not reliable. Text extraction flattens a table into its labels
  followed by its values, so which number belongs to which label is lost, and the model can
  pair them wrongly (see above). Keeping table rows together is planned for the polish phase.
- A sentence sometimes cites one of two passages that support it, or a weaker one.
- The 4B model makes occasional spelling and grammar mistakes in Arabic.
- Whether the documents answer a question is the model's decision; there is no retrieval-score
  threshold. A question they cannot answer still costs a full prompt read.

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
