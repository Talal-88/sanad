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
MIN_CHARS = 200
"""Shorter policy sections are merged with the next one."""

_ARABIC_DIGITS = str.maketrans({chr(0x0660 + i): str(i) for i in range(10)})
_PAGE_NUMBER = re.compile(r"^[\s\-–—|]*(page\s*)?[0-9٠-٩]+[\s\-–—|]*$", re.IGNORECASE)

# "المادة ( 38 )", "المادة (13)", "المادة الأولى", "Article 38"
_ARTICLE = re.compile(
    r"^(?:المادة\s*\(?\s*(?P<ar>[0-9٠-٩]+|[ء-ي]+(?:\s[ء-ي]+)?)\s*\)?"
    r"|article\s*\(?\s*(?P<en>\d+)\s*\)?)\s*[:.]?$",
    re.IGNORECASE,
)
# Table-of-contents entries: "Section 2. Academic Rules ........ 18"
_TOC_ENTRY = re.compile(r"(?:\.\s?){4,}\s*[0-9٠-٩]+\s*$")
# "1.25 Visitors to Campus", "ix. Textbooks", "2) Fees", "A. General"
_NUMBERED = re.compile(r"^(?:\d+(?:\.\d+)*\.?|[ivxlc]+\.|[A-Z]\.|\d+\))\s+\S", re.IGNORECASE)
MAX_HEADING_CHARS = 90

SHORT_HEADING_LEVELS = 2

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

    @property
    def search_text(self) -> str:
        """What gets embedded and keyword-indexed: the heading gives a passage its context."""
        return f"{self.heading}\n{self.text}" if self.heading else self.text

    @property
    def citation(self) -> str:
        """Short reference: "vision-2040-ar, pp. 30-31", or "law, Article 38, p. 18" for laws."""
        parts = [self.doc_id]
        if self.article:
            parts.append(f"Article {self.article}")
        if self.page_start == self.page_end:
            parts.append(f"p. {self.page_start}")
        else:
            parts.append(f"pp. {self.page_start}-{self.page_end}")
        return ", ".join(parts)

    @property
    def short_heading(self) -> str | None:
        """The last levels of the heading path, which name the topic.

        Full paths average 212 characters in the Vision corpus, a fifth of the text; the last
        two levels say what a passage is about in about half that.
        """
        if not self.heading:
            return None
        return " › ".join(self.heading.split(" › ")[-SHORT_HEADING_LEVELS:])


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
            if (
                not text
                or _PAGE_NUMBER.match(text)
                or _TOC_ENTRY.search(text)
                or text in boilerplate
            ):
                continue
            out.append(_PageLine(page.number, text, line.font_size, line.bold))
    return out


def body_font_size(lines: list[_PageLine]) -> float:
    """The font size that carries the most text: the size of ordinary body text."""
    weight: Counter[float] = Counter()
    for line in lines:
        weight[line.font_size] += len(line.text)
    return weight.most_common(1)[0][0] if weight else 0.0


def is_heading(line: _PageLine, body_size: float) -> bool:
    """A short line set larger than the body text, or a bold numbered line like "1.25 Fees"."""
    text = line.text
    if len(text) > MAX_HEADING_CHARS or text.endswith((".", "،", ",", ";", ":")):
        return False
    if sum(ch.isalpha() for ch in text) < 3:
        return False
    if line.font_size >= body_size + 1.5:
        return True
    return line.bold and line.font_size >= body_size and bool(_NUMBERED.match(text))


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


def chunk_sections(doc_id: str, pages: list[Page]) -> list[Chunk]:
    """Split a policy or strategy document into one chunk per section.

    Headings are found by font size and numbering (see :func:`is_heading`). Their nesting
    follows font size: a heading closes every open heading of the same or a smaller size, so
    "Section 2 › 2.1 Attendance" is recovered without relying on numbering. A heading set over
    two lines is joined. Headings with no text under them only add context to the next one.
    """
    lines = content_lines(pages)
    body_size = body_font_size(lines)
    lines = _drop_index_pages(lines, body_size)
    chunks: list[Chunk] = []
    stack: list[tuple[float, str]] = []  # (font size, heading text), outermost first
    leaf: _PageLine | None = None
    current: list[_PageLine] = []
    count = 0

    def flush() -> None:
        nonlocal count
        if not current:
            return
        count += 1
        path = " › ".join(text for _, text in stack) or None
        lead = stack[-1][1] if stack else None
        chunks.extend(
            _make_chunks(
                doc_id, f"{doc_id}:s{count:03d}", current, article=None, heading=path, lead=lead
            )
        )

    for line in lines:
        if not is_heading(line, body_size):
            current.append(line)
            continue
        joins_previous = (
            leaf is not None
            and not current
            and leaf.page == line.page
            and leaf.font_size == line.font_size
            and stack
        )
        if joins_previous:
            size, text = stack.pop()
            stack.append((size, f"{text} {line.text}"))
        else:
            flush()
            current = []
            while stack and stack[-1][0] <= line.font_size:
                stack.pop()
            stack.append((line.font_size, line.text))
        leaf = line
    flush()
    return _merge_small(chunks)


def _drop_index_pages(lines: list[_PageLine], body_size: float) -> list[_PageLine]:
    """Drop pages that are mostly heading-sized lines: an index without dot leaders."""
    by_page: dict[int, list[_PageLine]] = {}
    for line in lines:
        by_page.setdefault(line.page, []).append(line)
    index_pages = {
        page
        for page, page_lines in by_page.items()
        if (heads := sum(is_heading(ln, body_size) for ln in page_lines)) >= 6
        and heads >= 0.6 * len(page_lines)
    }
    return [line for line in lines if line.page not in index_pages]


def _merge_small(chunks: list[Chunk]) -> list[Chunk]:
    """Merge a chunk shorter than MIN_CHARS into the next one when they fit together.

    Infographic pages break into many headed boxes of a few words each; alone, each is too
    short to retrieve well.
    """
    merged: list[Chunk] = []
    for chunk in chunks:
        prev = merged[-1] if merged else None
        if (
            prev is not None
            and len(prev.text) < MIN_CHARS
            and len(prev.text) + len(chunk.text) < MAX_CHARS
            and chunk.page_start <= prev.page_end + 1
        ):
            merged[-1] = Chunk(
                id=prev.id,
                doc_id=prev.doc_id,
                text=f"{prev.text}\n{chunk.text}",
                page_start=prev.page_start,
                page_end=chunk.page_end,
                article=None,
                heading=prev.heading,
            )
        else:
            merged.append(chunk)
    return merged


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
