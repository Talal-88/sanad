from pathlib import Path
from typing import Any

import pymupdf

from conftest import MakePdf
from sanad.extract import _lines_from_dict, extract_pages


def test_extracts_pages_in_order_with_numbers(make_pdf: MakePdf) -> None:
    path = make_pdf([[("First page", 11, False)], [("Second page", 11, False)]])
    pages = extract_pages(path)
    assert [p.number for p in pages] == [1, 2]
    assert pages[0].text == "First page"
    assert pages[1].text == "Second page"
    assert not any(p.ocr for p in pages)


def test_keeps_font_size_and_bold_hints(make_pdf: MakePdf) -> None:
    path = make_pdf([[("1. Attendance", 16, True), ("Students must attend.", 11, False)]])
    [page] = extract_pages(path)
    heading, body = page.lines
    assert heading.bold and heading.font_size == 16
    assert not body.bold and body.font_size == 11


def test_blank_page_has_no_lines(make_pdf: MakePdf) -> None:
    [page] = extract_pages(make_pdf([[]]))
    assert page.lines == []
    assert page.text == ""


def test_skips_listed_pages(make_pdf: MakePdf) -> None:
    path = make_pdf([[("Cover", 11, False)], [("Body", 11, False)], [("Logos", 11, False)]])
    pages = extract_pages(path, skip={1, 3})
    assert [(p.number, p.text) for p in pages] == [(2, "Body")]


def test_lines_keep_their_position_and_pages_their_size(make_pdf: MakePdf) -> None:
    [page] = extract_pages(make_pdf([[("First line", 11, False), ("Second line", 11, False)]]))
    first, second = page.lines
    assert 70 <= first.bbox.x0 <= 74
    assert first.bbox.y1 <= second.bbox.y0
    assert (page.width, page.height) == (595, 842)


def test_text_drawn_twice_in_the_same_place_is_read_once(tmp_path: Path) -> None:
    path = tmp_path / "twice.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Baseline Values", fontsize=11)
    page.insert_text((73, 101), "Baseline Values", fontsize=11)  # a shadow, 1 pt off
    page.insert_text((72, 300), "Baseline Values", fontsize=11)  # the same words elsewhere
    doc.save(path)
    doc.close()
    [extracted] = extract_pages(path)
    assert [line.text for line in extracted.lines] == ["Baseline Values", "Baseline Values"]


def _raw_line(*pieces: tuple[str, float]) -> dict[str, Any]:
    """A ``rawdict`` line of 8 pt characters, 4 pt wide, each piece starting at its x."""
    chars = [
        {"c": ch, "origin": (x + 4 * i, 110.0), "bbox": (x + 4 * i, 100.0, x + 4 * i + 4, 110.0)}
        for text, x in pieces
        for i, ch in enumerate(text)
    ]
    span = {"size": 8.0, "flags": 0, "chars": chars}
    return {"blocks": [{"type": 0, "lines": [{"bbox": (0, 100, 600, 110), "spans": [span]}]}]}


def test_a_line_is_split_where_wide_space_separates_table_cells() -> None:
    lines = _lines_from_dict(_raw_line(("-", 300.0), ("By 2022", 400.0)))
    assert [(line.text, line.bbox.x0) for line in lines] == [("-", 300.0), ("By 2022", 400.0)]


def test_ordinary_word_spacing_does_not_split_a_line() -> None:
    # Justified text: two font sizes of space after the space character.
    lines = _lines_from_dict(_raw_line(("Value: ", 300.0), ("32.8", 344.0)))
    assert [line.text for line in lines] == ["Value: 32.8"]


def test_a_table_drawn_as_boxes_is_read_row_by_row(tmp_path: Path) -> None:
    path = tmp_path / "table.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    grey, teal = (0.9, 0.9, 0.9), (0.2, 0.7, 0.8)
    for box in ((250, 100, 370, 130), (375, 100, 465, 130), (470, 100, 560, 130)):
        page.draw_rect(box, color=None, fill=grey)
    for box in ((20, 140, 240, 175), (20, 185, 240, 220)):
        page.draw_rect(box, color=None, fill=teal)
    # Written column by column, as the Vision documents store their tables.
    for x, y, text in [
        (262, 119, "Baseline Values"),
        (390, 119, "2030 Target"),
        (485, 119, "2040 Target"),
        (30, 160, "Innovation Index"),
        (30, 205, "Oil Share of GDP"),
        (262, 160, "32.8"),
        (262, 205, "39%"),
        (390, 160, "41.19"),
        (390, 205, "16.1%"),
        (485, 160, "51.98"),
        (485, 205, "8.4%"),
    ]:
        page.insert_text((x, y), text, fontsize=9)
    doc.save(path)
    doc.close()
    [extracted] = extract_pages(path)
    assert [line.text for line in extracted.lines] == [
        "Innovation Index | Baseline Values: 32.8 | 2030 Target: 41.19 | 2040 Target: 51.98",
        "Oil Share of GDP | Baseline Values: 39% | 2030 Target: 16.1% | 2040 Target: 8.4%",
    ]
