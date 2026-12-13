import json
import shutil
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from conftest import MakePdf
from sanad.cli import app
from sanad.config import get_settings
from sanad.ingest import IngestError, ingest, load_chunks
from sanad.sources import Source


def _source(doc_id: str, kind: str) -> Source:
    return Source.model_validate(
        {
            "id": doc_id,
            "title": doc_id,
            "url": f"https://example.org/{doc_id}.pdf",
            "language": "en",
            "kind": kind,
            "publisher": "Example",
        }
    )


@pytest.fixture
def raw_dir(tmp_path: Path, make_pdf: MakePdf) -> Path:
    raw = tmp_path / "raw"
    raw.mkdir()
    law = make_pdf(
        [
            [("Article 1", 11, False), ("This law applies to all employers.", 11, False)],
            [("Article 2", 11, False), ("Notice must be given in writing.", 11, False)],
        ]
    )
    shutil.move(law, raw / "law.pdf")
    policy = make_pdf(
        [[("1.1 Attendance", 14, True), ("Students must attend every class. " * 8, 10, False)]]
    )
    shutil.move(policy, raw / "policy.pdf")
    return raw


SOURCES = [_source("law", "law"), _source("policy", "policy")]


def test_ingest_writes_chunks_and_pages(raw_dir: Path, tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    reports = ingest(SOURCES, raw_dir, processed, tessdata=None)

    assert [(r.doc_id, r.pages, r.chunks) for r in reports] == [("law", 2, 2), ("policy", 1, 1)]
    chunks = load_chunks(processed)
    assert [c.id for c in chunks] == ["law:art-1", "law:art-2", "policy:s001"]
    assert chunks[1].page_start == 2
    assert chunks[2].heading == "1.1 Attendance"

    pages = [
        json.loads(line) for line in (processed / "pages" / "law.jsonl").open(encoding="utf-8")
    ]
    assert [p["page"] for p in pages] == [1, 2]
    assert "Notice must be given" in pages[1]["text"]


def test_ingest_leaves_out_skip_pages(raw_dir: Path, tmp_path: Path) -> None:
    law = _source("law", "law").model_copy(update={"skip_pages": frozenset({1})})
    (report,) = ingest([law], raw_dir, tmp_path / "processed", tessdata=None)
    assert (report.pages, report.excluded_pages) == (1, [1])
    assert [c.id for c in load_chunks(tmp_path / "processed")] == ["law:art-2"]


def test_ingest_reports_missing_downloads(tmp_path: Path) -> None:
    with pytest.raises(IngestError, match="sanad download"):
        ingest(SOURCES, tmp_path / "empty", tmp_path / "processed", tessdata=None)


def test_cli_ingest(raw_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sources_file = tmp_path / "sources.yaml"
    sources_file.write_text(
        yaml.safe_dump({"documents": [s.model_dump(mode="json") for s in SOURCES]}), "utf-8"
    )
    monkeypatch.setenv("SANAD_SOURCES_FILE", str(sources_file))
    monkeypatch.setenv("SANAD_DATA_DIR", str(raw_dir.parent))
    get_settings.cache_clear()
    try:
        result = CliRunner().invoke(app, ["ingest", "--doc", "law"])
        assert result.exit_code == 0, result.output
        assert "wrote 2 chunks" in result.output
        bad = CliRunner().invoke(app, ["ingest", "--doc", "nope"])
        assert bad.exit_code == 2
    finally:
        get_settings.cache_clear()
