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
> [docs/evaluation.md](docs/evaluation.md) for the results and their limits.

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
[evaluation](docs/evaluation.md#comparing-two-settings) shows what that trades.

## Results

Measured on a set of 70 questions written for the two documents (details and limits in
[docs/evaluation.md](docs/evaluation.md)):

- Search puts a passage from an answering page in the top 8 for 95% of the questions, and
  finds the page in the other language for 75%.
- 58 of the 60 answerable questions get an answer with a citation, and 29 of the 30 figure
  questions state the right figure.
- 9 of the 10 questions the documents don't answer get the "not found" reply.
- An answer takes about two minutes on a laptop CPU.

## Documentation

- [Development](docs/development.md): checks, CLI usage and configuration
- [Documents and ingestion](docs/ingestion.md): how the PDFs are read, tables, Arabic repair
- [Search](docs/search.md): how retrieval works and why dense search is the default
- [Answering](docs/answering.md): the prompt, citation check and limitations
- [Web app](docs/web-app.md): the local server and its API
- [Evaluation](docs/evaluation.md): the question set and full results

## License

[MIT](LICENSE)
