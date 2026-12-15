"""Extract text from PDFs page by page, keeping page numbers and basic layout hints.

Pages with a real text layer are read directly. Pages that are only a scanned image are sent
through Tesseract OCR when it is installed; otherwise they are kept empty and flagged, so the
gap is visible instead of silent.

Each line keeps its position on the page. Text drawn twice in the same place is read once,
text that the page paints over is left out (see :mod:`sanad.hidden`), and tables drawn as
boxes are rebuilt row by row (see :mod:`sanad.tables`).
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from sanad.hidden import HiddenText, hidden_text
from sanad.layout import Line, Rect
from sanad.pdf_arabic import Glyph, line_text
from sanad.tables import rebuild_tables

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
DUPLICATE_SLACK = 3.0
"""Points apart within which the same text drawn twice counts as one line."""
SPLIT_GAP = 4.0
"""Font sizes of empty space that split a PDF line in two: separate table cells on the same
baseline, not words of one sentence."""

__all__ = ["Line", "Page", "Rect", "extract_page", "extract_pages"]


@dataclass(frozen=True)
class Page:
    """The text of one PDF page. ``number`` counts from 1, as printed in citations."""

    number: int
    lines: list[Line] = field(default_factory=list)
    ocr: bool = False
    needs_ocr: bool = False
    """True when the page looks scanned but OCR was not available."""
    width: float = 0.0
    height: float = 0.0

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


@dataclass(frozen=True)
class _Char:
    glyph: Glyph
    x0: float
    x1: float
    size: float
    bold: bool


def _lines_from_dict(page_dict: dict[str, Any], hidden: HiddenText | None = None) -> list[Line]:
    """Build lines from a PyMuPDF ``rawdict``, which keeps each character's position.

    Characters in ``hidden`` are left out. PyMuPDF lists characters in drawing order, as
    :meth:`HiddenText.visible` needs.
    """
    hidden = hidden or HiddenText()
    lines: list[Line] = []
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:  # 0 = text block; images have no text
            continue
        for raw_line in block.get("lines", []):
            chars = [
                _Char(
                    Glyph(c["c"], float(c["origin"][0]), float(c["bbox"][2] - c["bbox"][0])),
                    float(c["bbox"][0]),
                    float(c["bbox"][2]),
                    float(span.get("size", 0.0)),
                    bool(int(span.get("flags", 0)) & _BOLD_FLAG),
                )
                for span in raw_line.get("spans", [])
                for c in hidden.visible(span.get("chars", []))
            ]
            _, y0, _, y1 = (float(v) for v in raw_line["bbox"])
            for run in _split_at_gaps(chars):
                text = line_text([c.glyph for c in run])
                if not text:
                    continue
                size = max(c.size for c in run)
                bold = all(c.bold for c in run)
                bbox = Rect(min(c.x0 for c in run), y0, max(c.x1 for c in run), y1)
                lines.append(Line(text=text, font_size=round(size, 1), bold=bold, bbox=bbox))
    return _drop_duplicates(lines)


def _split_at_gaps(chars: list[_Char]) -> list[list[_Char]]:
    """Split a PDF line where SPLIT_GAP font sizes of empty space separate its characters.

    A PDF may store text on the same baseline as one line even when it sits in different
    table cells, such as an empty baseline value "-" beside a target. Each run keeps its
    characters in their original order.
    """
    if not chars:
        return []
    ordered = sorted(range(len(chars)), key=lambda i: chars[i].x0)
    runs: list[set[int]] = [{ordered[0]}]
    right = chars[ordered[0]].x1
    for i in ordered[1:]:
        if chars[i].x0 - right > SPLIT_GAP * max(chars[i].size, 1.0):
            runs.append(set())
        runs[-1].add(i)
        right = max(right, chars[i].x1)
    return [[c for i, c in enumerate(chars) if i in run] for run in runs]


def _drop_duplicates(lines: list[Line]) -> list[Line]:
    """Keep one copy of text drawn twice in the same place, as some designed pages do."""
    seen: dict[str, list[Rect]] = {}
    kept: list[Line] = []
    for line in lines:
        places = seen.setdefault(line.text, [])
        if any(line.bbox.near(place, DUPLICATE_SLACK) for place in places):
            continue
        places.append(line.bbox)
        kept.append(line)
    return kept


def _filled_boxes(page: pymupdf.Page) -> list[Rect]:
    """The filled shapes on the page, by their bounding boxes: table cells among them."""
    boxes = []
    for drawing in page.get_drawings():
        if drawing.get("fill") is None:
            continue
        r = drawing["rect"]
        boxes.append(Rect(float(r.x0), float(r.y0), float(r.x1), float(r.y1)))
    return boxes


def _looks_scanned(page: pymupdf.Page, lines: list[Line]) -> bool:
    chars = sum(len(line.text) for line in lines)
    return chars < MIN_TEXT_CHARS and bool(page.get_images())


def extract_page(
    page: pymupdf.Page, *, ocr_language: str = "ara+eng", tessdata: Path | None = None
) -> Page:
    number = page.number + 1
    width, height = float(page.rect.width), float(page.rect.height)
    lines = _lines_from_dict(page.get_text("rawdict", flags=_TEXT_FLAGS), hidden_text(page))
    if not _looks_scanned(page, lines):
        lines = rebuild_tables(lines, _filled_boxes(page))
        return Page(number=number, lines=lines, width=width, height=height)

    if tessdata is None:
        logger.debug("page %d looks scanned but Tesseract is not installed", number)
        return Page(number=number, lines=lines, needs_ocr=True, width=width, height=height)

    textpage = page.get_textpage_ocr(
        flags=_TEXT_FLAGS, language=ocr_language, dpi=OCR_DPI, full=True, tessdata=str(tessdata)
    )
    ocr_lines = _lines_from_dict(page.get_text("rawdict", flags=_TEXT_FLAGS, textpage=textpage))
    return Page(number=number, lines=ocr_lines, ocr=True, width=width, height=height)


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
