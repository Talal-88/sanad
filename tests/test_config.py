import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from sanad.config import Settings


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep tests independent of the developer's own .env and SANAD_ variables."""
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.startswith("SANAD_"):
            monkeypatch.delenv(name)


def test_defaults() -> None:
    settings = Settings()
    assert settings.embedding_model == "BAAI/bge-m3"
    assert settings.llm_model == "qwen3:4b-instruct"
    assert settings.llm_think is None
    assert settings.top_k == 8
    assert (settings.llm_context, settings.llm_max_tokens) == (8192, 2048)
    assert settings.index_dir == Path("data") / "index"


def test_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANAD_LLM_MODEL", "qwen3:1.7b")
    monkeypatch.setenv("SANAD_DATA_DIR", "elsewhere")
    settings = Settings()
    assert settings.llm_model == "qwen3:1.7b"
    assert settings.raw_dir == Path("elsewhere") / "raw"


def test_reads_dotenv_file(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("SANAD_TOP_K=12\n", encoding="utf-8")
    assert Settings().top_k == 12


def test_rejects_invalid_top_k(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANAD_TOP_K", "0")
    with pytest.raises(ValidationError):
        Settings()


def test_rejects_a_context_too_small_for_the_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANAD_LLM_CONTEXT", "1024")
    with pytest.raises(ValidationError):
        Settings()


def test_search_methods_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().search_methods == ["dense"]
    monkeypatch.setenv("SANAD_SEARCH_METHODS", '["dense", "bm25"]')
    assert Settings().search_methods == ["dense", "bm25"]
    monkeypatch.setenv("SANAD_SEARCH_METHODS", '["fuzzy"]')
    with pytest.raises(ValidationError):
        Settings()
