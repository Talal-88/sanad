"""Split extracted documents into chunks that each carry their own citation.

A chunk is the unit Sanad retrieves and cites: its text, the pages it spans, and where it sits
in the document (the article of a law, or the heading of a policy section).
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace

from sanad.extract import Line, Page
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

HEADING_TOLERANCE = 2.0
"""Points within which two heading sizes count as the same level. Designed documents set
sibling headings in slightly different sizes: 22, 24 and 26 pt for the Arabic priorities."""
PAGE_BODY_CHARS = 200
"""A page with at least this much text measures its own body size; the English Vision
document sets whole pages of body text in 11 pt where most of it is 9 pt."""
LABEL_PAGES = 3
"""A heading repeated on this many pages is a label, such as "Performance Indicators"."""
RUNNING_PAGES = 3
"""A line in the page margins repeated on this many pages is a running header or footer."""
MARGIN = 0.08
"""Share of the page height, at the top and at the bottom, that holds headers and footers."""
MAX_HEADING_BLOCK_CHARS = 300
"""A heading set over several lines is at most this long; a longer block is a paragraph set
in a large font, such as the Arabic quotation on page 16 of the English Vision document."""
_DIGITS = re.compile(r"[0-9٠-٩]+")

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

        In the Vision corpus the last two levels name a priority, with its strategic direction,
        and the part of it a passage comes from ("… › Performance Indicators"). They average
        135 characters, against 161 for the full path, which also names the chapter.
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
    top: float = 0.0
    bottom: float = 0.0
    """Vertical position on the page; both 0 when unknown."""
    left: float = 0.0
    right: float = 0.0
    joined: bool = False
    """The lines of one heading, joined (see :func:`_heading_blocks`)."""
    carries_on: bool = False
    """Finishes the phrase of the line set just above it (see :func:`_carry_on`)."""


@dataclass(frozen=True)
class _Heading:
    size: float
    text: str
    label: bool = False


def _shape(text: str) -> str:
    """The text with every number replaced, so "Page 12" and "Page 13" match."""
    return _DIGITS.sub("#", text)


def _in_margin(line: Line, page: Page) -> bool:
    if page.height <= 0 or line.bbox.y1 <= 0:
        return False
    return line.bbox.y1 <= MARGIN * page.height or line.bbox.y0 >= (1 - MARGIN) * page.height


def _running(pages: list[Page]) -> set[str]:
    """Running headers and footers: lines in the page margins that repeat, numbers aside, on
    RUNNING_PAGES pages or more. Catches a footer with the page number set into it."""
    seen: Counter[str] = Counter()
    for page in pages:
        seen.update({_shape(clean_text(ln.text)) for ln in page.lines if _in_margin(ln, page)})
    return {text for text, count in seen.items() if count >= RUNNING_PAGES}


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
    running = _running(pages)
    out: list[_PageLine] = []
    for page in pages:
        for line in page.lines:
            text = clean_text(line.text)
            if (
                not text
                or _PAGE_NUMBER.match(text)
                or _TOC_ENTRY.search(text)
                or text in boilerplate
                or (_in_margin(line, page) and _shape(text) in running)
            ):
                continue
            x0, y0, x1, y1 = line.bbox
            out.append(_PageLine(page.number, text, line.font_size, line.bold, y0, y1, x0, x1))
    return out


def body_font_size(lines: list[_PageLine]) -> float:
    """The font size that carries the most text: the size of ordinary body text."""
    weight: Counter[float] = Counter()
    for line in lines:
        weight[line.font_size] += len(line.text)
    return weight.most_common(1)[0][0] if weight else 0.0


def page_body_sizes(lines: list[_PageLine]) -> dict[int, float]:
    """The body size of each page: its own when it has PAGE_BODY_CHARS of text, otherwise
    the document's. A page of short headings or captions has no body text to measure."""
    document = body_font_size(lines)
    by_page: defaultdict[int, list[_PageLine]] = defaultdict(list)
    for line in lines:
        by_page[line.page].append(line)
    return {
        page: body_font_size(page_lines)
        if sum(len(ln.text) for ln in page_lines) >= PAGE_BODY_CHARS
        else document
        for page, page_lines in by_page.items()
    }


