"""Tell whether a question is written in Arabic or in English.

Answers are written in the language of the question, whatever the language of the passages
they cite. Counting letters is enough for two languages with different scripts: digits,
punctuation and a stray Latin acronym in an Arabic question do not change the result.
"""

from __future__ import annotations

from typing import Literal

Language = Literal["ar", "en"]

LANGUAGE_NAMES: dict[Language, str] = {"ar": "Arabic", "en": "English"}

_ARABIC_RANGES = (
    ("؀", "ۿ"),  # Arabic
    ("ݐ", "ݿ"),  # Arabic Supplement
    ("ࢠ", "ࣿ"),  # Arabic Extended-A
    ("ﭐ", "﷿"),  # Presentation Forms-A
    ("ﹰ", "﻿"),  # Presentation Forms-B
)


def _is_arabic(char: str) -> bool:
    return any(low <= char <= high for low, high in _ARABIC_RANGES)


def detect_language(text: str) -> Language:
    """``"ar"`` when the text has more Arabic letters than Latin ones, else ``"en"``."""
    arabic = latin = 0
    for char in text:
        if not char.isalpha():
            continue
        if _is_arabic(char):
            arabic += 1
        elif "a" <= char.lower() <= "z":
            latin += 1
    return "ar" if arabic > latin else "en"
