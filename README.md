# Sanad (سند)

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
