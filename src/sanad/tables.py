"""Rebuild tables whose cells a PDF draws one box at a time, as one line per row.

The indicator tables in the Vision documents draw a box behind each column header
("Baseline Values", "2030 Target", "2040 Target") and a box behind each indicator name.
Read in drawing order, their text comes out column by column: every indicator name, then
every baseline value, then every target, so a value ends up far from what it measures.
Each row becomes one line instead:

    Global Innovation Index | Baseline Values: Value: 32.8 (0 – 100) Rank: 69/127 (2018) |
    2030 Target: Value > 41.19 or Top 40 Countries | 2040 Target: Value > 51.98 or Top 20 …

A value then keeps its indicator and its column wherever the text is later split. Text set
across several columns names every column it reaches into:
"2030 Target, 2040 Target: Does not Exceed 60%".

A table is recognised from the drawn boxes, not from its wording: a header of at least two
boxes side by side at the same height; below it and beside the columns, a stack of at least
two boxes with the same left and right edges, one per row; and values under the columns in
at least two of those rows. Every one of those boxes is a strip, clearly wider than it is
tall: the diagram of the twelve national priorities also has boxes in rows and columns, but
they are about as tall as they are wide. Text spacing alone is not enough to find a table:
in the Arabic tables one row's text ends two points above the next row's.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from sanad.layout import Line, Rect

SLACK = 2.0
"""Points by which boxes drawn to line up may differ."""
MIN_COLUMNS = 2
MIN_ROWS = 2
"""Rows with values a table needs; boxes arranged in a diagram have none."""
STRIP = 1.5
"""How many times wider than tall a box must be to be a table cell."""
SEPARATOR = " | "


@dataclass(frozen=True)
class Column:
    name: str
    box: Rect


@dataclass(frozen=True)
class Table:
    columns: tuple[Column, ...]
    """In reading order: left to right, or right to left when the row names are on the right."""
    rows: tuple[Rect, ...]
    """The box behind each row's name, top to bottom."""
    right_to_left: bool


@dataclass(frozen=True)
class _Row:
    label: list[int]
    cells: list[tuple[str, list[int]]]
    """(column names, line indices) in reading order."""


def find_tables(lines: Sequence[Line], boxes: Sequence[Rect]) -> list[Table]:
    """Find the tables on a page from its filled boxes and the text inside them."""
    text_boxes = _distinct(
        [
            b
            for b in boxes
            if b.width >= STRIP * b.height and any(b.contains(ln.bbox.center) for ln in lines)
        ]
    )
    headers = list(_groups(text_boxes, by_rows=True))
    tables: list[Table] = []
    for stack in _groups(text_boxes, by_rows=False):
        rows = sorted(stack, key=lambda b: b.y0)
        # The nearest header above the stack, with all its columns on one side of it.
        above = [h for h in headers if max(b.y1 for b in h) <= rows[0].y0 + SLACK]
        for header in sorted(above, key=lambda h: -max(b.y1 for b in h)):
            if all(b.x0 >= rows[0].x1 - SLACK for b in header):
                right_to_left = False
            elif all(b.x1 <= rows[0].x0 + SLACK for b in header):
                right_to_left = True
            else:
                continue
            ordered = sorted(header, key=lambda b: b.x0, reverse=right_to_left)
            columns = tuple(Column(_text_in(lines, b, right_to_left), b) for b in ordered)
            table = Table(columns, tuple(rows), right_to_left)
            if sum(bool(row.cells) for row in _rows(lines, table)) >= MIN_ROWS:
                tables.append(table)
            break
    return tables


def rebuild_tables(lines: Sequence[Line], boxes: Sequence[Rect]) -> list[Line]:
    """Replace the text of each table on the page with one line per row.

    The rows take the place of the table's first line; lines outside the table, such as a
    note under it, stay where they were.
    """
    out = list(lines)
    for table in find_tables(lines, boxes):
        out = _rebuild(out, table)
    return out


def _rebuild(lines: list[Line], table: Table) -> list[Line]:
    used = {i for column in table.columns for i in _inside(lines, column.box)}
    rebuilt: list[Line] = []
    for box, row in zip(table.rows, _rows(lines, table), strict=True):
        parts = [_joined(lines, row.label, table.right_to_left)]
        bbox = box
        for names, cell in row.cells:
            parts.append(f"{names}: {_joined(lines, cell, table.right_to_left)}")
            for i in cell:
                bbox = bbox.union(lines[i].bbox)
            used.update(cell)
        used.update(row.label)
        size = min((lines[i].font_size for i in row.label), default=0.0)
        rebuilt.append(Line(SEPARATOR.join(p for p in parts if p), size, False, bbox))
    out: list[Line] = []
    for i, line in enumerate(lines):
        if i in used:
            out.extend(rebuilt)
            rebuilt = []
            continue
        out.append(line)
    return out


