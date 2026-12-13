"""Download source documents and verify their checksums."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import httpx

from sanad import __version__
from sanad.sources import Source

USER_AGENT = f"sanad/{__version__} (+https://github.com/Talal-88/sanad)"
_CHUNK_SIZE = 1 << 16


class DownloadError(RuntimeError):
    """A document could not be downloaded or failed verification."""


class Outcome(StrEnum):
    DOWNLOADED = "downloaded"
    ALREADY_PRESENT = "already present"


@dataclass(frozen=True)
class DownloadResult:
    source: Source
    path: Path
    sha256: str
    outcome: Outcome


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(_CHUNK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


def download(source: Source, raw_dir: Path, client: httpx.Client) -> DownloadResult:
    """Fetch one document into ``raw_dir``.

    A file that is already present and matches the expected checksum is not fetched again.
    The download goes to a temporary file first, so an interrupted download never leaves a
    truncated PDF behind.
    """
    raw_dir.mkdir(parents=True, exist_ok=True)
    target = raw_dir / source.filename

    if target.exists():
        existing = sha256_of(target)
        if source.sha256 is None or existing == source.sha256:
            return DownloadResult(source, target, existing, Outcome.ALREADY_PRESENT)

    partial = target.with_suffix(".part")
    digest = hashlib.sha256()
    try:
        with client.stream("GET", str(source.url)) as response:
            response.raise_for_status()
            with partial.open("wb") as fh:
                for block in response.iter_bytes(_CHUNK_SIZE):
                    digest.update(block)
                    fh.write(block)
    except httpx.HTTPError as exc:
        partial.unlink(missing_ok=True)
        raise DownloadError(f"{source.id}: download failed: {exc}") from exc

    actual = digest.hexdigest()
    with partial.open("rb") as fh:
        is_pdf = fh.read(4) == b"%PDF"
    if not is_pdf:
        partial.unlink()
        raise DownloadError(f"{source.id}: the server did not return a PDF")
    if source.sha256 is not None and actual != source.sha256:
        partial.unlink()
        raise DownloadError(
            f"{source.id}: checksum mismatch (expected {source.sha256}, got {actual}). "
            "The publisher may have replaced the file; check it and update sources.yaml."
        )

    partial.replace(target)
    return DownloadResult(source, target, actual, Outcome.DOWNLOADED)


def make_client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
        timeout=httpx.Timeout(30.0, read=120.0),
    )
