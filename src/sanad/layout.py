"""Page geometry shared by extraction and table rebuilding.

Coordinates are PDF points with the origin at the top left of the page, as PyMuPDF gives
them: ``y`` grows down the page.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple


class Rect(NamedTuple):
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def center(self) -> tuple[float, float]:
        return (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2

    def contains(self, point: tuple[float, float], slack: float = 0.0) -> bool:
        x, y = point
        return self.x0 - slack <= x <= self.x1 + slack and self.y0 - slack <= y <= self.y1 + slack

    def near(self, other: Rect, slack: float) -> bool:
        """Every edge within ``slack`` of the other's: the same box, drawn slightly apart."""
        return all(abs(a - b) <= slack for a, b in zip(self, other, strict=True))

    def union(self, other: Rect) -> Rect:
        return Rect(
            min(self.x0, other.x0),
            min(self.y0, other.y0),
            max(self.x1, other.x1),
            max(self.y1, other.y1),
        )


NO_RECT = Rect(0.0, 0.0, 0.0, 0.0)
"""The position of a line whose position is unknown, as in hand-built test pages."""


@dataclass(frozen=True)
class Line:
    """One line of text with the hints the chunker uses to spot headings."""

    text: str
    font_size: float
    bold: bool
    bbox: Rect = NO_RECT
