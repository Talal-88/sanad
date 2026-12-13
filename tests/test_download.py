import hashlib
from pathlib import Path

import httpx
import pytest

from sanad.download import DownloadError, Outcome, download
from sanad.sources import Source

PDF_BYTES = b"%PDF-1.7\n" + b"x" * 1000
PDF_SHA = hashlib.sha256(PDF_BYTES).hexdigest()


def _source(sha256: str | None = None) -> Source:
    return Source.model_validate(
        {
            "id": "doc",
            "title": "Doc",
            "url": "https://example.org/doc.pdf",
            "language": "en",
            "kind": "policy",
            "publisher": "Example",
            "sha256": sha256,
        }
    )


class Server:
    """A fake HTTP server that counts requests."""

    def __init__(self, body: bytes = PDF_BYTES, status: int = 200) -> None:
        self.body = body
        self.status = status
        self.calls = 0

    def client(self) -> httpx.Client:
        def handler(request: httpx.Request) -> httpx.Response:
            self.calls += 1
            return httpx.Response(self.status, content=self.body)

        return httpx.Client(transport=httpx.MockTransport(handler))


def test_downloads_and_reports_checksum(tmp_path: Path) -> None:
    result = download(_source(), tmp_path, Server().client())
    assert result.outcome is Outcome.DOWNLOADED
    assert result.sha256 == PDF_SHA
    assert result.path.read_bytes() == PDF_BYTES


def test_verifies_expected_checksum(tmp_path: Path) -> None:
    result = download(_source(PDF_SHA), tmp_path, Server().client())
    assert result.outcome is Outcome.DOWNLOADED


def test_rejects_checksum_mismatch_and_leaves_no_file(tmp_path: Path) -> None:
    with pytest.raises(DownloadError, match="checksum mismatch"):
        download(_source("0" * 64), tmp_path, Server().client())
    assert list(tmp_path.iterdir()) == []


def test_skips_file_already_present(tmp_path: Path) -> None:
    server = Server()
    download(_source(PDF_SHA), tmp_path, server.client())
    again = download(_source(PDF_SHA), tmp_path, server.client())
    assert again.outcome is Outcome.ALREADY_PRESENT
    assert server.calls == 1


def test_redownloads_when_local_file_is_corrupt(tmp_path: Path) -> None:
    (tmp_path / "doc.pdf").write_bytes(b"%PDF truncated")
    server = Server()
    result = download(_source(PDF_SHA), tmp_path, server.client())
    assert result.outcome is Outcome.DOWNLOADED
    assert server.calls == 1


def test_rejects_html_error_page(tmp_path: Path) -> None:
    with pytest.raises(DownloadError, match="did not return a PDF"):
        download(_source(), tmp_path, Server(body=b"<html>blocked</html>").client())


def test_reports_http_errors(tmp_path: Path) -> None:
    with pytest.raises(DownloadError, match="download failed"):
        download(_source(), tmp_path, Server(status=404).client())
    assert list(tmp_path.iterdir()) == []
