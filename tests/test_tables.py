from sanad.layout import Line, Rect
from sanad.tables import find_tables, rebuild_tables

# A page laid out like the Vision indicator tables: a box behind each column header, a box
# behind each row's name, and the values under the headers with no box of their own.
BASELINE = Rect(250, 100, 370, 130)
TARGET_2030 = Rect(375, 100, 465, 130)
TARGET_2040 = Rect(470, 100, 560, 130)
ROW_1 = Rect(0, 140, 240, 175)
ROW_2 = Rect(0, 185, 240, 220)
BOXES = [BASELINE, TARGET_2030, TARGET_2040, ROW_1, ROW_2]


def line(text: str, x0: float, y0: float, x1: float, size: float = 9.0) -> Line:
    return Line(text, size, False, Rect(x0, y0, x1, y0 + 10))


def table_lines() -> list[Line]:
    """In the order the PDF stores them: column by column, not row by row."""
    return [
        line("Introduction above the table.", 40, 60, 500, size=11),
        line("Baseline Values", 270, 110, 350),
        line("2030 Target", 390, 110, 450),
        line("2040 Target", 485, 110, 545),
        line("Innovation Index", 20, 152, 200),
        line("Oil/Non-Oil Share", 20, 197, 200),
        line("Value: 32.8", 270, 145, 350),
        line("Rank: 69/127", 270, 157, 350),
        line("Oil: 39%", 270, 197, 350),
        line("> 41.19", 390, 152, 450),
        line("16.1% / 83.9%", 390, 197, 450),
        line("> 51.98", 485, 152, 545),
        line("8.4% / 91.6%", 485, 197, 545),
        line("Note under the table.", 20, 240, 560, size=7),
    ]


def texts(lines: list[Line]) -> list[str]:
    return [ln.text for ln in lines]


def test_each_row_becomes_one_line_with_its_column_names() -> None:
    rebuilt = rebuild_tables(table_lines(), BOXES)
    assert texts(rebuilt) == [
        "Introduction above the table.",
        "Innovation Index | Baseline Values: Value: 32.8 Rank: 69/127"
        " | 2030 Target: > 41.19 | 2040 Target: > 51.98",
        "Oil/Non-Oil Share | Baseline Values: Oil: 39%"
        " | 2030 Target: 16.1% / 83.9% | 2040 Target: 8.4% / 91.6%",
        "Note under the table.",
    ]


def test_a_row_line_covers_its_cells_and_is_never_bold() -> None:
    first = rebuild_tables(table_lines(), BOXES)[1]
    assert first.bbox == Rect(0, 140, 545, 175)
    assert first.font_size == 9.0
    assert not first.bold


def test_text_set_across_columns_names_every_column_it_reaches() -> None:
    # Centred over the middle column, but reaching into all three, as on some pages.
    lines = [
        *table_lines()[:-1],
        line("Knowledge Economy", 20, 235, 200),
        line("New Indicator, under development", 330, 235, 500),
    ]
    rebuilt = rebuild_tables(lines, [*BOXES, Rect(0, 230, 240, 265)])
    assert texts(rebuilt)[-1] == (
        "Knowledge Economy | Baseline Values, 2030 Target, 2040 Target:"
        " New Indicator, under development"
    )


def test_the_short_last_line_of_a_merged_cell_stays_with_it() -> None:
    lines = [
        *table_lines()[:-1],
        line("Human Capital Index", 20, 235, 200),
        line("Sultanate to be listed in this indicator,", 280, 232, 540),
        line("targets to follow", 400, 244, 460),
    ]
    rebuilt = rebuild_tables(lines, [*BOXES, Rect(0, 230, 240, 265)])
    assert texts(rebuilt)[-1] == (
        "Human Capital Index | Baseline Values, 2030 Target, 2040 Target:"
        " Sultanate to be listed in this indicator, targets to follow"
    )


def test_a_merged_cell_beside_its_own_baseline_names_only_the_columns_it_covers() -> None:
    lines = [
        line("Baseline Values", 270, 110, 350),
        line("2030 Target", 390, 110, 450),
        line("2040 Target", 485, 110, 545),
        line("Gross Debt to GDP", 20, 152, 200),
        line("Value: 44%", 270, 152, 350),
        line("Does not Exceed 60%", 420, 152, 520),
        line("Revenue to GDP", 20, 197, 200),
        line("9.5%", 300, 197, 320),
        line("15%", 410, 197, 430),
        line("18%", 505, 197, 525),
    ]
    rebuilt = rebuild_tables(lines, BOXES)
    assert texts(rebuilt)[0] == (
        "Gross Debt to GDP | Baseline Values: Value: 44%"
        " | 2030 Target, 2040 Target: Does not Exceed 60%"
    )


