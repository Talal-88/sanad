from collections.abc import Callable, Sequence
from pathlib import Path

import pymupdf
import pytest

from sanad.chunk import Chunk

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


SAMPLE_CHUNKS = [
    Chunk(
        id="law:art-38",
        doc_id="law",
        text="يجب على الطرف الذي يرغب في إنهاء عقد العمل إخطار الطرف الآخر كتابة قبل 30 يوما.",
        page_start=18,
        page_end=18,
        article="38",
        heading="الباب الثالث › الفصل الأول",
    ),
    Chunk(
        id="law:art-63",
        doc_id="law",
        text="يستحق العامل إجازة سنوية بأجر شامل مدتها 30 يوم عمل في السنة.",
        page_start=24,
        page_end=24,
        article="63",
    ),
    Chunk(
        id="handbook:s001",
        doc_id="handbook",
        text="Students must attend at least 85 percent of classes. Absence warnings are issued.",
        page_start=5,
        page_end=5,
        heading="Attendance Policy",
    ),
    Chunk(
        id="handbook:s002",
        doc_id="handbook",
        text="Tuition fees are refunded in full if a student withdraws before the first week.",
        page_start=7,
        page_end=8,
        heading="Fees › Refunds",
    ),
]


@pytest.fixture
def sample_chunks() -> list[Chunk]:
    return list(SAMPLE_CHUNKS)
