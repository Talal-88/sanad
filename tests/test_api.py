from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sanad import __version__
from sanad.answer import Event, Thinking
from sanad.api import (
    Document,
    LockedSearcher,
    Services,
    _Steps,
    create_app,
    load_services,
)
from sanad.chunk import Chunk
from sanad.config import Settings
from sanad.embed import FakeEmbedder
from sanad.index import IndexStateError, build_index
from sanad.llm import LLM, Delta, FakeLLM, GenerationStats, Message, OllamaLLM, OllamaStatus
from sanad.retrieve import Retriever

READY = OllamaStatus(True, True, "model fake is available")
MakeClient = Callable[..., TestClient]


@pytest.fixture
def make_client(tmp_path: Path, sample_chunks: list[Chunk]) -> MakeClient:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path / "index")
    pdf = tmp_path / "handbook.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")

    def make(
        llm: LLM | None = None, status: OllamaStatus = READY, web_dir: Path | None = None
    ) -> TestClient:
        retriever = Retriever.open(tmp_path / "index", embedder)
        services = Services(
            retriever=LockedSearcher(retriever),
            llm=llm or FakeLLM("Tuition fees are refunded in full [1]."),
            documents={
                "handbook": Document("Student Handbook", "en", pdf),
                "law": Document("قانون العمل", "ar", tmp_path / "missing.pdf"),
            },
            top_k=4,
            embedding_model="fake",
            indexed_chunks=len(sample_chunks),
            check_llm=lambda: status,
            resources=[retriever],
        )
        return TestClient(create_app(services=services, web_dir=web_dir))

    return make


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in body.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    return events


def test_health_reports_models_documents_and_ollama(make_client: MakeClient) -> None:
    with make_client() as client:
        health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["version"] == __version__
    assert health["embedding_model"] == "fake"
    assert health["indexed_chunks"] == 4
    assert health["documents"][1] == {"id": "law", "title": "قانون العمل", "language": "ar"}
    assert health["llm"] == {"model": "fake", "available": True, "detail": READY.detail}


def test_health_says_when_ollama_is_down(make_client: MakeClient) -> None:
    down = OllamaStatus(False, False, "cannot reach Ollama at http://localhost:11434/")
    with make_client(status=down) as client:
        llm = client.get("/api/health").json()["llm"]
    assert llm["available"] is False
    assert "cannot reach Ollama" in llm["detail"]


def test_serves_a_listed_document_inline(make_client: MakeClient) -> None:
    with make_client() as client:
        response = client.get("/api/documents/handbook")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'inline; filename="handbook.pdf"'
    assert response.content == b"%PDF-1.4 test"


@pytest.mark.parametrize("doc_id", ["unknown", "law", "..%2F..%2Fsources.yaml"])
def test_unknown_or_missing_documents_are_not_found(make_client: MakeClient, doc_id: str) -> None:
    with make_client() as client:
        assert client.get(f"/api/documents/{doc_id}").status_code == 404


def test_ask_streams_sources_text_and_done(make_client: MakeClient) -> None:
    llm = FakeLLM("Tuition fees are refunded in full [1].", thinking="Source 1 covers it.")
    with make_client(llm) as client:
        response = client.post("/api/ask", json={"question": "tuition fees refunded", "limit": 2})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names[0] == "sources"
    assert names[1] == "thinking"
    assert set(names[2:-1]) == {"text"}
    assert names[-1] == "done"

    sources = events[0][1]["sources"]
    assert len(sources) == 2
    assert sources[0] == {
        "number": 1,
        "chunk_id": "handbook:s002",
        "doc_id": "handbook",
        "citation": "handbook, pp. 7-8",
        "heading": "Fees › Refunds",
        "page_start": 7,
        "page_end": 8,
        "text": "Tuition fees are refunded in full if a student withdraws before the first week.",
    }
    streamed = "".join(data["text"] for name, data in events if name == "text")
    done = events[-1][1]
    assert streamed == done["text"] == "Tuition fees are refunded in full [1]."
    assert done["outcome"] == "answered"
    assert done["language"] == "en"
    assert done["cited"] == [1]


