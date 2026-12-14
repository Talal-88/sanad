from sanad.chunk import MIN_CHARS, Chunk, chunk_sections
from sanad.extract import Line, Page, Rect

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


# Pages laid out like the Vision documents, with every line's position (A4: 595 x 842 pt).


class Layout:
    """Lines placed down a page, top to bottom unless told where."""

    def __init__(self) -> None:
        self.lines: list[Line] = []
        self.y = 60.0

    def add(
        self, text: str, size: float, bold: bool = False, *, y: float | None = None, x: float = 50
    ) -> "Layout":
        top = self.y if y is None else y
        self.lines.append(Line(text, size, bold, Rect(x, top, x + 400, top + size * 1.4)))
        if y is None:
            self.y = top + size * 1.4
        return self

    def para(self, size: float = 9.0, lines: int = 6) -> "Layout":
        # Every line differs: text repeated on many pages is dropped as a running header.
        for _ in range(lines):
            Layout.written += 1
            self.add(f"Line {Layout.written} of the text, about the attendance policy", size)
        return self

    written = 0


def _laid_out(*layouts: Layout) -> list[Chunk]:
    pages = [
        Page(number=i, lines=layout.lines, width=595, height=842)
        for i, layout in enumerate(layouts, 1)
    ]
    return chunk_sections("doc", pages)


def test_a_page_set_in_a_larger_body_font_is_text_not_headings() -> None:
    # Most of the document is 9 pt, but one page sets its paragraphs in 11 pt.
    nine = Layout().add("Introduction", 14, True).para(lines=30)
    eleven = Layout()
    for _ in range(4):
        eleven.para(size=11, lines=3)
        eleven.y += 12  # space between paragraphs
    chunks = _laid_out(nine, eleven)
    assert {c.heading for c in chunks} == {"Introduction"}
    assert chunks[-1].page_end == 2


def test_a_running_footer_with_its_page_number_is_dropped() -> None:
    pages = [
        Layout().add(f"Section {n}", 14, True).para().add(f"Vision Document {n}", 9, y=800)
        for n in range(1, 4)
    ]
    chunks = _laid_out(*pages)
    assert len(chunks) == 3
    assert not any("Vision Document" in c.text for c in chunks)


def test_a_title_that_is_the_running_footer_is_the_document_name() -> None:
    cover = Layout().add("Vision", 36, True).add("Document", 36, True)
    pages = [cover] + [
        Layout().add(f"Part {n} Title", 20, True).para().add("Vision Document", 11, y=800)
        for n in range(1, 4)
    ]
    assert _laid_out(*pages)[0].heading == "Part 1 Title"


def test_a_heading_repeated_on_many_pages_is_a_label_not_a_parent() -> None:
    pages = []
    for name in ("Health", "Education", "Economy"):
        pages.append(Layout().add(name, 14, True).para())
        pages.append(Layout().add("Performance Indicators", 18).para())
    # More pages, as in a real document, so the label is not on a third of them: it would
    # then be dropped as a running header.
    pages += [Layout().add(f"Annex {n}", 14, True).para() for n in range(1, 8)]
    chunks = _laid_out(*pages)
    assert [c.heading for c in chunks][:6] == [
        "Health",
        "Health › Performance Indicators",
        "Education",
        "Education › Performance Indicators",
        "Economy",
        "Economy › Performance Indicators",
    ]


def test_sibling_headings_set_a_little_larger_or_smaller_still_close_each_other() -> None:
    chunks = _laid_out(
        Layout().add("Our National Priorities", 34, True).para(),
        Layout().add("Welfare", 26, True).para(),
        Layout().add("Leadership", 24, True).para(),
        Layout().add("Governance", 22, True).para(),
    )
    assert [c.heading for c in chunks] == [
        "Our National Priorities",
        "Our National Priorities › Welfare",
        "Our National Priorities › Leadership",
        "Our National Priorities › Governance",
    ]


def test_a_heading_over_several_lines_is_joined_by_position() -> None:
    # The second line ends with a comma, and the PDF stores a caption between the lines.
    page = Layout().add("Economic Diversification", 14, True)
    page.add("A Diversified Economy Based on Technology,", 14, True)
    page.add("Small caption from the bottom of the page", 8, y=700)
    page.add("Knowledge and Innovation", 14, True, y=page.y)
    page.para()
    [chunk] = _laid_out(page)
    assert chunk.heading == (
        "Economic Diversification A Diversified Economy Based on Technology,"
        " Knowledge and Innovation"
    )


