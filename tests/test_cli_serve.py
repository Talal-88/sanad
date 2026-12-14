from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from sanad import api, cli
from sanad.chunk import Chunk
from sanad.config import get_settings
from sanad.ingest import CHUNKS_FILE, _write_jsonl
from sanad.llm import OllamaStatus

runner = CliRunner()
READY = OllamaStatus(True, True, "model is available")
DOWN = OllamaStatus(False, False, "cannot reach Ollama at http://localhost:11434/")


@dataclass
class Run:
    app: FastAPI
    host: str
    port: int


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("SANAD_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SANAD_WEB_DIR", str(tmp_path / "web"))
    monkeypatch.setenv("SANAD_EMBEDDING_MODEL", "fake")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[Run]:
    """Calls to uvicorn.run, which would otherwise block the test."""
    calls: list[Run] = []

    def run(app: FastAPI, *, host: str, port: int, **_: Any) -> None:
        calls.append(Run(app, host, port))

    monkeypatch.setattr(uvicorn, "run", run)
    return calls


def _ollama(monkeypatch: pytest.MonkeyPatch, status: OllamaStatus) -> None:
    monkeypatch.setattr(cli, "check_ollama", lambda settings: status)
    monkeypatch.setattr(api, "check_ollama", lambda settings: status)


def _index(project: Path, sample_chunks: list[Chunk]) -> None:
    chunks = project / "data" / "processed" / CHUNKS_FILE
    _write_jsonl(chunks, (c.to_dict() for c in sample_chunks))
    assert runner.invoke(cli.app, ["index"]).exit_code == 0


def test_serve_runs_the_web_app_and_api(
    project: Path,
    runs: list[Run],
    monkeypatch: pytest.MonkeyPatch,
    sample_chunks: list[Chunk],
) -> None:
    _ollama(monkeypatch, READY)
    _index(project, sample_chunks)
    (project / "web").mkdir()
    (project / "web" / "index.html").write_text("<title>Sanad</title>", encoding="utf-8")

    result = runner.invoke(cli.app, ["serve", "--port", "8123"])

    assert result.exit_code == 0, result.output
    assert "Sanad is running at http://127.0.0.1:8123" in result.output
    assert "[warn]" not in result.output
    [run] = runs
    assert (run.host, run.port) == ("127.0.0.1", 8123)
    with TestClient(run.app) as client:
        assert client.get("/").text == "<title>Sanad</title>"
        health = client.get("/api/health").json()
        assert health["indexed_chunks"] == 4
        assert health["llm"]["available"] is True


def test_serve_warns_without_a_web_build_or_ollama(
    project: Path,
    runs: list[Run],
    monkeypatch: pytest.MonkeyPatch,
    sample_chunks: list[Chunk],
) -> None:
    _ollama(monkeypatch, DOWN)
    _index(project, sample_chunks)

    result = runner.invoke(cli.app, ["serve", "--host", "0.0.0.0"])

    assert result.exit_code == 0, result.output
    assert "[warn] ollama: cannot reach Ollama" in result.output
    assert "serving the API only" in result.output
    assert "npm run --prefix web build" in result.output
    [run] = runs
    assert (run.host, run.port) == ("0.0.0.0", 8000)
    with TestClient(run.app) as client:
        assert client.get("/").status_code == 404
        assert client.get("/api/health").json()["llm"]["available"] is False


def test_serve_warns_when_the_index_is_older_than_the_chunks(
    project: Path,
    runs: list[Run],
    monkeypatch: pytest.MonkeyPatch,
    sample_chunks: list[Chunk],
) -> None:
    _ollama(monkeypatch, READY)
    _index(project, sample_chunks)
    chunks = project / "data" / "processed" / CHUNKS_FILE
    _write_jsonl(chunks, (c.to_dict() for c in sample_chunks[:3]))

    result = runner.invoke(cli.app, ["serve"])

    assert result.exit_code == 0, result.output
    assert "[warn] the chunks have changed since the index was built" in result.output
    assert len(runs) == 1


def test_serve_needs_an_index(
    project: Path, runs: list[Run], monkeypatch: pytest.MonkeyPatch
) -> None:
    _ollama(monkeypatch, READY)

    result = runner.invoke(cli.app, ["serve"])

    assert result.exit_code == 1
    assert "[FAIL]" in result.output
    assert "run `sanad index` first" in result.output
    assert runs == []
