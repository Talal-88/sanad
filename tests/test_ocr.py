from collections.abc import Callable
from pathlib import Path

import pytest

from sanad.extract import extract_pages
from sanad.ocr import available_languages, find_tessdata

TESSDATA = find_tessdata()
needs_tesseract = pytest.mark.skipif(
    TESSDATA is None or "eng" not in available_languages(TESSDATA),
    reason="Tesseract with English language data is not installed",
)


def test_scanned_page_without_ocr_is_flagged(
    make_scanned_pdf: Callable[[str], Path], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("DEBUG", logger="sanad.extract"):
        [page] = extract_pages(make_scanned_pdf("Annual leave"), tessdata=None)
    assert page.needs_ocr
    assert not page.ocr
    assert page.text == ""
    assert "looks scanned" in caplog.text


@needs_tesseract
def test_scanned_page_is_read_with_ocr(make_scanned_pdf: Callable[[str], Path]) -> None:
    [page] = extract_pages(make_scanned_pdf("Annual leave"), ocr_language="eng", tessdata=TESSDATA)
    assert page.ocr
    assert not page.needs_ocr
    assert "leave" in page.text.lower()


def test_text_pages_skip_ocr(make_pdf: Callable[..., Path]) -> None:
    [page] = extract_pages(make_pdf([[("Plenty of real text on this page.", 11, False)]]))
    assert not page.ocr
    assert not page.needs_ocr


def test_tessdata_prefix_environment_variable_wins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "ara.traineddata").write_bytes(b"")
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    find_tessdata.cache_clear()
    try:
        assert find_tessdata() == tmp_path
        assert available_languages(tmp_path) == {"ara"}
    finally:
        find_tessdata.cache_clear()
