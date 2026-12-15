"""The HTTP API behind the web app.

The embedding model, the index and the LLM client are loaded once, when the app starts, and
shared by every request:

* ``GET /api/health`` reports the models, the index and whether Ollama is ready.
* ``POST /api/ask`` streams an answer as server-sent events (see :func:`event_stream`).
* ``GET /api/documents/{doc_id}`` serves a source PDF, so a citation can open its page.

Everything else is the built web app, when there is one.

The server is meant for one person on one machine, so it binds to localhost and answers one
question at a time: a small model on a CPU cannot generate two answers at useful speed.
"""

from __future__ import annotations

import json
import threading
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Protocol

import anyio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from sanad import __version__
from sanad.answer import (
    Answer,
    Answerer,
    AnswerText,
    Done,
    Event,
    Searcher,
    Source,
    SourcesFound,
    Withdrawn,
)
from sanad.config import Settings, get_settings
from sanad.embed import make_embedder
from sanad.fusion import FusedHit
from sanad.index import read_meta
from sanad.llm import LLM, Cancellable, LLMError, OllamaStatus, check_ollama, make_llm
from sanad.retrieve import Retriever
from sanad.sources import load_sources

BUSY_MESSAGE = "Sanad is already answering a question. Try again when it has finished."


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


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    limit: int | None = Field(default=None, ge=1, le=20, description="Passages to show the model.")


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


def source_json(source: Source) -> dict[str, object]:
    chunk = source.chunk
    return {
        "number": source.number,
        "chunk_id": chunk.id,
        "doc_id": chunk.doc_id,
        "citation": chunk.citation,
        "heading": chunk.short_heading,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "text": chunk.text,
    }


def answer_json(answer: Answer) -> dict[str, object]:
    stats = answer.stats
    generation = stats.generation
    return {
        "question": answer.question,
        "language": answer.language,
        "text": answer.text,
        "outcome": answer.outcome,
        "model": answer.model,
        "cited": [s.number for s in answer.cited_sources],
        "stats": {
            "retrieve_seconds": round(stats.retrieve_seconds, 3),
            "generate_seconds": round(stats.generate_seconds, 3),
            "prompt_tokens": generation.prompt_tokens if generation else None,
            "output_tokens": generation.output_tokens if generation else None,
            "truncated": generation.truncated if generation else False,
        },
    }


def sse(event: str, data: Mapping[str, object]) -> str:
    """One server-sent event. JSON keeps the data on a single line."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _event_sse(event: Event) -> str:
    if isinstance(event, SourcesFound):
        return sse("sources", {"sources": [source_json(s) for s in event.sources]})
    if isinstance(event, AnswerText):
        return sse("text", {"text": event.text})
    if isinstance(event, Withdrawn):
        return sse("withdrawn", {})
    if isinstance(event, Done):
        return sse("done", answer_json(event.answer))
    return sse("thinking", {"text": event.text})


class _Steps:
    """Steps through the pipeline from worker threads, one event at a time.

    A step that waits on the model can be abandoned. The lock makes :meth:`close` wait until
    that step returns, and a step that only starts after the close does nothing.
    """

    def __init__(self, events: Iterator[Event]) -> None:
        self._events = events
        self._lock = threading.Lock()
        self._closed = False

    def next(self) -> Event | None:
        with self._lock:
            return None if self._closed else next(self._events, None)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            _close(self._events)


async def event_stream(
    answerer: Answerer, question: str, slot: threading.Lock, llm: object = None
) -> AsyncIterator[str]:
    """Stream one answer as events: ``sources``, ``thinking``, ``text``, then ``done``.

    ``withdrawn`` means the text sent so far is to be cleared; the not-found message follows.

    Any failure ends the stream with an ``error`` event instead. The pipeline blocks (it waits
    on the embedding model and on Ollama), so each step runs in a worker thread.

    When the client goes away, this task is cancelled. Ollama may be in the middle of reading
    the prompt, which sends nothing for a minute or more, so the step waiting on it is
    abandoned rather than awaited, and ``llm`` (when it is :class:`Cancellable`) is told to
    stop. The slot is freed once the pipeline has closed.
    """
    if not slot.acquire(blocking=False):
        yield sse("error", {"code": "busy", "message": BUSY_MESSAGE})
        return
    steps = _Steps(answerer.stream(question))
    model = llm if isinstance(llm, Cancellable) else None
    try:
        while True:
            event = await anyio.to_thread.run_sync(steps.next, abandon_on_cancel=True)
            if event is None:
                break
            yield _event_sse(event)
    except LLMError as exc:
        yield sse("error", {"code": "llm", "message": str(exc)})
    finally:
        try:
            # The shield lets the close finish although this task is being cancelled.
            with anyio.CancelScope(shield=True):
                if model is not None:
                    model.cancel()  # does nothing to a reply that has already ended
                await anyio.to_thread.run_sync(steps.close)
        finally:
            if model is not None:
                model.resume()
            slot.release()


def _close(events: Iterator[Event]) -> None:
    close = getattr(events, "close", None)
    if close is not None:
        close()


def create_app(
    settings: Settings | None = None,
    *,
    services: Services | None = None,
    web_dir: Path | None = None,
) -> FastAPI:
    """Build the app.

    Pass ``services`` to use models that are already loaded, as ``sanad serve`` and the tests
    do; otherwise they are loaded from ``settings`` at start-up. ``web_dir`` is the built web
    app to serve at ``/``.
    """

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
    app.state.generation = threading.Lock()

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

    @app.post("/api/ask")
    def ask(body: AskRequest, request: Request) -> StreamingResponse:
        svc = _services(request)
        answerer = Answerer(svc.retriever, svc.llm, top_k=body.limit or svc.top_k)
        return StreamingResponse(
            event_stream(answerer, body.question, request.app.state.generation, svc.llm),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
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

    if web_dir is not None:
        # Mounted last, so the API routes above take precedence.
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")

    return app
