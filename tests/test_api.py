from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sanad import __version__
from sanad.api import Document, LockedSearcher, Services, create_app, load_services
from sanad.chunk import Chunk
from sanad.config import Settings
from sanad.embed import FakeEmbedder
from sanad.index import IndexStateError, build_index
from sanad.llm import LLM, FakeLLM, OllamaStatus
from sanad.retrieve import Retriever

READY = OllamaStatus(True, True, "model fake is available")
MakeClient = Callable[..., TestClient]


@pytest.fixture
def make_client(tmp_path: Path, sample_chunks: list[Chunk]) -> MakeClient:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path / "index")
    pdf = tmp_path / "handbook.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")

    def make(llm: LLM | None = None, status: OllamaStatus = READY) -> TestClient:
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
        return TestClient(create_app(services=services))

    return make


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
