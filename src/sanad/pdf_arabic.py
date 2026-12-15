"""Repair Arabic text that PDF fonts extract incorrectly.

Many Arabic PDFs, including the Omani Official Gazette, use fonts whose character maps are
incomplete. Text extracted from them has three kinds of damage, all visible in the glyph
positions PyMuPDF reports:

1. **Ligatures in the wrong order.** A ligature glyph (such as lam-meem) maps to two characters.
   The second comes out as a zero-width character sitting at the right edge of the glyph that
   follows it, so ``المادة`` extracts as ``املادة``. The fix is to move a zero-width letter after
   the glyph whose right edge it sits on. A glyph for a whole word, such as ``الله``, puts all
   but its first letter there, last letter first, so a run of them moves together, reversed.
2. **Unmapped marks.** Hamza and some letter parts are separate glyphs with no Unicode value.
   They extract as U+FFFD, sometimes stacked with the real letter at the same position. They
   are dropped.
3. **Words out of order.** The content stream draws words in an arbitrary order, so lines read
   in a scrambled order. Right-to-left lines are rebuilt from glyph positions instead.
"""

from __future__ import annotations

from dataclasses import dataclass

REPLACEMENT = "�"
ALEF = "ا"
LAM = "ل"
HAMZA_ALEFS = frozenset("آأإ")  # alef with madda, hamza above, hamza below
_EPS = 0.15  # points; glyph positions in one line agree to about 0.1 pt


@dataclass(frozen=True)
class Glyph:
    char: str
    x: float
    """Left edge (origin) of the glyph, in PDF points."""
    width: float

    @property
    def zero_width(self) -> bool:
        return self.width < 0.05

    @property
    def right(self) -> float:
        return self.x + self.width


def is_arabic_letter(ch: str) -> bool:
    return "ؠ" <= ch <= "ي" or "ٮ" <= ch <= "ۓ"


def is_arabic(ch: str) -> bool:
    return "؀" <= ch <= "ۿ" or "ﭐ" <= ch <= "ﻼ"


def _stacked(g: Glyph, prev: Glyph | None) -> bool:
    return prev is not None and g.zero_width and abs(g.x - prev.x) < _EPS


def _merge_replacement_marks(glyphs: list[Glyph]) -> list[Glyph]:
    """A U+FFFD with a zero-width letter stacked on it is one glyph: keep the letter."""
    out: list[Glyph] = []
    for g in glyphs:
        if out and out[-1].char == REPLACEMENT and _stacked(g, out[-1]) and is_arabic(g.char):
            out[-1] = Glyph(g.char, out[-1].x, out[-1].width)
        else:
            out.append(g)
    return out


def _zero_width_run(glyphs: list[Glyph], i: int) -> int:
    """How many zero-width letters start at ``i``, all at the same place."""
    end = i
    while (
        end < len(glyphs)
        and glyphs[end].zero_width
        and is_arabic_letter(glyphs[end].char)
        and abs(glyphs[end].x - glyphs[i].x) < _EPS
    ):
        end += 1
    return end - i


def _sits_on(g: Glyph, glyphs: list[Glyph], j: int) -> bool:
    """True when ``g`` sits at the right edge of ``glyphs[j]``, a visible letter."""
    if j >= len(glyphs):
        return False
    base = glyphs[j]
    return not base.zero_width and is_arabic_letter(base.char) and abs(base.right - g.x) < _EPS


def repair_glyphs(glyphs: list[Glyph]) -> list[Glyph]:
    """Fix ligature order and drop unmapped marks, keeping each glyph's position."""
    glyphs = _merge_replacement_marks(glyphs)
    out: list[Glyph] = []
    i = 0
    while i < len(glyphs):
        g = glyphs[i]
        prev = glyphs[i - 1] if i > 0 else None
        nxt = glyphs[i + 1] if i + 1 < len(glyphs) else None
        after = glyphs[i + 2] if i + 2 < len(glyphs) else None

        if not (g.zero_width and is_arabic_letter(g.char)):
            out.append(g)
        elif (run := _zero_width_run(glyphs, i)) > 1 and _sits_on(g, glyphs, i + run):
            base = glyphs[i + run]  # "ه ل ل" + "ا": a word ligature such as "الله"
            out.append(base)
            out.extend(Glyph(z.char, base.x, 0.0) for z in reversed(glyphs[i : i + run]))
            i += run
        elif (
            g.char in HAMZA_ALEFS
            and prev is not None
            and prev.char == ALEF
            and _stacked(g, prev)
            and nxt is not None
            and nxt.char == LAM
            and after is not None
            and after.char == g.char
            and _stacked(after, nxt)
        ):
            pass  # "ا إ ل إ": the hamza is emitted twice; keep only the one on lam
        elif (
            (g.char in HAMZA_ALEFS or g.char == ALEF)
            and prev is not None
            and prev.char == LAM
            and not (nxt is not None and nxt.char == LAM and nxt.width > prev.width)
        ):
            # Lam-alef ligature already in reading order. In "ال" + "لا" the alef sits between
            # a plain lam and the wider lam-alef glyph, and belongs to the wider one.
            out.append(g)
        elif nxt is not None and _sits_on(g, glyphs, i + 1):
            out.extend([nxt, Glyph(g.char, nxt.x, 0.0)])  # the letter belongs after nxt
            i += 1
        else:
            out.append(g)
        i += 1
    return [g for g in out if g.char != REPLACEMENT]


def _clusters(glyphs: list[Glyph]) -> list[list[Glyph]]:
    """Group each glyph with the zero-width glyphs that follow it (marks, moved letters)."""
    clusters: list[list[Glyph]] = []
    for g in glyphs:
        if g.zero_width and clusters and not g.char.isspace():
            clusters[-1].append(g)
        else:
            clusters.append([g])
    return clusters


def _reverse_ltr_runs(word: str) -> str:
    """In a right-to-left word, digit and Latin runs were read backwards; flip them.

    A slash between two numbers ends the run: these documents set a pair such as "4/140" right
    to left, so the numbers keep their right-to-left order and only their digits flip.
    """
    out: list[str] = []
    run: list[str] = []
    for i, ch in enumerate(word):
        ltr = ch.isdigit() or (ch.isalpha() and not is_arabic(ch))
        if ch == "/" and run and run[-1].isdigit() and word[i + 1 : i + 2].isdigit():
            out.extend(reversed(run))
            run = []
            out.append(ch)
            continue
        if ltr or (run and ch in ".,:/%"):
            run.append(ch)
            continue
        out.extend(reversed(run))
        run = []
        out.append(ch)
    out.extend(reversed(run))
    return "".join(out)


def rtl_line_text(glyphs: list[Glyph]) -> str:
    """Rebuild a right-to-left line in reading order from glyph positions."""
    clusters = sorted(_clusters(glyphs), key=lambda c: c[0].x + c[0].width / 2, reverse=True)
    text = "".join(g.char for cluster in clusters for g in cluster)
    return " ".join(_reverse_ltr_runs(word) for word in text.split())


def line_text(glyphs: list[Glyph]) -> str:
    """Text of one extracted line, repaired, in reading order."""
    glyphs = repair_glyphs(glyphs)
    letters = [g.char for g in glyphs if g.char.isalpha()]
    if letters and sum(is_arabic(ch) for ch in letters) / len(letters) > 0.5:
        return rtl_line_text(glyphs)
    return " ".join("".join(g.char for g in glyphs).split())
