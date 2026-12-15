"""Find text that a page draws and then paints over.

Designed pages sometimes keep text that is no longer meant to be read: an old heading under a
white box, an older copy of the page drawn under the current one, or a paragraph in the other
language under the page's background panel. The text layer still holds it, so extraction
would read it as if it were on the page.

PyMuPDF numbers everything a page draws in one sequence, text and shapes alike. A text span is
painted over when a shape drawn after it has an opaque fill whose outline contains the span's
box, and every clip in force when the shape is drawn contains the box too. Only straight-edged
outlines are trusted: rectangles, quads and runs of lines. A shape with curves, or one drawn
in a group that fades or blends it, is taken to hide nothing, so doubtful text is kept.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

import pymupdf

Point = tuple[float, float]
Polygon = tuple[Point, ...]
Position = tuple[float, float]
"""A character's origin, rounded to 0.1 pt, as extraction sees it."""

INSET = 0.5
"""Points a span's box is shrunk by before testing it, so text touching a panel's edge counts
as inside it. A box narrower than twice this, such as a mark's, shrinks to its middle."""
_OPAQUE = 0.99


def position(origin: Sequence[float]) -> Position:
    return round(float(origin[0]), 1), round(float(origin[1]), 1)


def _polygon(items: Sequence[Sequence[Any]]) -> Polygon | None:
    """The corners of an outline made of one rectangle, one quad or a run of lines."""
    kinds = [item[0] for item in items]
    if kinds == ["re"]:
        r = pymupdf.Rect(items[0][1])
        return ((r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1))
    if kinds == ["qu"]:
        q = pymupdf.Quad(items[0][1])
        return tuple((p.x, p.y) for p in (q.ul, q.ur, q.lr, q.ll))
    if not kinds or any(kind != "l" for kind in kinds):
        return None
    points = [items[0][1], *(item[2] for item in items)]
    joined = all(
        abs(a[2].x - b[1].x) < 0.01 and abs(a[2].y - b[1].y) < 0.01 for a, b in pairwise(items)
    )
    return tuple((p.x, p.y) for p in points) if joined else None


def _inside(point: Point, polygon: Polygon) -> bool:
    """Even-odd test: does a ray from the point cross the outline an odd number of times?"""
    x, y = point
    inside = False
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1], strict=True):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
    return inside


def _contains(polygon: Polygon, box: pymupdf.Rect) -> bool:
    dx = min(INSET, max(box.width, 0.0) / 2)
    dy = min(INSET, max(box.height, 0.0) / 2)
    x0, y0, x1, y1 = box.x0 + dx, box.y0 + dy, box.x1 - dx, box.y1 - dy
    return all(_inside(corner, polygon) for corner in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))


@dataclass(frozen=True)
class _Cover:
    seqno: int
    outline: Polygon
    clips: tuple[Polygon, ...]

    def hides(self, seqno: int, box: pymupdf.Rect) -> bool:
        return (
            seqno < self.seqno
            and _contains(self.outline, box)
            and all(_contains(clip, box) for clip in self.clips)
        )


@dataclass(frozen=True)
class _Open:
    """A clip or group in force for what is drawn at a deeper level."""

    level: int
    clip: Polygon | None = None
    trusted: bool = True
    """False for a clip with curves, or a group that fades or blends what it holds."""


def _covers(page: pymupdf.Page) -> list[_Cover]:
    """Opaque fills with straight edges, each with the clips in force when it is drawn."""
    covers: list[_Cover] = []
    stack: list[_Open] = []
    for drawing in page.get_drawings(extended=True):
        level = int(drawing["level"])
        while stack and stack[-1].level >= level:
            stack.pop()
        if drawing["type"] == "clip":
            clip = _polygon(drawing["items"])
            stack.append(_Open(level, clip, clip is not None))
            continue
        if drawing["type"] == "group":
            opacity = drawing.get("opacity")
            blend = drawing.get("blendmode")
            faded = opacity is not None and opacity < _OPAQUE
            stack.append(_Open(level, trusted=not faded and blend in (None, "Normal")))
            continue
        fill_opacity = drawing.get("fill_opacity")
        if drawing.get("fill") is None or (fill_opacity is not None and fill_opacity < _OPAQUE):
            continue
        outline = _polygon(drawing["items"])
        if outline is None or not all(entry.trusted for entry in stack):
            continue
        clips = tuple(entry.clip for entry in stack if entry.clip is not None)
        covers.append(_Cover(int(drawing["seqno"]), outline, clips))
    return covers


class HiddenText:
    """The characters of one page that something drawn later paints over.

    Pass each span of the page through :meth:`visible` once, in drawing order. Where only
    hidden text is drawn, every character goes. A visible character can sit where a hidden one
    does, such as the current copy of a heading drawn over an older one. It is drawn after the
    cover (or the cover would hide it too), so there only as many characters go as were
    hidden, the first ones seen. A character at a position the trace does not report, such as
    a mark PyMuPDF places apart from its letter, goes with the character before it.
    """

    def __init__(
        self, hidden: Counter[Position] | None = None, visible: AbstractSet[Position] = frozenset()
    ) -> None:
        self._left: Counter[Position] = Counter(hidden or {})
        self._visible = visible

    def _hides(self, key: Position) -> bool | None:
        if key not in self._visible:
            return True if key in self._left else None
        if self._left[key] > 0:
            self._left[key] -= 1
            return True
        return False

    def visible(self, chars: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
        """The characters of one span, in order, that are not painted over."""
        kept: list[Mapping[str, Any]] = []
        hidden = False
        for char in chars:
            verdict = self._hides(position(char["origin"]))
            hidden = hidden if verdict is None else verdict
            if not hidden:
                kept.append(char)
        return kept


def hidden_text(page: pymupdf.Page) -> HiddenText:
    """Find the text on the page that something drawn later paints over."""
    covers = _covers(page)
    if not covers:
        return HiddenText()
    hidden: Counter[Position] = Counter()
    visible: set[Position] = set()
    for span in page.get_texttrace():
        box = pymupdf.Rect(span["bbox"])
        seqno = int(span["seqno"])
        positions = [position(char[2]) for char in span["chars"]]
        if any(cover.hides(seqno, box) for cover in covers):
            hidden.update(positions)
        else:
            visible.update(positions)
    return HiddenText(hidden, visible)
