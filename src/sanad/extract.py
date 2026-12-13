"""Extract text from PDFs page by page, keeping page numbers and basic layout hints."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

_BOLD_FLAG = 1 << 4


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

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


def _lines_from_dict(page_dict: dict[str, Any]) -> list[Line]:
    lines: list[Line] = []
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:  # 0 = text block; images have no text
            continue
        for raw_line in block.get("lines", []):
            spans = [s for s in raw_line.get("spans", []) if s.get("text", "").strip()]
            if not spans:
                continue
            text = " ".join(s["text"].strip() for s in spans)
            size = max(float(s.get("size", 0.0)) for s in spans)
            bold = all(int(s.get("flags", 0)) & _BOLD_FLAG for s in spans)
            lines.append(Line(text=text, font_size=round(size, 1), bold=bold))
    return lines


def extract_page(page: pymupdf.Page) -> Page:
    flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_DEHYPHENATE
    page_dict = page.get_text("dict", flags=flags)
    return Page(number=page.number + 1, lines=_lines_from_dict(page_dict))


def extract_pages(path: Path) -> list[Page]:
    """Return every page of the PDF, in order."""
    with pymupdf.open(path) as doc:
        return [extract_page(page) for page in doc]
