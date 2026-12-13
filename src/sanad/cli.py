"""The ``sanad`` command-line interface."""

from __future__ import annotations

from dataclasses import dataclass

import httpx
import typer

from sanad import __version__
from sanad.config import Settings, get_settings
from sanad.download import DownloadError, download, make_client
from sanad.ocr import available_languages, find_tessdata
from sanad.sources import load_sources

app = typer.Typer(
    name="sanad",
    help="Cross-lingual question answering over Omani public documents.",
    no_args_is_help=True,
    add_completion=False,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"sanad {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show the version."
    ),
) -> None:
    """Sanad command-line tools."""


@app.command("config")
def show_config() -> None:
    """Print the active settings."""
    settings = get_settings()
    for name, value in settings.model_dump().items():
        typer.echo(f"{name:<16} {value}")


@dataclass(frozen=True)
class OllamaStatus:
    reachable: bool
    model_available: bool
    detail: str


def check_ollama(settings: Settings, client: httpx.Client | None = None) -> OllamaStatus:
    """Check that Ollama answers and that the configured model has been pulled."""
    url = str(settings.ollama_url).rstrip("/") + "/api/tags"
    owns_client = client is None
    http = client or httpx.Client(timeout=3.0)
    try:
        response = http.get(url)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        return OllamaStatus(False, False, f"cannot reach Ollama at {settings.ollama_url}: {exc}")
    finally:
        if owns_client:
            http.close()

    names = {m.get("name", "") for m in response.json().get("models", [])}
    # Ollama reports "qwen3:4b"; a bare "qwen3" means the ":latest" tag.
    wanted = settings.llm_model if ":" in settings.llm_model else f"{settings.llm_model}:latest"
    if wanted in names:
        return OllamaStatus(True, True, f"model {wanted} is available")
    return OllamaStatus(True, False, f"model {wanted} not found; run: ollama pull {wanted}")


@app.command("download")
def download_sources() -> None:
    """Download the documents listed in the sources file into the raw data folder."""
    settings = get_settings()
    failures = 0
    with make_client() as client:
        for source in load_sources(settings.sources_file):
            try:
                result = download(source, settings.raw_dir, client)
            except DownloadError as exc:
                failures += 1
                typer.echo(f"[FAIL] {exc}", err=True)
                continue
            size_mb = result.path.stat().st_size / 1_000_000
            typer.echo(f"[ok  ] {source.id}: {result.outcome} ({size_mb:.1f} MB)")
            if source.sha256 is None:
                typer.echo(f"       no checksum in sources file; add: sha256: {result.sha256}")
    if failures:
        raise typer.Exit(code=1)


@app.command()
def doctor() -> None:
    """Check that local dependencies are ready."""
    settings = get_settings()
    status = check_ollama(settings)
    mark = "ok  " if status.model_available else "FAIL"
    typer.echo(f"[{mark}] ollama: {status.detail}")

    # OCR is optional: without it, scanned pages are skipped and reported.
    tessdata = find_tessdata()
    if tessdata is None:
        typer.echo("[warn] tesseract: not installed; scanned pages will be skipped")
    else:
        missing = {"ara", "eng"} - available_languages(tessdata)
        if missing:
            typer.echo(f"[warn] tesseract: missing language data: {', '.join(sorted(missing))}")
        else:
            typer.echo(f"[ok  ] tesseract: Arabic and English data in {tessdata}")

    if not status.model_available:
        raise typer.Exit(code=1)
