# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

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

[0.1.0]: https://github.com/Talal-88/sanad/releases/tag/v0.1.0
