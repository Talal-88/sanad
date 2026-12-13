from sanad.chunk import MIN_CHARS, Chunk, chunk_sections
from sanad.extract import Line, Page

BODY = "Students must follow the attendance policy of the college at all times. " * 4


def H1(text: str) -> Line:
    return Line(text, 14.0, True)


def H2(text: str) -> Line:
    return Line(text, 11.0, True)


def P(text: str = BODY) -> Line:
    return Line(text, 9.0, False)


def _chunks(*pages: list[Line]) -> list[Chunk]:
    return chunk_sections("doc", [Page(number=i, lines=ls) for i, ls in enumerate(pages, 1)])


def test_one_chunk_per_section_with_nested_headings() -> None:
    chunks = _chunks(
        [H1("Section 2. Academic Rules"), H2("2.1 Attendance"), P()],
        [H2("2.2 Dress Code"), P(), H1("Section 3. Programme Plan"), P()],
    )
    assert [c.heading for c in chunks] == [
        "Section 2. Academic Rules › 2.1 Attendance",
        "Section 2. Academic Rules › 2.2 Dress Code",
        "Section 3. Programme Plan",
    ]
    assert [c.page_start for c in chunks] == [1, 2, 2]
    assert chunks[0].text.startswith("2.1 Attendance\nStudents must")
    assert chunks[0].article is None


def test_numbered_bold_line_at_body_size_is_a_heading() -> None:
    chunks = _chunks([Line("1.25 Visitors to Campus", 9.0, True), P()])
    assert chunks[0].heading == "1.25 Visitors to Campus"


def test_bold_table_cell_is_not_a_heading() -> None:
    chunks = _chunks([H2("ix. Textbooks"), P(), Line("Penalty", 9.0, True), P()])
    assert len(chunks) == 1


def test_heading_over_two_lines_is_joined() -> None:
    chunks = _chunks([H1("Section 3. MSc Programme Plan, and"), H1("Course Description"), P()])
    assert chunks[0].heading == "Section 3. MSc Programme Plan, and Course Description"


def test_table_of_contents_lines_are_dropped() -> None:
    chunks = _chunks(
        [
            Line("Section 2. Academic Rules ................ 18", 14.0, False),
            H2("2.1 Attendance"),
            P(),
        ]
    )
    assert chunks[0].heading == "2.1 Attendance"
    assert "18" not in chunks[0].text


def test_index_page_without_dot_leaders_is_dropped() -> None:
    index = [Line(f"{n}. Topic number {n}", 14.0, False) for n in range(1, 9)]
    chunks = _chunks(index, [H1("1. Introduction"), P()])
    assert [c.heading for c in chunks] == ["1. Introduction"]


def test_small_sections_are_merged() -> None:
    chunks = _chunks([H2("i. Parking"), P("Ask security."), H2("ii. Prayer Room"), P()])
    assert len(chunks) == 1
    assert chunks[0].heading == "i. Parking"
    assert "Prayer Room" in chunks[0].text
    assert len("i. Parking\nAsk security.") < MIN_CHARS


def test_long_section_repeats_its_heading_in_each_part() -> None:
    chunks = _chunks([H2("2.3 Examination Policies"), *[P()] * 12])
    assert len(chunks) > 1
    assert all(c.text.startswith("2.3 Examination Policies\n") for c in chunks)
    assert [c.id for c in chunks][:2] == ["doc:s001-p1", "doc:s001-p2"]
