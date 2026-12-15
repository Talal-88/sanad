# Sanad (سند)

[![CI](https://github.com/Talal-88/sanad/actions/workflows/ci.yml/badge.svg)](https://github.com/Talal-88/sanad/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Cross-lingual question answering over Oman Vision 2040, with exact citations.

Ask a question in Arabic or English. Sanad finds the relevant passages in the official Oman
Vision 2040 document, published in Arabic and in English, and answers in your language. Every
claim cites the document, section and page it came from.

![An Arabic question about the public debt target, answered in Arabic in the web app. The answer cites passage 1, the English table row, and passage 4, the Arabic page; passage 1 is open.](docs/images/web-arabic-question.png)

*An Arabic question from the evaluation set, answered in Arabic in 74 s on a laptop CPU. It
cites the row of the English table [1] and the same page of the Arabic edition [4]; the
English passage is open.*

> Status: search, cited answers and the web app work end to end on a laptop without a GPU.
> Retrieval and answers are measured on a written set of 70 questions; see
> [Evaluation](#evaluation) for the results and their limits.

## Quick start

On Windows with PowerShell. You need Python 3.11 or later, [uv](https://docs.astral.sh/uv/),
[Ollama](https://ollama.com) and, for the web app, Node.js 24. The two models take about 5 GB
of disk: 2.3 GB for BGE-M3, which `sanad index` downloads on first use, and 2.5 GB for
`qwen3:4b-instruct`. Everything runs on the CPU.

```powershell
git clone https://github.com/Talal-88/sanad.git
```

```powershell
cd sanad
```

The `embed` extra installs the libraries that run BGE-M3 (PyTorch and Transformers):

```powershell
uv sync --extra embed
```

```powershell
ollama pull qwen3:4b-instruct
```

Download the two PDFs from their publisher, extract and chunk them, and build the search
index:

```powershell
uv run sanad download
```

```powershell
uv run sanad ingest
```

```powershell
uv run sanad index
```

Check that everything is in place, then ask:

```powershell
uv run sanad doctor
```

`doctor` also checks Tesseract, which only scanned pages need. Every page Sanad keeps from these
two documents has a text layer, so a Tesseract warning does not matter here.

```powershell
uv run sanad ask "What is the 2040 target for the non-oil sector's share of GDP?"
```

On the development machine (a laptop CPU, no GPU) an answer takes about a minute and a half,
most of it the model reading the passages. For the web app:

```powershell
npm ci --prefix web
```

```powershell
npm run --prefix web build
```

```powershell
uv run sanad serve
```

Then open <http://127.0.0.1:8000>.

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

```mermaid
flowchart LR
  subgraph ingest["Ingestion, once"]
    pdf["Vision 2040 PDFs<br/>Arabic and English"] --> extract["Extraction<br/>tables, Arabic repair,<br/>hidden text, OCR"]
    extract --> chunks["Chunks<br/>heading path, pages"]
    chunks --> embed["BGE-M3<br/>dense and sparse vectors"]
    embed --> qdrant[("Qdrant<br/>embedded")]
    chunks --> bm25[("BM25")]
  end
  subgraph answer["Answering, per question"]
    question["Question<br/>Arabic or English"] --> search["Search<br/>dense by default,<br/>RRF to fuse methods"]
    qdrant --> search
    bm25 -.-> search
    search --> prompt["Top 8 passages,<br/>numbered"]
    prompt --> llm["qwen3:4b-instruct<br/>through Ollama"]
    llm --> check["Citation check"]
  end
  check --> cli["CLI<br/>sanad ask"]
  check --> api["FastAPI<br/>server-sent events"] --> web["React web app"]
```

Every step runs on your machine. The dotted line is a search method that is off by default:
keyword search (sparse vectors or BM25) can be fused in with `SANAD_SEARCH_METHODS`, and the
[evaluation](#comparing-two-settings) shows what that trades.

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

Check that Ollama is running, that the configured model has been pulled, and that the search
index holds the chunks last ingested:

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

1. **Extraction** (PyMuPDF) reads each page with the position of every character, and every
   line keeps its position on the page. Text drawn twice in the same place (a shadow effect)
   is read once, and a line is split where four font sizes of empty space separate its
   characters, which happens when a PDF stores two table cells on the same baseline.
   Text that the page paints over is left out (`sanad.hidden`): a span counts as hidden when
   an opaque shape with straight edges, drawn after it, covers it, and so does every clip in
   force. This removes an Arabic paragraph under the panel of English page 16, an old heading
   under a white box on Arabic page 8 (it gave the author an earlier title), old footers on
   13 Arabic pages, and an older copy of the table drawn under Arabic page 21. A shape with
   curves, or in a group that fades or blends it, is taken to hide nothing.
2. **Tables.** The 24 indicator tables (Arabic and English pages 21 to 43) store their text
   column by column: every indicator name, then every baseline value, then every target.
   `sanad.tables` finds them from the boxes drawn behind their column headers and indicator
   names, and rewrites each row as one line that keeps every value with its indicator and its
   column: "Oil/Non-Oil Share of GDP | Baseline Values: Oil: 39% Non-Oil: 61% (2017) |
   2030 Target: 16.1% 83.9% | 2040 Target: 8.4% 91.6%". Text set across several columns
   names all of them ("2030 Target, 2040 Target: Does not Exceed 60%"). On both documents it
   finds exactly these 24 tables, with all 136 rows, and nothing else; the diagram of the
   national priorities, also boxes in rows and columns, is told apart because its boxes are
   about as tall as they are wide, where table cells are at least 2.5 times wider than tall.
3. **Arabic repair.** Some Arabic PDFs use fonts with broken character maps: ligatures come
   out in the wrong order ("املادة" for "المادة"), hamza glyphs come out as `�`, and words are
   drawn out of order. `sanad.pdf_arabic` rebuilds the text from glyph positions; it repairs
   this damage in the Arabic Vision 2040 document, including a lam-alef glyph after a plain
   lam ("اللامركزية"), the single glyph for "الله", and number pairs that the tables set right
   to left ("4/140", which reads "140/4" on the page).
4. **OCR fallback.** Pages that are only a scanned image go through Tesseract (Arabic and
   English) when it is installed, and are reported as skipped when it is not.
5. **Normalisation.** Presentation forms, tatweel and invisible marks are cleaned for display;
   a stronger form (no diacritics, unified alef/yaa/taa marbuta, Western digits) is used only
   for keyword matching.
6. **Chunking.** Documents are split by heading, and each chunk keeps its heading path
   ("أولوياتنا الوطنية وتوجهاتنا الاستراتيجية › الصحة نظام صحي رائد بمعايير عالمية ›
   مؤشرات الأداء"). Every chunk records its document, heading and page range, which is what
   citations use. Headings are found from font size and numbering, and nest by size. The
   Vision documents are designed pages rather than reports, so `sanad.chunk` also:
   - measures the body size of each page, because whole English pages are set in 11 pt where
     most text is 9 pt;
   - joins the lines of a heading set over several lines by their position, since the PDF
     may store other text between them;
   - reads a heading stored after the text under it ("مقدمة") before that text, and reads
     large labels drawn under all the text that follows them, such as the steps of a diagram,
     as text;
   - does not take a number that finishes a phrase in a figure ("Value > 51.98 / or Top /
     20 Countries") for a numbered heading;
   - treats a heading repeated on three or more pages ("Performance Indicators",
     "Objectives") as a label that never holds other headings;
   - counts sizes within 2 pt as one level, because sibling Arabic priorities are set at 22,
     24 and 26 pt;
   - joins the lines of a title page ("أولوياتنا الوطنية / وتوجهاتنا الاستراتيجية", set at 34 and
     26 pt) into one heading that starts a new part.

   Running headers and footers are removed, including a footer that repeats in the page
   margins with its page number set into it, and so are page numbers and tables of contents.
   (Splitting legal texts by article is also supported, for `kind: law` sources.)

To enable OCR on Windows, install Tesseract, then check it with `uv run sanad doctor`:

```powershell
winget install --id UB-Mannheim.TesseractOCR
```

### Known limitations

- Where a PDF draws a glyph with no character mapping at all, the letter cannot be recovered.
- Only tables drawn with a box behind each header and each row name are rebuilt. Figures in
  infographics, such as the Arabic overview on pages 10 and 11, still come out as separate
  labels and numbers.
- A few Arabic table cells are stored oddly in the PDF itself. On Arabic page 31 the 2030
  deficit target holds the digits 1 and 7 at the same position, and comes out as "%7-1 عجز"
  where the English page has "-7% Deficit". The 2040 target next to it comes out as
  "%.5 -1 عجز" for "-1.5% Deficit".
- The cover pages and the partners' logo pages (pages 7 and 48 in Arabic, 6 and 49 in English)
  are scanned artwork that OCR turns into noise, so they are listed as `skip_pages` in
  `sources.yaml` and left out. This also drops the short acknowledgements paragraph on English
  page 49.
- The title of the national priorities diagram (Arabic page 17) is stored after the diagram,
  so it heads nothing.
- Nothing in the layout closes the chapter of priorities, so in Arabic the closing chapter
  ("نتقدم بثقة") and the mapping to the Sustainable Development Goals sit under it.
- A priority's heading joins its name and its strategic direction, as the page sets them
  together, so the last two levels of a path average 135 characters.
- Hidden text is found only under shapes with straight edges. The old page number "12" on
  Arabic page 21 sits under a curved shape and is still read.

#### Measured

Heading paths were checked against the documents' structure by a script, on the chunks of
version 0.5.0 and of this version (same PDFs, same settings). A priority chunk "names its
priority" when its path holds that priority's name and no other. The page text grew between
the two versions because table rows now name their columns.

| | Arabic, 0.5.0 | Arabic, now | English, 0.5.0 | English, now |
|---|---|---|---|---|
| Chunks on the priority pages (20 to 43) that name their priority | 9 of 39 | 37 of 37 | 32 of 56 | 42 of 42 |
| Chunks of the introduction, conclusion and SDG pages that name their section | 6 of 8 | 10 of 10 | 4 of 19 | 11 of 11 |
| Chunks that contain the running footer | 25 | 0 | 1 | 0 |
| Characters of page text found in no chunk | 873 of 53,019 | 71 of 57,108 | 6,385 of 66,311 | 18 of 68,046 |
| Chunks | 53 | 54 | 85 | 63 |

The lost text was the largest fault. Version 0.5.0 dropped pages as if they were an index (an
index page is mostly heading-sized lines, and 11 pt text counted as heading-sized against a
9 pt body): English pages 7, 8, 11, 12, 14 and 44, which hold the Royal Directives, the first
page of the address by His Majesty, the vision statement, two pages of the introduction and
the first page of the closing chapter, and Arabic pages 6 and 14. What is still lost is heading
lines with no text under them, such as "Our Vision" on English page 10. Every English path
started with "Vision Document", the cover title, which is also the running footer; it is now
recognised as the document's name.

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

The index keeps the chunks it was built from. Run `sanad index` again after every
`sanad ingest`, and after upgrading Sanad, since a new version may read or split the documents
differently; version 0.6 does. `sanad index` records a fingerprint of the chunks, and
`sanad search`, `sanad ask`, `sanad serve` and `sanad doctor` warn when it no longer matches
the ingested chunks, or when an index built by an older version has none.

On the development machine (8 CPU threads, no GPU), indexing the 116 chunks of version 1.0 took
106 and 109 s in two runs (the 117 chunks of version 0.6 took 141 to 165 s), and a search takes
about 0.2 s once the model is loaded. Loading the model from the local cache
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
fused. The [evaluation](#retrieval) measured the same effect on 60 questions: dense search put
an answering page of the other edition in the top 8 for 77% of them, dense + BM25 for 5%. Run
through the model, dense + BM25 answered slightly better on this corpus, whose documents exist
in both languages, which is why it is an option and not the default
([comparison](#comparing-two-settings)).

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
   none; the CLI warns) or *not found* (the model's reply starts or ends with `NOT_FOUND`, or
   nothing was retrieved), which prints a plain message in the question's language instead.
   The marker itself is never shown. A reply that ends with it has already streamed its first
   part, so the CLI marks that part withdrawn and the web app clears it.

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

#### Re-checked in version 0.6

After tables were read row by row and the documents re-ingested and re-indexed, that question
and three that need a figure from an indicator table were asked again through `sanad ask`, with
the same model and settings. Each answer was checked by hand against the table rows.

| Question | Answer | Table row |
|---|---|---|
| What does Vision 2040 say about the role of the private sector? | No figure (see below) | Gives none: "New Indicator, under development" (English p. 35) |
| What is the 2040 target for the non-oil share of GDP? | 91.6% | Right (English p. 31) |
| ما المستهدف لنسبة إجمالي الدين العام إلى الناتج المحلي الإجمالي؟ | لا يتجاوز 60% in 2030 and 2040 | Right (both p. 31) |
| What is Oman's baseline in the Global Innovation Index, and what is the 2040 target? | 32.8 (out of 100); above 51.98 or top 20 | Right (both p. 21) |

For each question a search with the same settings put the passage holding the right table row
first among the eight passages shown to the model, or second for the Arabic debt question. The
answers were asked before a last change to headings, which moved only the introduction pages
(English 10 and 11, Arabic 13 to 17); the searches were run again after it, with the same
ranks.

The private-sector answer no longer gives a wrong figure, but it is not fully supported. Of its
four sentences, two are supported by the passages they cite. The other two say the private
sector is key to "an enabling environment and effective policies", "creating employment" and
"social well-being", which the cited passages do not say. The model was shown a table row with
the Omanis' share of new private-sector jobs (11.6% in 2016), and did not use it.

An answer took 95 to 137 s end to end, model loading included; the model took 65 to 105 s.
Prompts are longer than before (3,011 to 4,664 tokens), because a table row now carries its
column names.

Twelve questions are a smoke test, not an evaluation; the [evaluation](#answers) measures
answers on 70 questions.

### Limitations

- An answer takes one and a half to two minutes on a CPU, most of it spent reading the prompt.
  Fewer passages (`-k`) shorten it. `sanad serve` (below) keeps both models loaded, so the
  embedding model's start-up cost is paid once.
- Figures from infographics are not reliable: their labels and numbers are extracted as
  separate lists, so the model can pair them wrongly (see above). The indicator tables are
  read row by row since version 0.6 (see How ingestion works).
- A sentence sometimes cites one of two passages that support it, or a weaker one.
- A broad question can get general statements that the cited passages do not make (two of the
  four sentences of the private-sector answer above).
- The 4B model makes occasional spelling and grammar mistakes in Arabic.
- Whether the documents answer a question is the model's decision; there is no retrieval-score
  threshold, because none separates the questions in the [evaluation](#retrieval). A question
  they cannot answer still costs a full prompt read.

## Web app

`sanad serve` runs a chat page and its API on your machine. Build the page once (it needs
Node.js 24), then start the server:

```powershell
npm ci --prefix web
```

```powershell
npm run --prefix web build
```

```powershell
uv run sanad serve
```

Open <http://127.0.0.1:8000> and ask in Arabic or English. The answer appears as the model
writes it, right to left for an Arabic question. Each citation is a button that opens the
passage it cites, with a link that opens the PDF at that page. `--port` changes the port.

![An English question about technology in healthcare, answered in English. The answer cites passage 1 from the English edition and passage 3 from the Arabic edition; the Arabic passage is open and reads right to left.](docs/images/web-english-question.png)

*An English question answered from both editions, with the cited Arabic passage open. The
short lines at the end of the passage are the labels of an infographic on that page.*

To work on the page, keep `sanad serve` running and start Vite's dev server beside it. It
reloads the page on every change and passes `/api` requests on to `sanad serve`:

```powershell
npm run --prefix web dev
```

Then open <http://localhost:5173>.

### How the web app works

- The server loads BGE-M3, the index and the Ollama client once, at start-up. It answers one
  question at a time, because on a CPU two answers at once would both be slow; a question
  sent while another is being answered gets a "busy" reply.
- `POST /api/ask` streams server-sent events: `sources` as soon as retrieval is done, then
  `thinking` and `text` pieces as the model writes them, then `done` with the cited sources
  and timings, or an `error`. `withdrawn` clears the text sent so far, when the model ends
  its reply by saying the sources do not answer; the not-found message follows. The
  browser's `EventSource` can only send GET requests, so the page reads the stream from
  `fetch` and parses the events itself.
- Stop closes the request. Ollama sends nothing while it reads the prompt, which can take
  more than a minute, so the server does not wait for the model's next words: it shuts down
  its connection to Ollama, which makes Ollama stop, and frees the slot at once.
- `GET /api/documents/{id}` serves the source PDFs. Citation links add `#page=N`, which the
  browser's PDF viewer uses to open the right page.
- `GET /api/health` reports the index, the documents and whether Ollama has the model, and
  the page shows a banner when it does not.

### Measured

One session on the CPU-only machine used above (16 GB RAM, `qwen3:4b-instruct`, default
settings), timed by a script that called the API and by the page itself:

| Step | Result |
|---|---|
| Start-up: loading BGE-M3 and the index | 23.6 s and 25.4 s (two starts) |
| English question on the health sector | passages after 0.5 s, first words after 43.9 s, done after 64.3 s (prompt 1,853 tokens, answer 185) |
| Arabic question on education and research | passages after 0.2 s, first words after 79.5 s, done after 113.5 s (prompt 3,855 tokens, answer 216) |
| In the page: Arabic question on the labour market | done after 87 s |
| In the page: English question asked again right after Stop | done after 56 s |
| A second question while one is being answered | refused as busy in 5 ms |
| Stop while Ollama reads the prompt | the server's read ended 1 ms after the socket was shut down |

Ollama does not stop instantly once the connection has gone. In one test a tiny request sent
straight after a stop took 17.4 s, against 2.2 s and 2.6 s when Ollama was idle. Ollama seems
to finish the part of the prompt it is reading before it notices.

### Limitations of the web app

- There is no login and no HTTPS. The server is for one person on one machine and listens on
  127.0.0.1 unless told otherwise.
- Only one question is answered at a time.
- After a stop, Ollama can take some seconds to let go (see above), so a question asked
  straight away may start a little late.
- Opening the PDF at the cited page relies on the browser's PDF viewer supporting `#page=`.

## Evaluation

Retrieval and answers are measured on a written question set,
[eval/questions.yaml](eval/questions.yaml).

### The question set

- **70 questions.** The documents answer 60 of them, 30 asked in Arabic and 30 in English,
  and do not answer the other 10.
- **30 ask for a figure** from the performance-indicator tables, such as a 2040 target or a
  baseline value. The other 30 are answered by the text: the Royal Directives, how the vision
  was prepared, the strategic directions of the priorities, the closing chapter.
- **Answering pages in both documents.** The two documents are the Arabic and English editions
  of one text, so each answer is in both, and a question asked in English can be answered from
  the English page or from the Arabic one. A passage counts as relevant when it comes from an
  answering page.
- **Expected figures.** A figure question lists the numbers a correct answer states, and an
  answer passes when it writes each of them, in either script (`91.6` or `٩١٫٦`). A list of
  alternatives covers a target stated in two ways: the table gives 91.6% for the non-oil share
  of GDP, and the infographic on page 10 says "more than 90%".
- **Questions the documents do not answer.** Two are off topic (the 2022 World Cup, the capital
  of Japan). Eight ask about something close to what the documents cover that they do not
  state: a target for the unemployment rate, the number of tourists, the population in 2040,
  the cost of the vision, who heads its follow-up unit, VAT, a national railway, and the
  number of public universities.

Check the set against the ingested text:

```powershell
uv run sanad eval questions
```

It reports any answering page that no chunk covers, and any expected figure missing from the
extracted text of its pages. On the current documents it reports one: the 2040 target for the
current account deficit (-1.5%) is extracted as "%.5 -1" on Arabic page 31, so only the
English page states it.

**How the questions were written, and the bias that brings.** The developer wrote them after
reading the extracted text of both documents, set each question's pages and figures by hand,
and checked every figure against the page text with the command above. Questions written this
way tend to reuse the documents' words, which favours keyword search over a real user's
phrasing, and they ask only what the documents state clearly. They also come from one person.
The results describe Sanad on this set, not on real users' questions.

### Retrieval

```powershell
uv run sanad eval retrieval
```

Each question is searched once with each method (30 candidates each), and the rankings are
fused by RRF in all seven combinations, so the combinations are compared on the same searches.
For each combination the command records the rank of the first passage from an answering page:
from either document, from the document in the question's language, and from the document in
the other language. It prints a table for each, and writes every question's ranks to
[eval/results/retrieval.json](eval/results/retrieval.json).

Results on the 60 answerable questions, run on 15 December 2026 over the index of the 116
chunks of version 1.0.0. The results file records version 0.7.0, because the version number
changes only in the release commit, after the run. Searching all 70 questions took 12 s once
the model was loaded.

| Methods | Either document: hit@1 | hit@5 | hit@8 | MRR@10 | Other-language document: hit@5 | hit@8 |
|---|---|---|---|---|---|---|
| Dense | 68% | 90% | 95% | 0.79 | 72% | 75% |
| Sparse | 60% | 75% | 87% | 0.67 | 2% | 2% |
| BM25 | 75% | 98% | 98% | 0.85 | 0% | 0% |
| Dense + BM25 | 72% | 98% | 98% | 0.82 | 0% | 2% |
| Dense + sparse + BM25 | 72% | 95% | 97% | 0.80 | 0% | 2% |

hit@k is the share of questions with a passage from an answering page in the top k; the model
sees the top 8 by default. MRR@10 is the mean of 1/rank of the first such passage, counting 0
below rank 10. The other two combinations are in the command's output and the results file.

- **Only dense search finds the other edition.** Dense search put the answering page of the
  other-language edition in the top 8 for 75% of the questions. Every combination with a
  keyword method did so for at most 15% (dense + sparse), because keyword methods only find
  passages in the question's language and outvote dense search in the fusion.
- **Keyword search finds the same-language page more often.** BM25 alone put an answering page
  first for 75% of the questions and in the top 5 for 98%; dense search for 68% and 90%. The
  question set favours keyword search, because its questions reuse the documents' words (see
  above), so the gap may be smaller on real users' questions.
- **Arabic passages are harder to find.** With dense search, an answering page from the Arabic
  edition was in the top 8 for 83% of the Arabic questions and 60% of the English ones; from
  the English edition, for 90% of both. Version 0.7.0 measured the same, except 93% for the
  English edition and the Arabic questions, so the extraction errors fixed in version 1.0 do
  not explain the gap. What does has not been measured.
- **No score tells the questions the documents cannot answer.** The best dense score of the
  10 such questions ranged from 0.353 to 0.637 (median 0.585), against 0.452 to 0.749 (median
  0.610) for the 60 answerable ones. A cut-off at 0.5 would refuse only 2 of the 10, and 4
  answerable questions with them; one at 0.6 would refuse 5 of the 10 and 28 answerable ones.
  Sanad leaves that decision to the model.

**Before and after the extraction fixes.** Version 1.0 fixed the three extraction faults the
first evaluation found: swapped letters in Arabic ligatures, number pairs reversed in Arabic
tables, and text the page paints over (see [How ingestion works](#how-ingestion-works)). This
changed 21 of the 54 Arabic chunks and merged two English chunks into one, so the index went
from 117 chunks to 116. Retrieval barely moved. With dense search, hit@8 stayed at 95%, and
hit@1 went from 70% to 68%, which is one question. Ranks changed for 18 of the 60 questions,
almost all by one to three places. The question that lost its first place shows a fault in the
old result, not in the new search: for the four pillars of the vision (q48, Arabic), the
passage dense search ranked first in version 0.7.0 came from English page 16 and counted as a
hit in the English edition, but its text was the Arabic paragraph hidden on that page. Now
the first answering passage is third, from the Arabic edition, and the text English page 16
shows is not in the top 30. The version 0.7.0 results are kept in
[eval/results/0.7.0/](eval/results/0.7.0/).

### Answers

```powershell
uv run sanad eval answers
```

Every question is asked through the model with the current settings (`-k`, `--method` and
`--model` change them), and each answer is checked automatically:

- **Answered with a citation**: the model wrote an answer that cites at least one passage.
- **Cites a passage from an answering page**: at least one cited passage comes from a page
  that answers the question, in either document.
- **States the expected figures**: for a figure question, the answer writes every expected
  number.
- **Not found**: the model replied that the documents do not answer, which is right only for
  the questions they do not answer.
- **Language**: a written answer is in the language of the question.

The command also records how long each answer took and how long the prompt was. It writes
each result to a file under `eval/results/`, named after the model, `-k` and the search
methods, as soon as the answer is checked, so a run of about two hours can be stopped and
continued with `--resume`. `--only` asks a few questions by id.

These checks are narrow. An answer can cite the right page and state the right figure and
still add a sentence its passages do not support, and a text question has no figure to check.
So a sample of answers is also checked by hand, sentence by sentence, in
[eval/faithfulness.md](eval/faithfulness.md).

Results with the default settings (`qwen3:4b-instruct`, top 8 passages, dense search) on the
development machine: AMD Ryzen 7 7730U (8 cores, 16 threads), 16 GB RAM, no GPU, Ollama
0.40.21. Both versions were run on 15 December 2026: version 0.7.0 before the extraction
fixes, in 2.5 hours for all 70 questions, and version 1.0.0 after them, in 3 hours 16 minutes.

| Check | Version 0.7.0 | Version 1.0.0 |
|---|---|---|
| Answerable questions answered with a citation | 58 of 60 (97%) | 58 of 60 (97%) |
| ... that cite a passage from an answering page | 56 of 60 (93%) | 56 of 60 (93%) |
| ... that were shown a passage from an answering page | 57 of 60 (95%) | 57 of 60 (95%) |
| Figure questions whose answer states the expected figures | 28 of 30 (93%) | 29 of 30 (97%) |
| Answerable questions the model said the documents do not answer | 1 of 60 | 2 of 60 |
| Questions the documents do not answer that got the not-found reply | 10 of 10 | 9 of 10 |
| Written answers in the language of the question | 59 of 59 | 59 of 59 |
| Time per answer | median 90 s, 47 to 584 s | median 126 s, 41 to 824 s (68 answers, see below) |
| Prompt length | median 3,558 tokens, 2,104 to 5,011 | median 3,556 tokens, 2,104 to 5,008 |

The model runs with a fixed seed, so the same prompt gets the same reply. But the fixes changed
the text of 21 Arabic chunks, and so the passages shown or their wording for many questions:
43 of the 70 answers came out word for word the same. The two columns compare the two
versions, not the effect of each fix alone.

What went wrong in version 1.0.0, and what changed since 0.7.0:

- **Retrieval missed the same three questions.** For the inflation target (q05), the national
  priorities (q36) and the government's future role in public services (q59), no passage from
  an answering page was among the eight shown (dense ranks 12, 20 and 10). The model said the
  documents do not answer q05, and answered q36 and q59 from other pages.
- **The wrong figure is fixed.** Asked for Oman's 2018 rank on the security pillar of the
  Global Competitiveness Index (q13), the model now answers "4th out of 140", citing the Arabic
  table row. In version 0.7.0 that row read "140/4", and the model answered "140 out of 140".
- **One question the documents do not answer got an answer.** Asked how much the government
  will spend on implementing the vision (u03), the model gave the 2040 target for public
  expenditure as a share of GDP (25%), citing the English indicator table. The figure is in the
  documents, but it is not the cost of the vision. In version 0.7.0, shown 6 of the same
  passages, the model replied that the documents do not answer.
- **The four pillars (q48) are still not answered.** The model said the documents do not
  answer, although a passage from the answering Arabic page was shown. In version 0.7.0 it
  wrote a sentence saying so and then `NOT_FOUND`, which counted as an answer without a
  citation; a reply that ends with the marker now counts as not found.
- **Time.** Answers took a median of 126 s, against 90 s in version 0.7.0, although the prompts
  were as long and the replies as short (a median of 35.5 generated tokens, against 35). So
  the model had the same work to do; why it was slower was not measured, and times varied
  widely within both runs. The slowest answer took 824 s (q46). Two answers are left out of
  the time figures: q01 and q02 took 7 and 10 s, because Ollama still held their prompts from
  screenshots taken just before the run. A not-found reply took 41 to 101 s.

The hand check of twelve answers from version 0.7.0 found 12 of 15 sentences supported by the
passages they cite, 1 supported by another passage the model was shown, and 2 that state
something the passages do not: a target's "or top 10 countries" turned into "counts as top
10", and a definition of three-dimensional cities that adds ideas from nearby sentences. The
details are in [eval/faithfulness.md](eval/faithfulness.md). It was not repeated for version
1.0.0, where 6 of those 12 answers are word for word the same and 6 changed.

#### Comparing two settings

This comparison was run on version 0.7.0 and not repeated for 1.0.0. Retrieval suggested one
alternative to the default: dense + BM25 put an answering page in the
top 5 for 98% of the questions, against 95% in the top 8 for dense alone, so the model could
read shorter prompts. Both settings were run through the model on all 70 questions on the same
day and machine:

```powershell
uv run sanad eval answers -m dense -m bm25 -k 5
```

| Check | Dense, top 8 (default) | Dense + BM25, top 5 |
|---|---|---|
| Answerable questions answered with a citation | 58 of 60 | 59 of 60 |
| ... that cite a passage from an answering page | 56 of 60 | 57 of 60 |
| ... that were shown a passage from an answering page | 57 of 60 | 59 of 60 |
| Figure questions whose answer states the expected figures | 28 of 30 | 30 of 30 |
| Answerable questions the model said the documents do not answer | 1 of 60 | 1 of 60 |
| Questions the documents do not answer that got the not-found reply | 10 of 10 | 10 of 10 |
| Answers that cite an answering page of the other-language edition | 40 of 60 | 1 of 60 |
| Prompt length, median | 3,558 tokens | 2,488 tokens |
| Time per answer, median | 90 s | 91 s |
| Time for the not-found replies to the 10 unanswerable questions, median | 77 s | 40 s |

Five questions came out differently. Dense + BM25 found the inflation target (q05) and the
government's future role (q59), which dense search had missed, and cited the English row for
the security rank (q13) instead of the Arabic one the model misread. It stated the right share
of private-sector jobs for Omanis (q03) but cited the infographic, which does not give it,
instead of the table row it was also shown. For the four pillars (q48) it said the documents do
not answer. Time per answer varied too much on this laptop to show the effect of shorter
prompts; both runs had slow stretches. The not-found replies, whose time is almost all prompt
reading, show it best.

**The default stays dense search with 8 passages.** Dense + BM25 did better on 3 questions and
worse on 1, a small difference on a set that favours keyword search (see
[the question set](#the-question-set)). It gets there by showing passages in the question's
language: 1 answer cited the other edition, against 40. Here that costs nothing, because the two
editions say the same thing. But a corpus where some documents exist in one language only is
the case Sanad is built for, and there keyword methods find same-language passages from other
documents and push the answer down (see [Why dense only by default](#how-retrieval-works)).
For a corpus where every document exists in both languages, `SANAD_SEARCH_METHODS=["dense","bm25"]`
with `SANAD_TOP_K=5` measured slightly better and reads shorter prompts.

## Configuration

Settings come from environment variables prefixed `SANAD_`, or from a `.env` file in the
project root. Copy the example to start:

```powershell
Copy-Item .env.example .env
```

See [.env.example](.env.example) for every setting and its default.

## Roadmap

1. Setup (done)
2. Corpus and ingestion (done)
3. Retrieval core (done)
4. Cross-lingual answering (done)
5. API and web UI (done)
6. Polish: tables read row by row, heading paths, lost pages (done)
7. Evaluation: a question set, retrieval and answer measurements, a hand check (done)
8. Release

## License

[MIT](LICENSE)
