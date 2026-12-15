from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from sanad import cli
from sanad.answer import NOT_FOUND_REPLY
from sanad.chunk import Chunk
from sanad.config import Settings, get_settings
from sanad.ingest import CHUNKS_FILE, _write_jsonl
from sanad.llm import FakeLLM, OllamaLLM, OllamaStatus

runner = CliRunner()


@pytest.fixture
def indexed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sample_chunks: list[Chunk]
) -> Iterator[Path]:
    monkeypatch.setenv("SANAD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SANAD_EMBEDDING_MODEL", "fake")
    get_settings.cache_clear()
    monkeypatch.setattr(
        cli, "check_ollama", lambda settings: OllamaStatus(True, True, "model is available")
    )
    _write_jsonl(tmp_path / "processed" / CHUNKS_FILE, (c.to_dict() for c in sample_chunks))
    assert runner.invoke(cli.app, ["index"]).exit_code == 0
    yield tmp_path
    get_settings.cache_clear()


def _use_llm(monkeypatch: pytest.MonkeyPatch, llm: FakeLLM | OllamaLLM) -> list[Settings]:
    used: list[Settings] = []

    def make(settings: Settings) -> FakeLLM | OllamaLLM:
        used.append(settings)
        return llm

    monkeypatch.setattr(cli, "make_llm", make)
    return used


def test_ask_prints_the_answer_and_its_sources(
    indexed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    llm = FakeLLM("Tuition fees are refunded in full [1].", thinking="Source 1 covers refunds.")
    _use_llm(monkeypatch, llm)

    result = runner.invoke(cli.app, ["ask", "tuition fees refunded", "-k", "2"])

    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0] == "thinking…"
    assert lines[1] == "Tuition fees are refunded in full [1]."
    assert lines[3] == "Sources:"
    assert lines[4] == "  [1] handbook, pp. 7-8 · Fees › Refunds"
    assert lines[-1].startswith("2 passages · retrieval ")
    assert " · fake " in lines[-1]
    assert "Source 1 covers refunds." not in result.output
    assert len(llm.calls) == 1


def test_show_thinking(indexed: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _use_llm(monkeypatch, FakeLLM("Refunded [1].", thinking="Source 1 covers refunds."))
    result = runner.invoke(cli.app, ["ask", "tuition fees refunded", "--show-thinking"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Source 1 covers refunds.\n\nRefunded [1].\n")


def test_not_found_answer_lists_no_sources(indexed: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _use_llm(monkeypatch, FakeLLM("NOT_FOUND"))
    result = runner.invoke(cli.app, ["ask", "Who won the 1990 World Cup?"])
    assert result.exit_code == 0, result.output
    assert NOT_FOUND_REPLY["en"] in result.output
    assert "Sources:" not in result.output


def test_answer_ending_not_found_is_withdrawn(
    indexed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_llm(monkeypatch, FakeLLM("The handbook does not say who won.\nNOT_FOUND"))
    result = runner.invoke(cli.app, ["ask", "Who won the 1990 World Cup?"])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0] == "The handbook does not say who won."
    assert lines[1].startswith("[withdrawn: ")
    assert lines[2] == NOT_FOUND_REPLY["en"]
    assert "NOT_FOUND" not in result.output
    assert "Sources:" not in result.output


def test_uncited_answer_is_flagged(indexed: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _use_llm(monkeypatch, FakeLLM("Fees are refunded."))
    result = runner.invoke(cli.app, ["ask", "tuition fees refunded"])
    assert result.exit_code == 0, result.output
    assert "[warn] the answer cites no source" in result.output


def test_model_option_overrides_the_setting(indexed: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    used = _use_llm(monkeypatch, FakeLLM("Refunded [1]."))
    result = runner.invoke(cli.app, ["ask", "fees", "--model", "qwen3:1.7b"])
    assert result.exit_code == 0, result.output
    assert used[0].llm_model == "qwen3:1.7b"


def test_ollama_failure_mid_answer_is_reported(
    indexed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = httpx.Client(transport=httpx.MockTransport(refuse))
    _use_llm(monkeypatch, OllamaLLM("http://ollama.test:11434", "qwen3:4b", client=client))
    result = runner.invoke(cli.app, ["ask", "fees"])
    assert result.exit_code == 1
    assert "[FAIL] cannot reach Ollama" in result.output


def test_missing_model_fails_before_loading_anything(
    indexed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        cli,
        "check_ollama",
        lambda settings: OllamaStatus(True, False, "model x not found; run: ollama pull x"),
    )
    monkeypatch.setattr(cli, "_open_retriever", lambda *a: pytest.fail("should not load"))
    result = runner.invoke(cli.app, ["ask", "fees"])
    assert result.exit_code == 1
    assert "[FAIL] ollama: model x not found; run: ollama pull x" in result.output


def test_ask_without_index_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANAD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SANAD_EMBEDDING_MODEL", "fake")
    get_settings.cache_clear()
    monkeypatch.setattr(cli, "check_ollama", lambda settings: OllamaStatus(True, True, "ok"))
    result = runner.invoke(cli.app, ["ask", "fees"])
    get_settings.cache_clear()
    assert result.exit_code == 1
    assert "run `sanad index` first" in result.output
