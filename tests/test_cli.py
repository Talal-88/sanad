import httpx
from typer.testing import CliRunner

from sanad import __version__
from sanad.cli import app
from sanad.config import Settings
from sanad.llm import check_ollama

runner = CliRunner()


def _client(handler: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(transport=handler)


def test_version_flag() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_config_lists_settings() -> None:
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 0
    assert "embedding_model" in result.stdout


def test_check_ollama_model_available() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"models": [{"name": "qwen3:4b"}]})
    )
    status = check_ollama(Settings(llm_model="qwen3:4b"), _client(transport))
    assert status.reachable
    assert status.model_available


def test_check_ollama_model_missing() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"models": []}))
    status = check_ollama(Settings(llm_model="qwen3:4b"), _client(transport))
    assert status.reachable
    assert not status.model_available
    assert "ollama pull qwen3:4b" in status.detail


def test_check_ollama_bare_name_means_latest() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"models": [{"name": "qwen3:latest"}]})
    )
    assert check_ollama(Settings(llm_model="qwen3"), _client(transport)).model_available


def test_check_ollama_unreachable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    status = check_ollama(Settings(), _client(httpx.MockTransport(refuse)))
    assert not status.reachable
    assert "cannot reach Ollama" in status.detail
