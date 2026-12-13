"""Run the ingestion pipeline: extract each downloaded document and chunk it.

Outputs, under the processed data folder:

* ``chunks.jsonl``: every chunk of every document, one JSON object per line.
* ``pages/<doc_id>.jsonl``: the cleaned text of each page, for showing sources and debugging.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from sanad.chunk import Chunk, chunk_law, chunk_sections
from sanad.extract import Page, extract_pages
from sanad.normalize import clean_text
from sanad.sources import DocumentKind, Language, Source

CHUNKS_FILE = "chunks.jsonl"


class IngestError(RuntimeError):
    """A document could not be ingested."""


@dataclass(frozen=True)
class DocumentReport:
    doc_id: str
    pages: int
    chunks: int
    ocr_pages: list[int]
    skipped_pages: list[int]
    """Scanned pages left out because Tesseract is not installed."""
    excluded_pages: list[int]
    """Pages left out on purpose, listed as ``skip_pages`` in the sources file."""


def _ocr_language(source: Source) -> str:
    return "ara+eng" if source.language is Language.ARABIC else "eng"


def chunk_document(source: Source, pages: list[Page]) -> list[Chunk]:
    if source.kind is DocumentKind.LAW:
        return chunk_law(source.id, pages)
    return chunk_sections(source.id, pages)


def _write_jsonl(path: Path, rows: Iterable[dict[str, object]]) -> None:
    """Write atomically, so a failed run never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp.replace(path)


def ingest(
    sources: list[Source], raw_dir: Path, processed_dir: Path, *, tessdata: Path | None
) -> list[DocumentReport]:
    """Extract and chunk every source, then write the outputs. Returns one report per document."""
    missing = [s.id for s in sources if not (raw_dir / s.filename).exists()]
    if missing:
        raise IngestError(f"not downloaded yet: {', '.join(missing)}; run `sanad download`")

    all_chunks: list[Chunk] = []
    reports: list[DocumentReport] = []
    for source in sources:
        pages = extract_pages(
            raw_dir / source.filename,
            ocr_language=_ocr_language(source),
            tessdata=tessdata,
            skip=source.skip_pages,
        )
        chunks = chunk_document(source, pages)
        all_chunks.extend(chunks)
        _write_jsonl(
            processed_dir / "pages" / f"{source.id}.jsonl",
            (
                {"doc_id": source.id, "page": p.number, "ocr": p.ocr, "text": clean_text(p.text)}
                for p in pages
            ),
        )
        reports.append(
            DocumentReport(
                doc_id=source.id,
                pages=len(pages),
                chunks=len(chunks),
                ocr_pages=[p.number for p in pages if p.ocr],
                skipped_pages=[p.number for p in pages if p.needs_ocr],
                excluded_pages=sorted(source.skip_pages),
            )
        )

    ids = [c.id for c in all_chunks]
    if len(ids) != len(set(ids)):
        raise IngestError("duplicate chunk ids; check the source ids in sources.yaml")
    _write_jsonl(processed_dir / CHUNKS_FILE, (c.to_dict() for c in all_chunks))
    return reports


def load_chunks(processed_dir: Path) -> list[Chunk]:
    """Read the chunks written by :func:`ingest`."""
    path = processed_dir / CHUNKS_FILE
    with path.open(encoding="utf-8") as fh:
        return [Chunk(**json.loads(line)) for line in fh if line.strip()]
