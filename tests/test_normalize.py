import pytest

from sanad.normalize import arabic_ratio, clean_text, normalize_for_search


def test_clean_text_converts_presentation_forms() -> None:
    # "العمل" stored as isolated/initial/medial/final presentation-form glyphs
    shaped = "ﺍﻟﻋﻤﻠ"
    assert clean_text(shaped) == "العمل"


def test_clean_text_expands_lam_alef_ligature() -> None:
    assert clean_text("ﻻ") == "لا"


def test_clean_text_removes_tatweel_and_invisible_marks() -> None:
    assert clean_text("المـــادة‏ (١)​") == "المادة (١)"


def test_clean_text_keeps_diacritics_and_digits_for_display() -> None:
    assert clean_text("مُكافَأة ٥") == "مُكافَأة ٥"


def test_clean_text_collapses_whitespace_but_keeps_paragraphs() -> None:
    assert clean_text("  a \t b \n\n\n\n c  ") == "a b\n\nc"


@pytest.mark.parametrize(
    ("variant", "base"),
    [
        ("مكافأة", "مكافاه"),
        ("إجازة", "اجازه"),
        ("آخر", "اخر"),
        ("مستشفى", "مستشفي"),
        ("مُدَّة", "مده"),
    ],
)
def test_normalize_for_search_folds_variants(variant: str, base: str) -> None:
    assert normalize_for_search(variant) == normalize_for_search(base) == base


def test_normalize_for_search_converts_digits_and_case() -> None:
    assert normalize_for_search("المادة ٥٣ Article 53") == "الماده 53 article 53"
    assert normalize_for_search("۱۲") == "12"


def test_arabic_ratio() -> None:
    assert arabic_ratio("قانون العمل") == 1.0
    assert arabic_ratio("Labour law") == 0.0
    assert arabic_ratio("قانون law") == pytest.approx(5 / 8)
    assert arabic_ratio("123 !") == 0.0