def is_heading(line: _PageLine, body_size: float) -> bool:
    """A short line set larger than the body text, or a bold numbered line like "1.25 Fees"."""
    if line.joined:
        return True
    text = line.text
    if len(text) > MAX_HEADING_CHARS or text.endswith((".", "،", ",", ";", ":")):
        return False
    if sum(ch.isalpha() for ch in text) < 3:
        return False
    if line.font_size >= body_size + 1.5:
        return True
    return (
        line.bold
        and line.font_size >= body_size
        and not line.carries_on
        and bool(_NUMBERED.match(text))
    )


def _carry_on(lines: list[_PageLine], body: dict[int, float]) -> list[_PageLine]:
    """Mark each bold numbered line that finishes the phrase of the line just above it.

    In a figure, "Value > 51.98 / or Top / 20 Countries" is one phrase set over three lines,
    and its last line would read as a numbered heading like "1.25 Fees". A heading starts
    its own text, so a line that starts within a line's spacing under another, overlapping it
    horizontally, carries on that line unless it ends a sentence or is a heading itself.
    """
    by_page: defaultdict[int, list[_PageLine]] = defaultdict(list)
    for line in lines:
        if line.bottom > 0:
            by_page[line.page].append(line)

    def under(above: _PageLine, line: _PageLine) -> bool:
        return (
            above.top < line.top <= above.bottom + 0.6 * line.font_size
            and line.left < above.right
            and above.left < line.right
            and not above.text.endswith((".", "!", "?", ":", "؛", "؟"))
            and not is_heading(above, body[line.page])
        )

    return [
        replace(line, carries_on=True)
        if line.bold
        and line.bottom > 0
        and _NUMBERED.match(line.text)
        and any(under(above, line) for above in by_page[line.page] if above is not line)
        else line
        for line in lines
    ]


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

    Headings are found by font size and numbering against the body size of their page (see
    :func:`is_heading`). Their nesting follows font size: a heading closes every open heading
    of about the same or a smaller size, so "Section 2 › 2.1 Attendance" is recovered
    without relying on numbering. Designed documents need a few more rules:

    - A heading set over several lines is joined into one, from the lines' positions (see
      :func:`_heading_blocks`). Headings that follow each other on a page with nothing but
      labels between them, in about the same size, are joined too; so are all the lines of a
      page that holds nothing but a title, and such a title page starts a new part.
    - A heading drawn above all the text before it on its page is read before that text.
    - A heading drawn under all the text after it on its page heads none of it: it is a label
      in a figure, and is read as text (see :func:`_figure_labels`).
    - A heading repeated on several pages ("Performance Indicators", "Objectives") is a
      label wherever its text appears: it names what follows but never holds other headings.
    - A heading that is the document's running header or footer is its name on the cover,
      not a section.

    Headings with no text under them only add context to the next one.
    """
    lines = content_lines(pages)
    body = page_body_sizes(lines)
    lines = _carry_on(lines, body)
    lines = _drop_index_pages(lines, body)
    labels = _labels(lines, body)
    lines = _heading_blocks(lines, body, labels)
    lines = _headings_first(lines, body, labels)
    heads = [line.text in labels or is_heading(line, body[line.page]) for line in lines]
    for i in _figure_labels(lines, heads):
        heads[i] = False
    title_pages = _title_pages(lines, heads)
    furniture = {_shape(text) for text in _boilerplate(pages) | _running(pages)}
    chunks: list[Chunk] = []
    stack: list[_Heading] = []  # outermost first
    leaf: _PageLine | None = None  # the last heading line, until text follows it
    current: list[_PageLine] = []
    count = 0

    def flush() -> None:
        nonlocal count
        if not current:
            return
        count += 1
        path = " › ".join(h.text for h in stack) or None
        lead = stack[-1].text if stack else None
        chunks.extend(
            _make_chunks(
                doc_id, f"{doc_id}:s{count:03d}", current, article=None, heading=path, lead=lead
            )
        )

    for line, head in zip(lines, heads, strict=True):
        if line.text in labels:
            # A label keeps ``leaf``: "Strategic Direction" sits between a priority's name and
            # the rest of its heading.
            flush()
            current = []
            while stack and stack[-1].label:
                stack.pop()
            stack.append(_Heading(line.font_size, line.text, label=True))
            continue
        if leaf is not None and _continues(leaf, line, head, line.page in title_pages):
            while stack[-1].label:
                stack.pop()
            top = stack.pop()
            stack.append(_Heading(max(top.size, line.font_size), f"{top.text} {line.text}"))
        elif head:
            flush()
            current = []
            if line.page in title_pages:
                stack.clear()
            while stack and (
                stack[-1].label or stack[-1].size <= line.font_size + HEADING_TOLERANCE
            ):
                stack.pop()
            stack.append(_Heading(line.font_size, line.text))
        else:
            current.append(line)
            leaf = None
            continue
        leaf = line
        if _shape(stack[-1].text) in furniture:
            stack.pop()
            leaf = None
    flush()
    return _merge_small(chunks)


def _continues(leaf: _PageLine, line: _PageLine, head: bool, title_page: bool) -> bool:
    """Whether ``line`` is the next line of the heading that ends with ``leaf``.

    A line that is not a heading on its own, because it ends with a comma, still continues
    a heading set in the same size and weight.
    """
    if line.page != leaf.page or (line.bold != leaf.bold and not title_page):
        return False
    if head:
        return title_page or abs(line.font_size - leaf.font_size) <= HEADING_TOLERANCE
    return line.font_size == leaf.font_size and len(line.text) <= MAX_HEADING_CHARS


def _heading_blocks(
    lines: list[_PageLine], body: dict[int, float], labels: set[str]
) -> list[_PageLine]:
    """Join the lines of each heading set over several lines into one line.

    A heading's lines run down the page one under the other, in the same size and weight,
    but a PDF may store other text between them, and a line that ends with a comma would
    not read as a heading on its own. So the lines are matched by position: same size and
    weight, each starting just under the one before and overlapping it horizontally. The
    joined heading takes the place of its first line. A block longer than
    MAX_HEADING_BLOCK_CHARS is a paragraph in a large font and becomes body text. Lines
    without a position are left as they are.
    """
    by_page: defaultdict[int, list[int]] = defaultdict(list)
    for i, line in enumerate(lines):
        if line.bottom > 0 and line.text not in labels:
            by_page[line.page].append(i)
    joined_at: dict[int, _PageLine] = {}
    drop: set[int] = set()
    for page, found in by_page.items():
        heads = {i for i in found if is_heading(lines[i], body[page])}
        styles = {(lines[i].font_size, lines[i].bold) for i in heads}
        candidates = [
            i
            for i in found
            if i in heads
            or (
                (lines[i].font_size, lines[i].bold) in styles
                and len(lines[i].text) <= MAX_HEADING_CHARS
            )
        ]
        blocks: list[list[int]] = []
        for i in sorted(candidates, key=lambda i: (lines[i].top, i)):
            block = next((b for b in blocks if _next_line(lines[b[-1]], lines[i])), None)
            if block is None:
                blocks.append([i])
            else:
                block.append(i)
        for block in blocks:
            if len(block) < 2 or not heads.intersection(block):
                continue
            parts = [lines[i] for i in block]
            text = " ".join(part.text for part in parts)
            joined_at[min(block)] = _PageLine(
                page,
                text,
                max(part.font_size for part in parts),
                parts[0].bold,
                parts[0].top,
                parts[-1].bottom,
                min(part.left for part in parts),
                max(part.right for part in parts),
                joined=len(text) <= MAX_HEADING_BLOCK_CHARS,
            )
            drop.update(i for i in block if i != min(block))
    return [joined_at.get(i, line) for i, line in enumerate(lines) if i not in drop]


def _next_line(above: _PageLine, line: _PageLine) -> bool:
    """Whether ``line`` is the line set directly under ``above`` in the same style."""
    if (above.font_size, above.bold) != (line.font_size, line.bold):
        return False
    lower = above.top + 0.3 * line.font_size < line.top <= above.bottom + 0.6 * line.font_size
    overlaps = line.left < above.right and above.left < line.right
    return lower and overlaps


def _headings_first(
    lines: list[_PageLine], body: dict[int, float], labels: set[str]
) -> list[_PageLine]:
    """Move a heading drawn above all the text before it on its page to the top of the page.

    Some PDFs store a page's title after its text ("مقدمة" on page 12 of the Arabic Vision
    document). A heading is only moved past text that starts below its first line, so a
    heading at the top of a second column stays after the first column; it may stay after
    other headings and labels.
    """

    def heading(line: _PageLine) -> bool:
        return line.text in labels or is_heading(line, body[line.page])

    out: list[_PageLine] = []
    page_start = 0
    for line in lines:
        if out and out[-1].page != line.page:
            page_start = len(out)
        if line.bottom > 0 and heading(line):
            at = len(out)
            middle = line.top + line.font_size / 2
            while at > page_start and out[at - 1].top >= middle:
                at -= 1
            if all(heading(ln) for ln in out[page_start:at]):
                out.insert(at, line)
                continue
        out.append(line)
    return out


def _figure_labels(lines: list[_PageLine], heads: list[bool]) -> set[int]:
    """Headings drawn under all the text that follows them on their page, in its column.

    A heading sits above the text it heads. On page 14 of the Arabic Vision document the
    four steps of a diagram ("الأولويات الوطنية" … "خطط التنمية الخمسية"), set large and bold,
    are stored before the page's paragraph but drawn under it. A heading with no text after it
    on its page is left alone: its text starts on the next page.
    """
    found: set[int] = set()
    for i, line in enumerate(lines):
        if not heads[i] or line.bottom <= 0:
            continue
        after = []
        for j in range(i + 1, len(lines)):
            if lines[j].page != line.page:
                break
            if not heads[j]:
                after.append(lines[j])
        if after and all(
            0 < other.bottom <= line.top and other.left < line.right and line.left < other.right
            for other in after
        ):
            found.add(i)
    return found


def _labels(lines: list[_PageLine], body: dict[int, float]) -> set[str]:
    """Headings repeated on LABEL_PAGES pages or more."""
    pages: defaultdict[str, set[int]] = defaultdict(set)
    for line in lines:
        if is_heading(line, body[line.page]):
            pages[line.text].add(line.page)
    return {text for text, found in pages.items() if len(found) >= LABEL_PAGES}


def _title_pages(lines: list[_PageLine], heads: list[bool]) -> set[int]:
    """Pages that hold nothing but heading lines: a title or divider page."""
    pages: defaultdict[int, list[bool]] = defaultdict(list)
    for line, head in zip(lines, heads, strict=True):
        pages[line.page].append(head)
    return {page for page, found in pages.items() if all(found)}


def _drop_index_pages(lines: list[_PageLine], body: dict[int, float]) -> list[_PageLine]:
    """Drop pages that are mostly heading-sized lines: an index without dot leaders.

    A page whose other lines hold more text than its headings is not an index, but a page
    with a diagram of labels and a paragraph about it.
    """
    by_page: dict[int, list[_PageLine]] = {}
    for line in lines:
        by_page.setdefault(line.page, []).append(line)
    index_pages = set()
    for page, page_lines in by_page.items():
        heads = [ln for ln in page_lines if is_heading(ln, body[page])]
        head_chars = sum(len(ln.text) for ln in heads)
        other_chars = sum(len(ln.text) for ln in page_lines) - head_chars
        if len(heads) >= 6 and len(heads) >= 0.6 * len(page_lines) and head_chars > other_chars:
            index_pages.add(page)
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
