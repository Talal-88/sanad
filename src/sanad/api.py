"""The HTTP API behind the web app.

The embedding model, the index and the LLM client are loaded once, when the app starts, and
shared by every request:

* ``GET /api/health`` reports the models, the index and whether Ollama is ready.
* ``GET /api/documents/{doc_id}`` serves a source PDF, so a citation can open its page.

The server is meant for one person on one machine, so it binds to localhost.
"""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Protocol

import anyio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from sanad import __version__
from sanad.answer import Searcher
from sanad.config import Settings, get_settings
from sanad.embed import make_embedder
from sanad.fusion import FusedHit
from sanad.index import read_meta
from sanad.llm import LLM, OllamaStatus, check_ollama, make_llm
from sanad.retrieve import Retriever
from sanad.sources import load_sources


class Closeable(Protocol):
    def close(self) -> None: ...


@dataclass(frozen=True)
class Document:
    title: str
    language: str
    path: Path


@dataclass
class Services:
    """Everything the API shares between requests."""

    retriever: Searcher
    llm: LLM
    documents: Mapping[str, Document]
    """Source documents by id."""
    top_k: int
    embedding_model: str
    indexed_chunks: int
    check_llm: Callable[[], OllamaStatus]
    resources: list[Closeable] = field(default_factory=list)
    """Closed when the app stops."""

    def close(self) -> None:
        for resource in self.resources:
            resource.close()


class LockedSearcher:
    """Lets one request at a time use the embedding model and the index."""

    def __init__(self, inner: Searcher) -> None:
        self._inner = inner
        self._lock = threading.Lock()

    def search(self, query: str, limit: int) -> list[FusedHit]:
        with self._lock:
            return self._inner.search(query, limit)


def load_services(settings: Settings) -> Services:
    """Load the embedding model and open the index; takes half a minute or more on a CPU."""
    embedder = make_embedder(settings.embedding_model)
    retriever = Retriever.open(settings.index_dir, embedder, methods=settings.search_methods)
    llm = make_llm(settings)
    meta = read_meta(settings.index_dir)
    documents = {
        s.id: Document(s.title, s.language, settings.raw_dir / s.filename)
        for s in load_sources(settings.sources_file)
    }
    return Services(
        retriever=LockedSearcher(retriever),
        llm=llm,
        documents=documents,
        top_k=settings.top_k,
        embedding_model=settings.embedding_model,
        indexed_chunks=meta.chunks,
        check_llm=partial(check_ollama, settings),
        resources=[retriever, llm],
    )


class LLMHealth(BaseModel):
    model: str
    available: bool
    detail: str


class DocumentInfo(BaseModel):
    id: str
    title: str
    language: str


class Health(BaseModel):
    status: str
    version: str
    embedding_model: str
    indexed_chunks: int
    documents: list[DocumentInfo]
    llm: LLMHealth


def create_app(
    settings: Settings | None = None,
    *,
    services: Services | None = None,
) -> FastAPI:
    """Build the app. Pass ``services`` to skip loading the real models, as tests do."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if services is not None:
            loaded = services
        else:
            loaded = await anyio.to_thread.run_sync(load_services, settings or get_settings())
        app.state.services = loaded
        try:
            yield
        finally:
            loaded.close()

    app = FastAPI(title="Sanad", version=__version__, lifespan=lifespan)

    def _services(request: Request) -> Services:
        loaded: Services = request.app.state.services
        return loaded

    @app.get("/api/health")
    def health(request: Request) -> Health:
        svc = _services(request)
        status = svc.check_llm()
        return Health(
            status="ok",
            version=__version__,
            embedding_model=svc.embedding_model,
            indexed_chunks=svc.indexed_chunks,
            documents=[
                DocumentInfo(id=doc_id, title=doc.title, language=doc.language)
                for doc_id, doc in svc.documents.items()
            ],
            llm=LLMHealth(
                model=svc.llm.name, available=status.model_available, detail=status.detail
            ),
        )

    @app.get("/api/documents/{doc_id}")
    def document(doc_id: str, request: Request) -> FileResponse:
        doc = _services(request).documents.get(doc_id)
        if doc is None or not doc.path.is_file():
            raise HTTPException(status_code=404, detail=f"no document {doc_id!r}")
        return FileResponse(
            doc.path,
            media_type="application/pdf",
            filename=doc.path.name,
            content_disposition_type="inline",
        )

    return app