def test_ask_withdraws_text_when_the_reply_ends_not_found(make_client: MakeClient) -> None:
    llm = FakeLLM("The handbook does not say who won.\nNOT_FOUND")
    with make_client(llm) as client:
        response = client.post("/api/ask", json={"question": "Who won in 1990?"})

    events = parse_sse(response.text)
    names = [name for name, _ in events]
    withdrawn = names.index("withdrawn")
    assert events[withdrawn][1] == {}
    assert "text" in names[:withdrawn]
    after = "".join(data["text"] for name, data in events[withdrawn:] if name == "text")
    done = events[-1][1]
    assert after == done["text"]
    assert done["outcome"] == "not_found"
    assert done["cited"] == []
    assert done["model"] == "fake"
    assert done["stats"]["truncated"] is False


def test_ask_not_found(make_client: MakeClient) -> None:
    with make_client(FakeLLM("NOT_FOUND")) as client:
        events = parse_sse(client.post("/api/ask", json={"question": "من فاز؟"}).text)
    done = events[-1][1]
    assert done["outcome"] == "not_found"
    assert done["text"] == "لا تجيب الوثائق عن هذا السؤال."
    assert done["cited"] == []


@pytest.mark.parametrize(
    "body", [{"question": ""}, {"question": "x" * 1001}, {"question": "fees", "limit": 0}, {}]
)
def test_ask_rejects_invalid_requests(make_client: MakeClient, body: dict[str, Any]) -> None:
    with make_client() as client:
        assert client.post("/api/ask", json=body).status_code == 422


def test_ask_while_busy_says_so(make_client: MakeClient) -> None:
    with make_client() as client:
        slot = client.app.state.generation  # type: ignore[attr-defined]
        slot.acquire()
        try:
            events = parse_sse(client.post("/api/ask", json={"question": "fees"}).text)
        finally:
            slot.release()
        assert events == [("error", {"code": "busy", "message": events[0][1]["message"]})]
        assert "already answering" in events[0][1]["message"]
        # The slot is free again once the other answer is done.
        assert parse_sse(client.post("/api/ask", json={"question": "fees"}).text)[-1][0] == "done"


