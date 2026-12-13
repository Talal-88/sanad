"""Split extracted documents into chunks that each carry their own citation.

A chunk is the unit Sanad retrieves and cites: its text, the pages it spans, and where it sits
in the document (the article of a law, or the heading of a policy section).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass

from sanad.extract import Page
from sanad.normalize import clean_text

MAX_CHARS = 1500
"""Longer articles or sections are split on line boundaries into parts of about this size."""

_ARABIC_DIGITS = str.maketrans({chr(0x0660 + i): str(i) for i in range(10)})
_PAGE_NUMBER = re.compile(r"^[\s\-–—|]*(page\s*)?[0-9٠-٩]+[\s\-–—|]*$", re.IGNORECASE)

# "المادة ( 38 )", "المادة (13)", "المادة الأولى", "Article 38"
_ARTICLE = re.compile(
    r"^(?:المادة\s*\(?\s*(?P<ar>[0-9٠-٩]+|[ء-ي]+(?:\s[ء-ي]+)?)\s*\)?"
    r"|article\s*\(?\s*(?P<en>\d+)\s*\)?)\s*[:.]?$",
    re.IGNORECASE,
)
# "الباب الأول", "الفصل الثاني", "Chapter 2", "Part One"
_DIVISION = re.compile(r"^(?:الباب|الفصل|chapter|part)\s+\S+$", re.IGNORECASE)


@dataclass(frozen=True)
class Chunk:
    id: str
    doc_id: str
    text: str
    page_start: int
    page_end: int
    article: str | None = None
    """Article label for laws: "38", or an ordinal such as "الأولى" for decree articles."""
    heading: str | None = None
    """Where the chunk sits: "الباب الثاني › الفصل الأول" or a policy section heading."""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class _PageLine:
    page: int
    text: str
    font_size: float
    bold: bool


def _boilerplate(pages: list[Page]) -> set[str]:
    """Running headers and footers: identical lines that repeat on many pages.

    Matching is exact, so repeated *patterns* such as "المادة ( 5 )" are never mistaken for
    boilerplate.
    """
    if len(pages) < 4:
        return set()
    seen: Counter[str] = Counter()
    for page in pages:
        seen.update({clean_text(line.text) for line in page.lines})
    threshold = max(3, len(pages) // 3)
    return {text for text, count in seen.items() if count >= threshold}


def content_lines(pages: list[Page]) -> list[_PageLine]:
    """Clean every line and drop page numbers and running headers or footers."""
    boilerplate = _boilerplate(pages)
    out: list[_PageLine] = []
    for page in pages:
        for line in page.lines:
            text = clean_text(line.text)
            if not text or _PAGE_NUMBER.match(text) or text in boilerplate:
                continue
            out.append(_PageLine(page.number, text, line.font_size, line.bold))
    return out


def _split_long(lines: list[_PageLine]) -> Iterator[list[_PageLine]]:
    """Yield runs of lines of at most about MAX_CHARS, never splitting a line."""
    part: list[_PageLine] = []
    size = 0
    for line in lines:
        if part and size + len(line.text) > MAX_CHARS:
            yield part
            part, size = [], 0
        part.append(line)
        size += len(line.text) + 1
    if part:
        yield part


def _make_chunks(
    doc_id: str,
    base_id: str,
    lines: list[_PageLine],
    *,
    article: str | None,
    heading: str | None,
    lead: str | None = None,
) -> Iterator[Chunk]:
    """Build one chunk per part. ``lead`` (an article title) is repeated at the top of each part."""
    parts = list(_split_long(lines))
    for index, part in enumerate(parts, start=1):
        body = "\n".join(line.text for line in part)
        text = f"{lead}\n{body}" if lead and (index > 1 or part[0].text != lead) else body
        chunk_id = base_id if len(parts) == 1 else f"{base_id}-p{index}"
        yield Chunk(
            id=chunk_id,
            doc_id=doc_id,
            text=text,
            page_start=part[0].page,
            page_end=part[-1].page,
            article=article,
            heading=heading,
        )


def chunk_law(doc_id: str, pages: list[Page]) -> list[Chunk]:
    """Split a law into one chunk per article.

    Text before the first article (a decree's preamble) becomes its own chunk. Parts and
    chapters (الباب / الفصل) and the title line that follows each are kept as the heading of the
    articles under them.
    """
    lines = content_lines(pages)
    chunks: list[Chunk] = []
    divisions: dict[str, str] = {}  # "الباب" or "الفصل" -> "الباب الثاني: title"
    current: list[_PageLine] = []
    article: str | None = None
    article_heading: str | None = None  # the divisions in force when the article began
    used_ids: Counter[str] = Counter()
    expect_title_for: str | None = None

    def flush() -> None:
        if not current:
            return
        base = f"{doc_id}:art-{article}" if article else f"{doc_id}:preamble"
        used_ids[base] += 1
        if used_ids[base] > 1:  # e.g. decree article 1 and law article 1 share a label
            base = f"{base}-{used_ids[base]}"
        chunks.extend(_make_chunks(doc_id, base, current, article=article, heading=article_heading))

    for line in lines:
        match = _ARTICLE.match(line.text)
        if match:
            flush()
            article = (match.group("ar") or match.group("en")).translate(_ARABIC_DIGITS)
            article_heading = " › ".join(divisions.values()) or None
            current, expect_title_for = [line], None
            continue
        if _DIVISION.match(line.text):
            kind = line.text.split()[0]
            if kind in ("الباب", "part", "Part"):
                divisions.clear()
            divisions[kind] = line.text
            expect_title_for = kind
            continue
        if expect_title_for is not None and len(line.text) <= 80:
            divisions[expect_title_for] = f"{divisions[expect_title_for]}: {line.text}"
            expect_title_for = None
            continue
        expect_title_for = None
        current.append(line)
    flush()
    return chunks