def _rows(lines: Sequence[Line], table: Table) -> list[_Row]:
    """Each row's name and its values, grouped by the columns they are set in."""
    taken = {i for column in table.columns for i in _inside(lines, column.box)}
    out = []
    for box in table.rows:
        label = _inside(lines, box)
        level = [
            i
            for i, line in enumerate(lines)
            if i not in taken
            and i not in label
            and box.y0 - SLACK <= line.bbox.center[1] <= box.y1 + SLACK
            and _spanned(line.bbox, table.columns)
        ]
        cells = []
        for group in _cells(lines, level, table.columns):
            spanned = sorted({c for i in group for c in _spanned(lines[i].bbox, table.columns)})
            names = ", ".join(table.columns[c].name for c in spanned)
            cells.append((spanned[0], names, group))
        out.append(_Row(label, [(names, group) for _, names, group in sorted(cells)]))
        taken.update(label, *(group for _, _, group in cells))
    return out


def _spanned(bbox: Rect, columns: Sequence[Column]) -> list[int]:
    """The columns this text is set in: every column it reaches into.

    Text in a merged cell is not always centred on it ("New Indicator, under development"
    sits over the middle column on some pages and across all three on others), but it
    always crosses the gaps between the columns it belongs to.
    """
    return [c for c, column in enumerate(columns) if _across(bbox, column.box)]


def _cells(
    lines: Sequence[Line], indices: Sequence[int], columns: Sequence[Column]
) -> list[list[int]]:
    """Group a row's value lines into cells, directly or through each other.

    Two lines share a cell when they are set in the same columns, as the lines of one cell
    are, or when they overlap horizontally, as text set across several columns does with
    its shorter last line.
    """

    def together(i: int, j: int) -> bool:
        a, b = lines[i].bbox, lines[j].bbox
        return _across(a, b) or _spanned(a, columns) == _spanned(b, columns)

    groups: list[list[int]] = []
    for i in indices:
        joined = [g for g in groups if any(together(i, j) for j in g)]
        merged = [i, *(j for g in joined for j in g)]
        groups = [g for g in groups if g not in joined] + [sorted(merged)]
    return groups


def _across(a: Rect, b: Rect) -> bool:
    return a.x0 < b.x1 - SLACK and b.x0 < a.x1 - SLACK


def _inside(lines: Sequence[Line], box: Rect) -> list[int]:
    return [i for i, line in enumerate(lines) if box.contains(line.bbox.center, SLACK)]


def _joined(lines: Sequence[Line], indices: Sequence[int], right_to_left: bool) -> str:
    """The text of these lines top to bottom, side by side lines in reading order."""

    def key(i: int) -> tuple[float, float]:
        box = lines[i].bbox
        return round(box.y0), -box.x1 if right_to_left else box.x0

    return " ".join(lines[i].text.strip() for i in sorted(indices, key=key) if lines[i].text)


def _text_in(lines: Sequence[Line], box: Rect, right_to_left: bool) -> str:
    return _joined(lines, _inside(lines, box), right_to_left)


def _distinct(boxes: Sequence[Rect]) -> list[Rect]:
    """Drop boxes drawn twice in the same place."""
    out: list[Rect] = []
    for box in boxes:
        if not any(box.near(other, SLACK) for other in out):
            out.append(box)
    return out


def _groups(boxes: Sequence[Rect], *, by_rows: bool) -> Iterator[list[Rect]]:
    """Boxes side by side with the same top and bottom (``by_rows``), or stacked with the
    same left and right edges, that do not overlap each other."""
    minimum = MIN_COLUMNS if by_rows else MIN_ROWS
    remaining = list(boxes)
    while remaining:
        first = remaining.pop(0)
        group = [first]
        for box in list(remaining):
            aligned = (
                abs(box.y0 - first.y0) <= SLACK and abs(box.y1 - first.y1) <= SLACK
                if by_rows
                else abs(box.x0 - first.x0) <= SLACK and abs(box.x1 - first.x1) <= SLACK
            )
            if aligned and not any(_overlap(box, other) for other in group):
                group.append(box)
                remaining.remove(box)
        if len(group) >= minimum:
            yield group


def _overlap(a: Rect, b: Rect) -> bool:
    down = a.y0 < b.y1 - SLACK and b.y0 < a.y1 - SLACK
    return _across(a, b) and down
