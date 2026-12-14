from __future__ import annotations

import pytest

from sanad.citations import CitationFilter, check_citations, clean_citations, find_citations


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Fees are refunded [2]. Attendance is required [1][2].", [2, 1]),
        ("Both apply [1, 3].", [1, 3]),
        ("Several apply [2-4].", [2, 3, 4]),
        ("تسترد الرسوم كاملة [٢]، ويلزم الحضور [١، ٣].", [2, 1, 3]),
        ("Persian digits [۳].", [3]),
        ("Reversed [4-2] keeps both ends.", [4, 2]),
        ("Not citations: [note], (1), [a1].", []),
    ],
)
def test_find_citations(text: str, expected: list[int]) -> None:
    assert find_citations(text) == expected


def test_check_citations_separates_invalid_numbers() -> None:
    check = check_citations("Refunds [2][9]. Leave [0]. Again [2].", n_sources=4)
    assert check.cited == [2]
    assert check.invalid == [9, 0]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Refunded in full [2].", "Refunded in full [2]."),
        ("Refunded in full [9].", "Refunded in full."),
        ("Refunded [2, 9] in full.", "Refunded [2] in full."),
        ("Both apply [1, 3].", "Both apply [1][3]."),
        ("Several apply [2–4].", "Several apply [2][3][4]."),
        ("تسترد الرسوم [٢].", "تسترد الرسوم [2]."),
        ("Duplicates [3, 3].", "Duplicates [3]."),
        ("[9] Leading marker.", " Leading marker."),
        ("A list [note] stays.", "A list [note] stays."),
    ],
)
def test_clean_citations(text: str, expected: str) -> None:
    assert clean_citations(text, n_sources=4) == expected


ANSWERS = [
    "Fees are refunded in full [2]. Attendance must be 85% [1, 3]; see also [9].",
    "تسترد الرسوم [٢]، ويلزم الحضور [١، ٩].\n\n- Item [4]\n- Other [5-6]",
    "Nothing cited here, only [brackets] and trailing space   ",
    "Ends with an open bracket [",
]


@pytest.mark.parametrize("answer", ANSWERS)
@pytest.mark.parametrize("size", [1, 2, 3, 5, 8, 1000])
def test_streamed_cleaning_matches_cleaning_the_whole(answer: str, size: int) -> None:
    stream = CitationFilter(n_sources=4)
    pieces = [stream.feed(answer[i : i + size]) for i in range(0, len(answer), size)]
    pieces.append(stream.flush())
    assert "".join(pieces) == clean_citations(answer, n_sources=4)


def test_stream_releases_text_before_a_possible_marker() -> None:
    stream = CitationFilter(n_sources=4)
    assert stream.feed("Fees are refunded") == "Fees are refunded"
    assert stream.feed(" [") == ""
    assert stream.feed("9") == ""
    assert stream.feed("]. Next") == ". Next"
    assert stream.feed(" [note]") == " [note]"
    assert stream.flush() == ""


def test_stream_does_not_hold_text_that_cannot_be_a_marker() -> None:
    stream = CitationFilter(n_sources=4)
    long_run = "[" + "1 " * 30
    assert stream.feed(long_run) == long_run