def test_a_label_between_a_heading_and_its_second_part_does_not_split_it() -> None:
    pages = [
        Layout()
        .add(name, 14, True)
        .add("Strategic Direction", 12, True)
        .add(direction, 14, True, y=110)
        .para()
        for name, direction in [
            ("Health", "A Leading Healthcare System"),
            ("Education", "Lifelong Learning"),
            ("Economy", "A Diversified Economy"),
        ]
    ]
    assert [c.heading for c in _laid_out(*pages)] == [
        "Health A Leading Healthcare System",
        "Education Lifelong Learning",
        "Economy A Diversified Economy",
    ]


def test_a_heading_stored_after_the_text_under_it_is_read_first() -> None:
    page = Layout()
    page.y = 300
    page.para()
    page.add("Introduction", 22, True, y=250)
    [chunk] = _laid_out(Layout().add("Earlier", 22, True).para(), page)[1:]
    assert chunk.heading == "Introduction"
    assert chunk.text.startswith("Introduction\nLine ")


def test_a_heading_beside_a_column_of_text_is_not_moved_before_it() -> None:
    page = Layout().para(lines=8)  # first column, from the top of the page
    page.add("Second Column", 14, True, y=100, x=320)
    page.add("Text of the second column, which starts under its heading here.", 9, x=320)
    chunks = _laid_out(Layout().add("First", 14, True).para(), page)
    assert chunks[0].heading == "First" and chunks[0].page_end == 2
    assert chunks[-1].heading == "Second Column"


def test_a_number_that_finishes_a_phrase_in_a_figure_is_not_a_heading() -> None:
    page = Layout().add("Targets", 14, True).para()
    page.add("Value", 8).add("> 51.98", 9, True).add("or Top", 8).add("20 Countries", 9, True)
    page.para()
    chunks = _laid_out(Layout().add("Our Vision", 14, True).para(), page)
    assert [c.heading for c in chunks] == ["Our Vision", "Targets"]
    assert "or Top\n20 Countries" in chunks[-1].text


def test_a_numbered_heading_under_a_sentence_is_still_a_heading() -> None:
    page = Layout().add("Fees", 14, True).para()
    page.add("Students pay the fees listed below.", 9)
    page.add("1.25 Visitors to Campus", 9, True).para()
    chunks = _laid_out(page)
    assert chunks[-1].heading == "Fees › 1.25 Visitors to Campus"


def test_headings_drawn_under_the_text_after_them_are_figure_labels() -> None:
    # The PDF stores a diagram's large labels first and draws them under the paragraph.
    page = Layout()
    for n, step in enumerate(("Priorities", "Directions", "Policies", "Plans")):
        page.add(step, 21, True, y=340 + 90 * n)
    page.y = 100
    page.para()
    chunks = _laid_out(Layout().add("Introduction", 22, True).para(), page)
    assert {c.heading for c in chunks} == {"Introduction"}
    assert chunks[-1].page_end == 2


def test_a_heading_at_the_foot_of_a_page_heads_the_next_page() -> None:
    first = Layout().add("Introduction", 22, True).para().add("Background", 14, True, y=780)
    chunks = _laid_out(first, Layout().para())
    assert chunks[-1].heading == "Introduction › Background"
    assert chunks[-1].page_start == 2


def test_a_title_page_in_two_sizes_is_one_heading_that_starts_a_new_part() -> None:
    chunks = _laid_out(
        Layout().add("Our Vision", 36, True).para(),
        Layout().add("Our National Priorities", 34).add("and Strategic Directions", 26),
        Layout().add("Health", 24, True).para(),
        Layout().add("Welfare", 26, True).para(),
    )
    assert [c.heading for c in chunks] == [
        "Our Vision",
        "Our National Priorities and Strategic Directions › Health",
        "Our National Priorities and Strategic Directions › Welfare",
    ]


def test_a_paragraph_in_a_large_font_is_text_not_a_heading() -> None:
    page = Layout().add("Partners", 13, True)
    for _ in range(8):
        page.add("A quotation set in a large font, line after line of it here", 16)
    page.para(lines=10)
    [chunk] = _laid_out(page)
    assert chunk.heading == "Partners"
    assert "A quotation set in a large font" in chunk.text


def test_a_page_of_diagram_labels_with_a_paragraph_is_not_an_index() -> None:
    page = Layout().para(lines=5)
    for n, label in enumerate(("Priorities", "Directions", "Objectives", "Policies")):
        page.add(label, 21.5, True, y=300 + 80 * n)
        page.add("Plans", 21.5, True, y=330 + 80 * n, x=300)
    chunks = _laid_out(Layout().add("Introduction", 22, True).para(), page)
    assert any(c.page_end == 2 for c in chunks)
