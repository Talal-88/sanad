"""Find, check and clean the ``[n]`` citations in a generated answer.

The model cites sources by their number in the prompt. Its markers vary: ``[2]``, ``[1, 3]``,
``[1-3]``, Arabic-Indic digits such as ``[٢]``, or an Arabic comma. Every marker is rewritten
in one form, ``[1][3]``, and numbers that point to no source are dropped, so a reader never
sees a citation that leads nowhere.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_NUM = r"[0-9٠-٩۰-۹]+"
_ITEM = rf"{_NUM}(?:\s*[-–]\s*{_NUM})?"
CITATION = re.compile(rf"(\s*)\[\s*({_ITEM}(?:\s*[,،]\s*{_ITEM})*)\s*\]")
"""A marker with the whitespace before it, which goes too when the marker is dropped."""

_PARTIAL = re.compile(r"\s*(?:\[[\s0-9٠-٩۰-۹,،\-–]*)?$")
"""What a streamed answer may end with before the rest of a marker arrives."""
_MAX_HELD = 40
_MAX_RANGE = 50


_RANGE = re.compile(r"(\d+)(?:\s*[-–]\s*(\d+))?")


def _numbers(group: str) -> list[int]:
    """``"1, 3-5"`` → ``[1, 3, 4, 5]``. A reversed or very long range keeps its two ends."""
    out: list[int] = []
    for match in _RANGE.finditer(group.translate(_DIGITS)):
        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start <= end <= start + _MAX_RANGE:
            out.extend(range(start, end + 1))
        else:
            out.extend((start, end))
    return list(dict.fromkeys(out))


def find_citations(text: str) -> list[int]:
    """Every cited number, valid or not, in order of first appearance."""
    found: list[int] = []
    for match in CITATION.finditer(text):
        found.extend(_numbers(match.group(2)))
    return list(dict.fromkeys(found))


@dataclass(frozen=True)
class CitationCheck:
    cited: list[int]
    """Source numbers the answer cites, in order of first use."""
    invalid: list[int]
    """Cited numbers that point to no source."""


def check_citations(text: str, n_sources: int) -> CitationCheck:
    numbers = find_citations(text)
    return CitationCheck(
        cited=[n for n in numbers if 1 <= n <= n_sources],
        invalid=[n for n in numbers if not 1 <= n <= n_sources],
    )


def clean_citations(text: str, n_sources: int) -> str:
    """Rewrite every marker as ``[1][3]`` and drop numbers that point to no source."""

    def rewrite(match: re.Match[str]) -> str:
        valid = [n for n in _numbers(match.group(2)) if 1 <= n <= n_sources]
        if not valid:
            return ""
        return match.group(1) + "".join(f"[{n}]" for n in valid)

    return CITATION.sub(rewrite, text)


class CitationFilter:
    """Applies :func:`clean_citations` to an answer as it streams in.

    Text is released as soon as it is safe. Only a possible marker at the end, with the
    whitespace before it, is held back until it closes or turns out not to be a marker.
    """

    def __init__(self, n_sources: int) -> None:
        self._n_sources = n_sources
        self._buffer = ""

    def feed(self, piece: str) -> str:
        self._buffer += piece
        hold = _PARTIAL.search(self._buffer)
        cut = hold.start() if hold else len(self._buffer)
        if len(self._buffer) - cut > _MAX_HELD:
            cut = len(self._buffer)
        ready, self._buffer = self._buffer[:cut], self._buffer[cut:]
        return clean_citations(ready, self._n_sources)

    def flush(self) -> str:
        rest, self._buffer = self._buffer, ""
        return clean_citations(rest, self._n_sources)
