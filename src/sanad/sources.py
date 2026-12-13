"""The list of source documents, loaded from ``sources.yaml``."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class Language(StrEnum):
    ARABIC = "ar"
    ENGLISH = "en"


class DocumentKind(StrEnum):
    LAW = "law"
    POLICY = "policy"
    STRATEGY = "strategy"


class Source(BaseModel):
    """One document to download and index."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    title: str = Field(min_length=1)
    url: HttpUrl
    language: Language
    kind: DocumentKind
    publisher: str = Field(min_length=1)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    skip_pages: frozenset[Annotated[int, Field(ge=1)]] = frozenset()
    """Pages with no usable text, such as cover art and logo pages, left out of ingestion."""

    @property
    def filename(self) -> str:
        """Local file name under the raw data folder."""
        return f"{self.id}.pdf"


class SourceList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    documents: list[Source]

    @field_validator("documents")
    @classmethod
    def _unique_ids(cls, documents: list[Source]) -> list[Source]:
        seen: set[str] = set()
        for doc in documents:
            if doc.id in seen:
                raise ValueError(f"duplicate document id: {doc.id}")
            seen.add(doc.id)
        return documents


def load_sources(path: Path) -> list[Source]:
    """Read and validate the source list."""
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return SourceList.model_validate(data).documents