def test_model_failure_ends_the_stream_with_an_error_and_frees_the_slot(
    make_client: MakeClient,
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client_http = httpx.Client(transport=httpx.MockTransport(refuse))
    llm = OllamaLLM("http://ollama.test:11434", "qwen3:4b-instruct", client=client_http)
    with make_client(llm) as client:
        for _ in range(2):
            events = parse_sse(client.post("/api/ask", json={"question": "fees"}).text)
            assert [name for name, _ in events] == ["sources", "error"]
            assert events[1][1]["code"] == "llm"
            assert "cannot reach Ollama" in events[1][1]["message"]


class SlowLLM:
    """Writes a long answer slowly and notes when the stream is closed."""

    def __init__(self) -> None:
        self.closed = threading.Event()

    @property
    def name(self) -> str:
        return "slow"

    def stream(self, messages: Sequence[Message]) -> Iterator[Delta]:
        try:
            for i in range(200):
                time.sleep(0.05)
                yield Delta(text=f"word{i} ")
            yield Delta(stats=GenerationStats(1, 1, 0.0, 0.0, 0.0, False))
        finally:
            self.closed.set()

    def close(self) -> None:
        """Nothing to release."""


@contextmanager
def _running(app: FastAPI) -> Iterator[str]:
    """Run the app in uvicorn on a free port; disconnects only happen over a real socket."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < deadline, "server did not start"
            time.sleep(0.02)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}/api/ask"
    finally:
        server.should_exit = True
        thread.join(5)


def _wait_until_free(app: FastAPI, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while app.state.generation.locked():
        assert time.monotonic() < deadline, "the slot was not freed"
        time.sleep(0.02)


def test_client_disconnect_closes_the_pipeline_and_frees_the_slot(
    make_client: MakeClient,
) -> None:
    llm = SlowLLM()
    app = cast(FastAPI, make_client(llm).app)
    with _running(app) as url, httpx.Client(timeout=10) as http:
        with http.stream("POST", url, json={"question": "fees"}) as response:
            texts = 0
            for line in response.iter_lines():
                texts += line == "event: text"
                if texts == 3:
                    break
        assert llm.closed.wait(5), "the pipeline was not closed"
        _wait_until_free(app, 5)


class ReadingLLM:
    """Sends nothing until it is cancelled, as Ollama does while it reads a long prompt."""

    def __init__(self) -> None:
        self._cancelled = threading.Event()
        self.cancels = 0

    @property
    def name(self) -> str:
        return "reading"

    def stream(self, messages: Sequence[Message]) -> Iterator[Delta]:
        if not self._cancelled.wait(30):  # far longer than the test waits
            yield Delta(text="Too late [1].")

    def cancel(self) -> None:
        self.cancels += 1
        self._cancelled.set()

    def resume(self) -> None:
        self._cancelled.clear()

    def close(self) -> None:
        """Nothing to release."""


def test_stopping_while_the_model_reads_stops_it_and_frees_the_slot_at_once(
    make_client: MakeClient,
) -> None:
    llm = ReadingLLM()
    app = cast(FastAPI, make_client(llm).app)
    with _running(app) as url, httpx.Client(timeout=10) as http:
        # Asking again right after stopping must not be refused as busy.
        for _ in range(2):
            with http.stream("POST", url, json={"question": "fees"}) as response:
                assert next(response.iter_lines()) == "event: sources"
            _wait_until_free(app, 3)
    assert llm.cancels == 2


def test_a_step_that_starts_after_the_close_does_nothing() -> None:
    advanced: list[int] = []

    def pipeline() -> Iterator[Event]:
        advanced.append(1)
        yield Thinking("never seen")

    steps = _Steps(pipeline())
    steps.close()
    assert steps.next() is None
    assert advanced == []


def test_serves_the_web_app_beside_the_api(make_client: MakeClient, tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<title>Sanad</title>", encoding="utf-8")
    (web / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")

    with make_client(web_dir=web) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert page.headers["content-type"].startswith("text/html")
        assert page.text == "<title>Sanad</title>"
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert client.get("/api/health").json()["indexed_chunks"] == 4
        assert client.get("/api/nothing").status_code == 404
        assert client.get("/missing.js").status_code == 404
        assert client.get("/..%2F..%2Fhandbook.pdf").status_code == 404


def test_serves_only_the_api_without_a_web_app(make_client: MakeClient) -> None:
    with make_client() as client:
        assert client.get("/").status_code == 404
        assert client.get("/api/health").status_code == 200


def test_load_services_from_settings(tmp_path: Path, sample_chunks: list[Chunk]) -> None:
    repo = Path(__file__).resolve().parents[1]
    settings = Settings(
        data_dir=tmp_path, embedding_model="fake", sources_file=repo / "sources.yaml"
    )
    build_index(sample_chunks, FakeEmbedder(), settings.index_dir)

    services = load_services(settings)
    try:
        assert services.indexed_chunks == 4
        assert services.embedding_model == "fake"
        assert services.llm.name == "qwen3:4b-instruct"
        doc = services.documents["vision-2040-en"]
        assert doc.path == tmp_path / "raw" / "vision-2040-en.pdf"
        assert doc.language == "en"
        assert [h.chunk.id for h in services.retriever.search("tuition fees refunded", 1)] == [
            "handbook:s002"
        ]
    finally:
        services.close()


def test_load_services_needs_an_index(tmp_path: Path) -> None:
    with pytest.raises(IndexStateError, match="run `sanad index` first"):
        load_services(Settings(data_dir=tmp_path, embedding_model="fake"))
