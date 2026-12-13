"""Extract text from PDFs page by page, keeping page numbers and basic layout hints.

Pages with a real text layer are read directly. Pages that are only a scanned image are sent
through Tesseract OCR when it is installed; otherwise they are kept empty and flagged, so the
gap is visible instead of silent.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from sanad.pdf_arabic import Glyph, line_text

logger = logging.getLogger(__name__)

_BOLD_FLAG = 1 << 4
# Keep ligatures as single code points so glyphs stay one-to-one with their positions;
# sanad.pdf_arabic and NFKC normalisation sort them out afterwards.
_TEXT_FLAGS = (
    pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_DEHYPHENATE
)
# A page with fewer characters than this, but with images, is treated as scanned.
MIN_TEXT_CHARS = 25
OCR_DPI = 300


@dataclass(frozen=True)
class Line:
    """One line of text with the hints the chunker uses to spot headings."""

    text: str
    font_size: float
    bold: bool


@dataclass(frozen=True)
class Page:
    """The text of one PDF page. ``number`` counts from 1, as printed in citations."""

    number: int
    lines: list[Line] = field(default_factory=list)
    ocr: bool = False
    needs_ocr: bool = False
    """True when the page looks scanned but OCR was not available."""

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


def _lines_from_dict(page_dict: dict[str, Any]) -> list[Line]:
    """Build lines from a PyMuPDF ``rawdict``, which keeps each character's position."""
    lines: list[Line] = []
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:  # 0 = text block; images have no text
            continue
        for raw_line in block.get("lines", []):
            glyphs = [
                Glyph(c["c"], float(c["origin"][0]), float(c["bbox"][2] - c["bbox"][0]))
                for span in raw_line.get("spans", [])
                for c in span.get("chars", [])
            ]
            text = line_text(glyphs)
            if not text:
                continue
            spans = raw_line["spans"]
            size = max(float(s.get("size", 0.0)) for s in spans)
            bold = all(int(s.get("flags", 0)) & _BOLD_FLAG for s in spans)
            lines.append(Line(text=text, font_size=round(size, 1), bold=bold))
    return lines


def _looks_scanned(page: pymupdf.Page, lines: list[Line]) -> bool:
    chars = sum(len(line.text) for line in lines)
    return chars < MIN_TEXT_CHARS and bool(page.get_images())


def extract_page(
    page: pymupdf.Page, *, ocr_language: str = "ara+eng", tessdata: Path | None = None
) -> Page:
    number = page.number + 1
    lines = _lines_from_dict(page.get_text("rawdict", flags=_TEXT_FLAGS))
    if not _looks_scanned(page, lines):
        return Page(number=number, lines=lines)

    if tessdata is None:
        logger.debug("page %d looks scanned but Tesseract is not installed", number)
        return Page(number=number, lines=lines, needs_ocr=True)

    textpage = page.get_textpage_ocr(
        flags=_TEXT_FLAGS, language=ocr_language, dpi=OCR_DPI, full=True, tessdata=str(tessdata)
    )
    ocr_lines = _lines_from_dict(page.get_text("rawdict", flags=_TEXT_FLAGS, textpage=textpage))
    return Page(number=number, lines=ocr_lines, ocr=True)


def extract_pages(
    path: Path,
    *,
    ocr_language: str = "ara+eng",
    tessdata: Path | None = None,
    skip: Collection[int] = (),
) -> list[Page]:
    """Return the pages of the PDF in order, leaving out the 1-based page numbers in ``skip``.

    ``ocr_language`` uses Tesseract codes joined by ``+``. Pass ``tessdata`` (see
    :func:`sanad.ocr.find_tessdata`) to enable OCR of scanned pages.
    """
    with pymupdf.open(path) as doc:
        return [
            extract_page(page, ocr_language=ocr_language, tessdata=tessdata)
            for page in doc
            if page.number + 1 not in skip
        ]
