from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sanad.chunk import Chunk
from sanad.cli import app
from sanad.config import get_settings
from sanad.ingest import CHUNKS_FILE, _write_jsonl

runner = CliRunner()


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("SANAD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SANAD_EMBEDDING_MODEL", "fake")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_index_then_search(data_dir: Path, sample_chunks: list[Chunk]) -> None:
    _write_jsonl(data_dir / "processed" / CHUNKS_FILE, (c.to_dict() for c in sample_chunks))

    result = runner.invoke(app, ["index"])
    assert result.exit_code == 0, result.output
    assert "indexed 4 chunks with fake (64 dims)" in result.output

    result = runner.invoke(app, ["search", "tuition fees refunded", "-k", "2"])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0].startswith("1. handbook, pp. 7-8  [rrf ")
    assert lines[0].endswith("; dense #1]")
    assert lines[1] == "   Fees › Refunds"
    assert lines[3].startswith("2. ")


def test_search_with_arabic_query(data_dir: Path, sample_chunks: list[Chunk]) -> None:
    _write_jsonl(data_dir / "processed" / CHUNKS_FILE, (c.to_dict() for c in sample_chunks))
    assert runner.invoke(app, ["index"]).exit_code == 0
    result = runner.invoke(app, ["search", "الإجازة السنوية", "-k", "1"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("1. law, Article 63, p. 24")


def test_index_without_chunks_fails(data_dir: Path) -> None:
    result = runner.invoke(app, ["index"])
    assert result.exit_code == 1
    assert "run `sanad ingest` first" in result.output


def test_search_without_index_fails(data_dir: Path) -> None:
    result = runner.invoke(app, ["search", "leave"])
    assert result.exit_code == 1
    assert "run `sanad index` first" in result.output


def test_missing_embed_extra_is_reported(
    data_dir: Path, sample_chunks: list[Chunk], monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    _write_jsonl(data_dir / "processed" / CHUNKS_FILE, (c.to_dict() for c in sample_chunks))
    monkeypatch.setenv("SANAD_EMBEDDING_MODEL", "BAAI/bge-m3")
    monkeypatch.setitem(sys.modules, "torch", None)
    get_settings.cache_clear()
    result = runner.invoke(app, ["index"])
    assert result.exit_code == 1
    assert "uv sync --extra embed" in result.output


def test_citation_formats() -> None:
    chunk = Chunk(id="x", doc_id="law", text="t", page_start=3, page_end=3, article="الأولى")
    assert chunk.citation == "law, Article الأولى, p. 3"


def test_short_heading_keeps_the_last_two_levels() -> None:
    chunk = Chunk(id="x", doc_id="v", text="t", page_start=1, page_end=1, heading="A › B › C")
    assert chunk.short_heading == "B › C"
    assert Chunk(id="y", doc_id="v", text="t", page_start=1, page_end=1).short_heading is None


def test_search_method_option(data_dir: Path, sample_chunks: list[Chunk]) -> None:
    _write_jsonl(data_dir / "processed" / CHUNKS_FILE, (c.to_dict() for c in sample_chunks))
    assert runner.invoke(app, ["index"]).exit_code == 0
    result = runner.invoke(app, ["search", "attendance policy", "-m", "bm25", "-k", "1"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("1. handbook, p. 5  [rrf 0.0164; bm25 #1]")
    result = runner.invoke(app, ["search", "leave", "-m", "fuzzy"])
    assert result.exit_code == 2
    assert "unknown search method: fuzzy" in result.output


def test_search_warns_when_the_chunks_changed_after_indexing(
    data_dir: Path, sample_chunks: list[Chunk]
) -> None:
    chunks_file = data_dir / "processed" / CHUNKS_FILE
    _write_jsonl(chunks_file, (c.to_dict() for c in sample_chunks))
    assert runner.invoke(app, ["index"]).exit_code == 0
    assert "[warn]" not in runner.invoke(app, ["search", "leave"]).output

    _write_jsonl(chunks_file, (c.to_dict() for c in sample_chunks[:2]))  # a new ingest
    result = runner.invoke(app, ["search", "leave"])
    assert result.exit_code == 0, result.output
    assert (
        "[warn] the chunks have changed since the index was built; run `sanad index` again"
        in result.output
    )

    assert runner.invoke(app, ["index"]).exit_code == 0
    assert "[warn]" not in runner.invoke(app, ["search", "leave"]).output


def test_doctor_reports_the_state_of_the_index(
    data_dir: Path, sample_chunks: list[Chunk], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sanad import cli
    from sanad.llm import OllamaStatus

    monkeypatch.setattr(cli, "check_ollama", lambda settings: OllamaStatus(True, True, "ready"))
    monkeypatch.setattr(cli, "find_tessdata", lambda: None)

    def index_line() -> str:
        result = runner.invoke(app, ["doctor"])
        assert result.exit_code == 0, result.output
        [line] = [ln for ln in result.output.splitlines() if "index:" in ln]
        return line

    assert index_line().startswith("[warn] index: no index in ")
    chunks_file = data_dir / "processed" / CHUNKS_FILE
    _write_jsonl(chunks_file, (c.to_dict() for c in sample_chunks))
    assert runner.invoke(app, ["index"]).exit_code == 0
    assert index_line() == "[ok  ] index: the 4 ingested chunks, embedded with fake"

    _write_jsonl(chunks_file, (c.to_dict() for c in sample_chunks[1:]))
    assert index_line().startswith("[warn] index: the chunks have changed")
    chunks_file.unlink()
    assert index_line().startswith("[warn] index: no ingested chunks")
