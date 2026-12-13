from sanad.chunk import MAX_CHARS, chunk_law, content_lines
from sanad.extract import Line, Page

HEADER = "الجريدة الرسمية العدد (١٥٠٤)"


def _page(number: int, *texts: str) -> Page:
    return Page(number=number, lines=[Line(t, 19.0, False) for t in texts])


def _law() -> list[Page]:
    return [
        _page(1, HEADER, "مرسوم سلطاني", "رقم 2023/53", "المادة الأولى", "يعمل بالقانون.", "-1-"),
        _page(
            2, HEADER, "قانون العمل", "الباب الأول", "تعريفات وأحكام عامة", "الفصل الأول",
            "تعريفات", "المادة ( 1 )", "في تطبيق أحكام هذا القانون:", "-2-",
        ),
        _page(3, HEADER, "يقصد بالعامل كل شخص طبيعي.", "الفصل الثاني", "أحكام عامة", "المادة (2)",
              "تسري أحكام هذا القانون.", "-3-"),
        _page(4, HEADER, "الباب الثاني", "عقد العمل", "المادة ( ٣٨ )", "يجوز إنهاء العقد.", "-4-"),
    ]  # fmt: skip


def test_drops_running_headers_and_page_numbers() -> None:
    texts = [line.text for line in content_lines(_law())]
    assert HEADER not in texts
    assert not any(t.startswith("-") for t in texts)
    assert "المادة ( 1 )" in texts  # repeated patterns are not boilerplate


def test_one_chunk_per_article_with_preamble() -> None:
    chunks = chunk_law("law", _law())
    assert [c.id for c in chunks] == [
        "law:preamble",
        "law:art-الأولى",
        "law:art-1",
        "law:art-2",
        "law:art-38",
    ]
    assert chunks[0].text == "مرسوم سلطاني\nرقم 2023/53"


def test_article_spanning_pages_keeps_page_range() -> None:
    art1 = chunk_law("law", _law())[2]
    assert art1.article == "1"
    assert (art1.page_start, art1.page_end) == (2, 3)
    assert art1.text.startswith("المادة ( 1 )\nفي تطبيق")
    assert "يقصد بالعامل" in art1.text


def test_heading_tracks_parts_and_chapters() -> None:
    chunks = {c.article: c for c in chunk_law("law", _law())}
    assert chunks["1"].heading == "الباب الأول: تعريفات وأحكام عامة › الفصل الأول: تعريفات"
    assert chunks["2"].heading == "الباب الأول: تعريفات وأحكام عامة › الفصل الثاني: أحكام عامة"
    # a new part resets the chapter
    assert chunks["38"].heading == "الباب الثاني: عقد العمل"


def test_arabic_indic_article_numbers_are_normalised() -> None:
    assert chunk_law("law", _law())[-1].article == "38"


def test_long_article_is_split_into_parts() -> None:
    sentence = "يلتزم صاحب العمل بتوفير وسائل السلامة المهنية للعاملين لديه. " * 3
    pages = [_page(1, "المادة ( 7 )", *[sentence] * 20)]
    chunks = chunk_law("law", pages)
    assert len(chunks) > 1
    assert [c.id for c in chunks][:2] == ["law:art-7-p1", "law:art-7-p2"]
    assert all(c.article == "7" for c in chunks)
    assert all(len(c.text) <= MAX_CHARS + len(sentence) for c in chunks)
