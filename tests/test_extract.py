from conftest import MakePdf
from sanad.extract import extract_pages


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
