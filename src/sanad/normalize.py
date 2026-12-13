"""Text normalisation for Arabic and English.

There are two levels:

* :func:`clean_text` repairs extraction artefacts but keeps the text readable. It is what we
  store, show to users and quote in citations.
* :func:`normalize_for_search` goes further and folds spelling variants together, so that a
  keyword search for ``مكافأة`` also matches ``مكافاه``. It is only used for matching, never
  shown.
"""

from __future__ import annotations

import re
import unicodedata

TATWEEL = "ـ"

# Zero-width characters and bidirectional control marks that PDFs often leave in the text.
_INVISIBLE = re.compile("[​-‏‪-‮⁦-⁩﻿­]")
_SPACES = re.compile(r"[^\S\n]+")
_BLANK_LINES = re.compile(r"\n{3,}")

# Harakat (fathatan .. sukun), superscript alef, and maddah/hamza marks above or below.
_DIACRITICS = re.compile("[ً-ْٰٓ-ٕ]")

_SEARCH_FOLDS = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ة": "ه",
        # Arabic-Indic and Extended Arabic-Indic (Persian) digits
        **{chr(0x0660 + i): str(i) for i in range(10)},
        **{chr(0x06F0 + i): str(i) for i in range(10)},
    }
)


def clean_text(text: str) -> str:
    """Repair extraction artefacts while keeping the text readable.

    NFKC turns Arabic presentation forms (the shaped glyphs U+FB50 to U+FEFF that many PDFs
    store) back into ordinary letters, and expands ligatures such as "ﻻ" into "لا".
    """
    text = unicodedata.normalize("NFKC", text)
    text = _INVISIBLE.sub("", text).replace(TATWEEL, "")
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", text).strip()


def normalize_for_search(text: str) -> str:
    """Fold spelling variants for keyword matching. Never shown to users."""
    text = clean_text(text)
    text = _DIACRITICS.sub("", text)
    return text.translate(_SEARCH_FOLDS).casefold()


def arabic_ratio(text: str) -> float:
    """Share of letters in ``text`` that are Arabic, from 0.0 to 1.0."""
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return 0.0
    arabic = sum(1 for ch in letters if "؀" <= ch <= "ۿ")
    return arabic / len(letters)
