"""Glyph sequences below were copied from PDFs as PyMuPDF reports them: character, origin x,
width. Most come from the Omani Official Gazette PDF of the Labour Law (issue 1504, page 18);
the rest, marked, from the Arabic Oman Vision 2040 document."""

from sanad.pdf_arabic import Glyph, line_text, repair_glyphs


def _glyphs(*spec: tuple[str, float, float]) -> list[Glyph]:
    return [Glyph(c, x, w) for c, x, w in spec]


def _text(glyphs: list[Glyph]) -> str:
    return "".join(g.char for g in repair_glyphs(glyphs))


def test_zero_width_letter_moves_after_its_ligature_partner() -> None:
    # "المادة" extracts as "املادة": meem has zero width at lam's right edge
    word = _glyphs(
        ("ا", 328.9, 4.4), ("م", 328.9, 0.0), ("ل", 323.8, 5.1),
        ("ا", 314.9, 4.3), ("د", 308.0, 6.9), ("ة", 301.2, 6.8),
    )  # fmt: skip
    assert _text(word) == "المادة"


def test_word_initial_ligature() -> None:
    # "محدد" extracts as "حمدد"
    word = _glyphs(("ح", 239.2, 0.0), ("م", 222.3, 16.9), ("د", 215.3, 7.0), ("د", 210.2, 5.1))
    assert _text(word) == "محدد"


def test_lam_alef_ligature() -> None:
    # "لانعقاد" extracts as "النعقاد"
    word = _glyphs(("ا", 476.5, 0.0), ("ل", 467.9, 8.7), ("ن", 463.2, 4.7), ("ع", 457.5, 5.7))
    assert _text(word) == "لانع"


def test_duplicated_hamza_on_lam_alef() -> None:
    # "الإخطار" extracts as "اإلإخطار"
    word = _glyphs(
        ("ا", 291.4, 3.2), ("إ", 291.4, 0.0), ("ل", 282.7, 8.7), ("إ", 282.7, 0.0),
        ("خ", 273.9, 8.8), ("ط", 264.0, 10.0), ("ا", 260.5, 3.5), ("ر", 255.2, 5.2),
    )  # fmt: skip
    assert _text(word) == "الإخطار"


def test_alef_between_plain_lam_and_lam_alef_glyph() -> None:
    # Vision 2040, page 11: "اللامركزية" extracted as "الالمركزية". The zero-width alef sits
    # between a plain lam and the wider lam-alef glyph, and belongs to the wider one.
    word = _glyphs(
        ("ا", 340.81, 3.60), ("ل", 336.84, 3.97), ("ا", 336.85, 0.0), ("ل", 327.03, 9.82),
        ("م", 320.50, 6.53),
    )  # fmt: skip
    assert _text(word) == "اللام"


def test_word_ligature_moves_its_letters_together() -> None:
    # Vision 2040, page 8: one glyph draws "الله". Its last three letters come first, zero
    # width, at the glyph's right edge, and extracted as "هلال".
    word = _glyphs(("ه", 489.82, 0.0), ("ل", 489.82, 0.0), ("ل", 489.82, 0.0), ("ا", 475.87, 13.95))
    assert _text(word) == "الله"


def test_unmapped_mark_stacked_on_hamza_letter() -> None:
    # "أي" extracts as "�أي"
    word = _glyphs(("�", 123.8, 3.2), ("أ", 123.8, 0.0), ("ي", 114.6, 9.2))
    assert _text(word) == "أي"


def test_illa_with_unmapped_mark_and_lam_alef() -> None:
    # "إلا" extracts as "�إال"
    word = _glyphs(("�", 420.3, 3.2), ("إ", 420.3, 0.0), ("ا", 420.3, 0.0), ("ل", 411.7, 8.7))
    assert _text(word) == "إلا"


def test_well_formed_text_is_untouched() -> None:
    word = _glyphs(("ا", 180.0, 3.2), ("ل", 175.1, 4.9), ("ط", 165.1, 10.0), ("ر", 158.6, 6.5))
    assert _text(word) == "الطر"


def test_rtl_line_is_rebuilt_from_positions() -> None:
    # The stream draws "أي وقت" before "في", although "في" comes first when reading.
    line = _glyphs(
        ("أ", 123.8, 3.2), ("ي", 114.6, 9.2), (" ", 111.7, 2.8),
        ("و", 106.1, 5.8), ("ق", 99.9, 6.3), ("ت", 90.7, 9.2), (" ", 126.8, 2.8),
        ("ف", 138.9, 6.2), ("ي", 129.6, 8.1),
    )  # fmt: skip
    assert line_text(line) == "في أي وقت"


def test_word_split_across_the_stream_is_rejoined() -> None:
    # "تعويضا": the "ضا" glyphs are drawn elsewhere in the stream
    line = _glyphs(
        ("ض", 381.3, 3.8), ("ا", 377.8, 3.5),
        ("ت", 410.2, 4.8), ("ع", 404.5, 5.7), ("و", 398.5, 6.0), ("ي", 393.5, 5.0),
    )  # fmt: skip
    assert line_text(line) == "تعويضا"


def test_numbers_in_rtl_line_read_left_to_right() -> None:
    # Stream order of "المادة ( 38 )": the number first, then the word right to left.
    line = _glyphs(
        (")", 262.0, 6.7), (" ", 268.7, 2.9), ("3", 271.6, 8.2), ("8", 279.8, 8.2),
        (" ", 287.9, 2.9), ("(", 290.8, 7.5), (" ", 298.3, 2.9),
        ("ا", 328.9, 4.4), ("م", 328.9, 0.0), ("ل", 323.8, 5.1),
        ("ا", 314.9, 4.3), ("د", 308.0, 6.9), ("ة", 301.2, 6.8),
    )  # fmt: skip
    assert line_text(line) == "المادة ( 38 )"


def test_arabic_indic_digits_read_left_to_right() -> None:
    line = _glyphs(
        ("د", 60.0, 5.0), ("ع", 65.0, 5.0), (" ", 55.0, 3.0),
        ("٤", 40.0, 5.0), ("٠", 35.0, 5.0), ("٥", 30.0, 5.0), ("١", 25.0, 5.0),
    )  # fmt: skip
    assert line_text(line) == "عد ١٥٠٤"


def test_latin_lines_keep_stream_order() -> None:
    line = _glyphs(("N", 10, 5), ("U", 15, 5), (" ", 20, 2), ("O", 22, 5), ("m", 27, 5))
    assert line_text(line) == "NU Om"
