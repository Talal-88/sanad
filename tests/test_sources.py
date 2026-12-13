from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from sanad.sources import DocumentKind, Language, load_sources

REPO_ROOT = Path(__file__).resolve().parent.parent


def _entry(**overrides: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": "labour-law-2023",
        "title": "قانون العمل",
        "url": "https://example.org/law.pdf",
        "language": "ar",
        "kind": "law",
        "publisher": "Official Gazette",
    }
    entry.update(overrides)
    return entry


def _write(tmp_path: Path, *entries: dict[str, Any]) -> Path:
    path = tmp_path / "sources.yaml"
    path.write_text(yaml.safe_dump({"documents": list(entries)}, allow_unicode=True), "utf-8")
    return path


def test_loads_valid_list(tmp_path: Path) -> None:
    [doc] = load_sources(_write(tmp_path, _entry()))
    assert doc.id == "labour-law-2023"
    assert doc.title == "قانون العمل"
    assert doc.language is Language.ARABIC
    assert doc.kind is DocumentKind.LAW
    assert doc.sha256 is None
    assert doc.filename == "labour-law-2023.pdf"


def test_rejects_duplicate_ids(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="duplicate document id"):
        load_sources(_write(tmp_path, _entry(), _entry()))


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("id", "Bad Id"),
        ("language", "fr"),
        ("kind", "novel"),
        ("url", "not-a-url"),
        ("sha256", "abc123"),
        ("unknown_field", "x"),
    ],
)
def test_rejects_invalid_fields(tmp_path: Path, field: str, bad: str) -> None:
    with pytest.raises(ValidationError):
        load_sources(_write(tmp_path, _entry(**{field: bad})))


def test_repository_source_list_is_valid() -> None:
    docs = load_sources(REPO_ROOT / "sources.yaml")
    assert {d.language for d in docs} == {Language.ARABIC, Language.ENGLISH}
    assert all(d.kind is DocumentKind.STRATEGY for d in docs)


def test_skip_pages_default_and_validation(tmp_path: Path) -> None:
    (doc,) = load_sources(_write(tmp_path, _entry()))
    assert doc.skip_pages == frozenset()
    (doc,) = load_sources(_write(tmp_path, _entry(skip_pages=[48, 7])))
    assert doc.skip_pages == {7, 48}
    with pytest.raises(ValidationError):
        load_sources(_write(tmp_path, _entry(skip_pages=[0])))