def test_right_to_left_tables_read_their_columns_from_the_right() -> None:
    # The Arabic layout: row names on the right, the baseline column next to them.
    boxes = [
        Rect(230, 100, 350, 130),
        Rect(135, 100, 225, 130),
        Rect(40, 100, 130, 130),
        Rect(360, 140, 600, 175),
        Rect(360, 185, 600, 220),
    ]
    lines = [
        line("بيانات خط الأساس", 250, 110, 330),
        line("المستهدف 2030", 150, 110, 210),
        line("المستهدف 2040", 55, 110, 115),
        line("مؤشر الابتكار", 400, 152, 580),
        line("مؤشر آخر", 400, 197, 580),
        line("32.8", 270, 152, 310),
        line("41.19", 160, 152, 200),
        line("51.98", 65, 152, 105),
        line("1", 280, 197, 300),
        line("2", 170, 197, 190),
        line("3", 75, 197, 95),
    ]
    [table] = find_tables(lines, boxes)
    assert table.right_to_left
    assert texts(rebuild_tables(lines, boxes)) == [
        "مؤشر الابتكار | بيانات خط الأساس: 32.8 | المستهدف 2030: 41.19 | المستهدف 2040: 51.98",
        "مؤشر آخر | بيانات خط الأساس: 1 | المستهدف 2030: 2 | المستهدف 2040: 3",
    ]


def test_side_by_side_lines_in_a_right_to_left_cell_read_from_the_right() -> None:
    boxes = [Rect(230, 100, 350, 130), Rect(135, 100, 225, 130), Rect(360, 140, 600, 175)]
    boxes.append(Rect(360, 185, 600, 220))
    lines = [
        line("الأساس", 250, 110, 330),
        line("المستهدف", 150, 110, 210),
        line("مؤشر", 400, 152, 580),
        line("مؤشر ثان", 400, 197, 580),
        line("أولا", 300, 152, 340),
        line("ثانيا", 240, 152, 290),
        line("5", 170, 152, 190),
        line("6", 280, 197, 300),
        line("7", 170, 197, 190),
    ]
    assert texts(rebuild_tables(lines, boxes))[0] == "مؤشر | الأساس: أولا ثانيا | المستهدف: 5"


def test_boxes_drawn_twice_still_make_one_table() -> None:
    shifted = [Rect(b.x0 + 1, b.y0 + 1, b.x1 + 1, b.y1 + 1) for b in BOXES]
    assert len(find_tables(table_lines(), [*BOXES, *shifted])) == 1


def test_boxes_about_as_tall_as_wide_are_a_diagram_not_a_table() -> None:
    # Two "headers" and two "rows" in a grid, like the national priorities diagram.
    boxes = [Rect(200, 100, 290, 190), Rect(300, 100, 390, 190)]
    boxes += [Rect(90, 200, 185, 290), Rect(90, 300, 185, 390)]
    lines = [
        line("Education", 210, 140, 280),
        line("Health", 310, 140, 380),
        line("Environment", 100, 240, 175),
        line("Governorates", 100, 340, 175),
        line("Our National", 230, 240, 360),
        line("Priorities", 250, 340, 340),
    ]
    assert find_tables(lines, boxes) == []
    assert rebuild_tables(lines, boxes) == lines


def test_header_and_row_boxes_without_values_are_not_a_table() -> None:
    lines = [ln for ln in table_lines() if ln.bbox.x0 < 250 or ln.bbox.y0 < 130]
    assert find_tables(lines, BOXES) == []


def test_a_page_without_boxes_is_left_alone() -> None:
    lines = table_lines()
    assert rebuild_tables(lines, []) == lines


def test_boxes_with_no_text_are_ignored() -> None:
    empty = [Rect(0, 600, 240, 635), Rect(0, 645, 240, 680), Rect(250, 560, 370, 590)]
    assert len(find_tables(table_lines(), [*BOXES, *empty])) == 1
