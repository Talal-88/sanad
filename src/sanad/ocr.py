"""Locate a Tesseract installation for OCR of scanned pages.

PyMuPDF runs Tesseract itself; it only needs the folder with the language data
(``tessdata``). We look for it in ``TESSDATA_PREFIX``, then ask the ``tesseract`` binary,
then try the default Windows install folder.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

_WINDOWS_DEFAULT = Path(r"C:\Program Files\Tesseract-OCR")
_LIST_LANGS_PATH = re.compile(r'available languages in "(.+?)"')


def _tesseract_binary() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    candidate = _WINDOWS_DEFAULT / "tesseract.exe"
    return str(candidate) if candidate.exists() else None


@lru_cache
def find_tessdata() -> Path | None:
    """Return the tessdata folder, or None when Tesseract is not installed."""
    env = os.environ.get("TESSDATA_PREFIX")
    if env and Path(env).is_dir():
        return Path(env)

    binary = _tesseract_binary()
    if binary is None:
        return None
    try:
        output = subprocess.run(
            [binary, "--list-langs"], capture_output=True, text=True, timeout=15, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = _LIST_LANGS_PATH.search(output.stdout + output.stderr)
    if match and Path(match.group(1)).is_dir():
        return Path(match.group(1))

    fallback = Path(binary).parent / "tessdata"
    return fallback if fallback.is_dir() else None


def available_languages(tessdata: Path) -> set[str]:
    """Language codes with data installed, such as {"ara", "eng"}."""
    return {p.stem for p in tessdata.glob("*.traineddata")}
