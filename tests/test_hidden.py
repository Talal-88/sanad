from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pymupdf

from sanad.extract import extract_pages
from sanad.hidden import HiddenText

WHITE = (1, 1, 1)
Draw = Callable[[pymupdf.Page], None]


def _texts(tmp_path: Path, *steps: Draw) -> list[str]:
    """Draw a page step by step, in order, and return the text extraction reads from it."""
    path = tmp_path / "page.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    for step in steps:
        step(page)
    doc.save(path)
    doc.close()
    [extracted] = extract_pages(path)
    return [line.text for line in extracted.lines]


def _text(words: str, y: float = 100) -> Draw:
    def draw(page: pymupdf.Page) -> None:
        page.insert_text((72, y), words, fontsize=11)

    return draw


def _box(rect: tuple[float, float, float, float], fill_opacity: float = 1.0) -> Draw:
    def draw(page: pymupdf.Page) -> None:
        page.draw_rect(rect, color=None, fill=WHITE, fill_opacity=fill_opacity)

    return draw


def _raw(ops: bytes) -> Draw:
    """Append operators to the page's content stream, which drawing text has made. PDF
    coordinates: the origin is at the bottom left."""

    def draw(page: pymupdf.Page) -> None:
        doc = page.parent
        xref = page.get_contents()[-1]
        doc.update_stream(xref, doc.xref_stream(xref) + b"\n" + ops + b"\n")

    return draw


COVER = (60, 80, 300, 110)
"""A box around the text drawn at y = 100."""


def test_text_under_a_box_drawn_later_is_left_out(tmp_path: Path) -> None:
    texts = _texts(tmp_path, _text("Old heading"), _box(COVER), _text("Body text", y=200))
    assert texts == ["Body text"]


def test_text_drawn_on_the_box_is_kept(tmp_path: Path) -> None:
    assert _texts(tmp_path, _box(COVER), _text("Heading")) == ["Heading"]


def test_a_box_over_part_of_the_text_hides_nothing(tmp_path: Path) -> None:
    assert _texts(tmp_path, _text("Heading"), _box((60, 80, 90, 110))) == ["Heading"]


def test_a_see_through_box_hides_nothing(tmp_path: Path) -> None:
    assert _texts(tmp_path, _text("Heading"), _box(COVER, fill_opacity=0.5)) == ["Heading"]


def test_a_curved_shape_hides_nothing(tmp_path: Path) -> None:
    # Only straight edges are trusted, so doubtful text is kept.
    def circle(page: pymupdf.Page) -> None:
        page.draw_circle((180, 95), 200, color=None, fill=WHITE)

    assert _texts(tmp_path, _text("Heading"), circle) == ["Heading"]


def test_a_panel_drawn_as_lines_hides_text(tmp_path: Path) -> None:
    # English page 16 of Oman Vision 2040: a teal panel with a slanted edge, drawn as lines.
    def panel(page: pymupdf.Page) -> None:
        points = [(0, 0), (500, 0), (400, 300), (0, 300)]
        page.draw_polyline(points, color=None, fill=(0.08, 0.58, 0.72), closePath=True)

    assert _texts(tmp_path, _text("Hidden paragraph"), panel) == []


def test_a_clip_that_leaves_the_text_out_keeps_it(tmp_path: Path) -> None:
    clipped = _raw(b"q 0 0 10 10 re W n 1 1 1 rg 0 0 595 842 re f Q")
    assert _texts(tmp_path, _text("Heading"), clipped) == ["Heading"]


def test_a_clip_around_the_text_still_hides_it(tmp_path: Path) -> None:
    clipped = _raw(b"q 0 0 595 842 re W n 1 1 1 rg 0 0 595 842 re f Q")
    assert _texts(tmp_path, _text("Heading"), clipped) == []


def test_the_current_copy_over_an_old_one_is_read_once(tmp_path: Path) -> None:
    # Arabic page 21: an older copy of the page sits under the current one, in the same place.
    texts = _texts(tmp_path, _text("Heading A"), _box(COVER), _text("Heading B"))
    assert texts == ["Heading B"]


def _chars(*origins: tuple[float, float]) -> list[dict[str, object]]:
    return [{"c": "x", "origin": origin} for origin in origins]


def test_a_mark_the_trace_does_not_report_goes_with_its_letter() -> None:
    hidden = HiddenText(Counter({(10.0, 50.0): 1}), {(30.0, 50.0)})
    chars = _chars((10.0, 50.0), (12.3, 49.0), (30.0, 50.0), (31.1, 49.0))
    assert [c["origin"] for c in hidden.visible(chars)] == [(30.0, 50.0), (31.1, 49.0)]


def test_where_visible_text_shares_a_place_only_the_first_characters_go() -> None:
    hidden = HiddenText(Counter({(10.0, 50.0): 1}), {(10.0, 50.0)})
    assert len(hidden.visible(_chars((10.0, 50.0), (10.0, 50.0)))) == 1
