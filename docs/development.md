# Development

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


## Configuration

Settings come from environment variables prefixed `SANAD_`, or from a `.env` file in the
project root. Copy the example to start:

```powershell
Copy-Item .env.example .env
```

See [.env.example](../.env.example) for every setting and its default.
