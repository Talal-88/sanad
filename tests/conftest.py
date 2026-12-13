from collections.abc import Callable, Sequence
from pathlib import Path

import pymupdf
import pytest

# One entry per line: (text, font size, bold)
PageSpec = Sequence[tuple[str, float, bool]]
MakePdf = Callable[[Sequence[PageSpec]], Path]


@pytest.fixture
def make_pdf(tmp_path: Path) -> MakePdf:
    """Build a small text PDF, one list of lines per page."""

    def _make(pages: Sequence[PageSpec]) -> Path:
        path = tmp_path / "sample.pdf"
        doc = pymupdf.open()
        for spec in pages:
            page = doc.new_page()
            y = 72.0
            for text, size, bold in spec:
                page.insert_text((72, y), text, fontsize=size, fontname="hebo" if bold else "helv")
                y += size * 1.8
        doc.save(path)
        doc.close()
        return path

    return _make


@pytest.fixture
def make_scanned_pdf(tmp_path: Path) -> Callable[[str], Path]:
    """Build a PDF whose only page is an image of the given text, like a scan."""

    def _make(text: str) -> Path:
        source = pymupdf.open()
        page = source.new_page(width=420, height=200)
        page.insert_text((30, 100), text, fontsize=28, fontname="helv")
        pixmap = page.get_pixmap(dpi=200)
        source.close()

        path = tmp_path / "scanned.pdf"
        doc = pymupdf.open()
        scanned = doc.new_page(width=420, height=200)
        scanned.insert_image(scanned.rect, pixmap=pixmap)
        doc.save(path)
        doc.close()
        return path

    return _make
