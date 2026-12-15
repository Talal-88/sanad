from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from sanad import cli
from sanad.chunk import Chunk
from sanad.config import get_settings
from sanad.embed import FakeEmbedder
from sanad.evaluation.questions import Question
from sanad.evaluation.retrieval import (
    METHOD_SETS,
    Ranks,
    evaluate_retrieval,
    format_report,
    score,
    to_json,
)
from sanad.fusion import rrf
from sanad.index import build_index
from sanad.ingest import CHUNKS_FILE, _write_jsonl
from sanad.language import Language
from sanad.retrieve import Retriever
from sanad.search import Hit

runner = CliRunner()

LANGUAGES: dict[str, Language] = {"ar-doc": "ar", "en-doc": "en"}


def _chunk(doc_id: str, page: int) -> Chunk:
    return Chunk(id=f"{doc_id}:p{page}", doc_id=doc_id, text="…", page_start=page, page_end=page)


class StubRanker:
    """Returns fixed rankings, as chunk lists per method, for every query."""

    def __init__(self, rankings: Mapping[str, Sequence[Chunk]], top: float = 0.6) -> None:
        self._rankings = {
            method: [Hit(c, top - n / 100) for n, c in enumerate(chunks)]
            for method, chunks in rankings.items()
        }
        self.queries: list[str] = []

    def rankings(self, query: str) -> Mapping[str, Sequence[Hit]]:
        self.queries.append(query)
        return self._rankings


QUESTION = Question("q1", "en", "Targets?", {"ar-doc": (31,), "en-doc": (31,)})


def test_ranks_are_found_per_document_language() -> None:
    ranker = StubRanker(
        {
            "dense": [_chunk("en-doc", 2), _chunk("ar-doc", 31), _chunk("en-doc", 31)],
            "sparse": [_chunk("en-doc", 31)],
            "bm25": [_chunk("en-doc", 5)],
        }
    )
    (result,) = evaluate_retrieval(ranker, [QUESTION], LANGUAGES)

    assert ranker.queries == ["Targets?"]  # searched once for all method sets
    assert result.ranks[("dense",)] == Ranks(any=2, same=3, other=2)
    assert result.ranks[("sparse",)] == Ranks(any=1, same=1, other=None)
    assert result.ranks[("bm25",)] == Ranks(any=None, same=None, other=None)
    # Fused: en-doc p31 is found by two methods and comes first.
    assert result.ranks[("dense", "sparse")] == Ranks(any=1, same=1, other=3)
    assert result.targets == {"any", "same", "other"}
    assert result.top_dense_score == pytest.approx(0.6)


def test_a_question_the_documents_do_not_answer_keeps_only_its_best_score() -> None:
    ranker = StubRanker({"dense": [_chunk("en-doc", 2)]}, top=0.41)
    question = Question("u1", "en", "Who won the World Cup?")
    (result,) = evaluate_retrieval(ranker, [question], LANGUAGES, method_sets=[("dense",)])
    assert result.ranks == {}
    assert result.targets == frozenset()
    assert result.top_dense_score == pytest.approx(0.41)


def test_scores_count_hits_and_reciprocal_ranks() -> None:
    chunks = {
        "q1": [_chunk("en-doc", 31)],  # rank 1
        "q2": [_chunk("en-doc", n) for n in range(1, 7)] + [_chunk("en-doc", 31)],  # rank 7
        "q3": [_chunk("en-doc", 2)],  # not found
    }
    results = []
    for qid, ranking in chunks.items():
        question = Question(qid, "en", "Targets?", {"en-doc": (31,)})
        results += evaluate_retrieval(
            StubRanker({"dense": ranking}), [question], LANGUAGES, method_sets=[("dense",)]
        )

    s = score(results, ("dense",), "any")
    assert (s.questions, s.hits) == (3, {1: 1, 5: 1, 8: 2})
    assert s.mrr == pytest.approx((1 + 1 / 7) / 3)
    assert s.share(8) == pytest.approx(2 / 3)
    # No question lists a page in a document in another language.
    assert score(results, ("dense",), "other").questions == 0
    assert score(results, ("dense",), "any", language="ar").questions == 0


def test_the_report_has_a_table_per_target_and_the_scores() -> None:
    ranker = StubRanker({m: [_chunk("en-doc", 31)] for m in ("dense", "sparse", "bm25")})
    results = evaluate_retrieval(ranker, [QUESTION, Question("u1", "en", "Japan?")], LANGUAGES)
    lines = format_report(results, METHOD_SETS)
    assert lines[0].startswith("1 answerable questions (0 asked in Arabic, 1 in English).")
    assert sum(line.startswith("First relevant passage") for line in lines) == 3
    assert "dense+sparse+bm25       100%    100%    100%    1.00         -      100%" in lines
    assert lines[-2:] == [
        "  answerable        1 questions: min 0.600, median 0.600, max 0.600",
        "  not answerable    1 questions: min 0.600, median 0.600, max 0.600",
    ]
    record = to_json(results, METHOD_SETS)
    assert record["questions"][0]["ranks"]["dense+bm25"] == {"any": 1, "same": 1, "other": None}  # type: ignore[index]
    assert len(record["summary"]) == len(METHOD_SETS) * 3 * 3  # type: ignore[arg-type]


def test_retriever_rankings_are_what_search_fuses(
    tmp_path: Path, sample_chunks: list[Chunk]
) -> None:
    embedder = FakeEmbedder()
    build_index(sample_chunks, embedder, tmp_path)
    with Retriever.open(tmp_path, embedder, methods=("dense", "bm25")) as retriever:
        rankings = retriever.rankings("tuition fees refunded")
        assert set(rankings) == {"dense", "bm25"}
        assert retriever.search("tuition fees refunded", 3) == rrf(rankings)[:3]
        assert retriever.rankings(" ") == {}


def test_eval_retrieval_reports_and_records_the_ranks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sample_chunks: list[Chunk]
) -> None:
    monkeypatch.setenv("SANAD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SANAD_EMBEDDING_MODEL", "fake")
    sources = tmp_path / "sources.yaml"
    sources.write_text(
        yaml.safe_dump(
            {
                "documents": [
                    {"id": doc, "title": doc, "url": "https://example.com/a.pdf",
                     "language": lang, "kind": "policy", "publisher": "x"}
                    for doc, lang in (("law", "ar"), ("handbook", "en"))
                ]
            }
        ),
        encoding="utf-8",
    )  # fmt: skip
    monkeypatch.setenv("SANAD_SOURCES_FILE", str(sources))
    get_settings.cache_clear()
    _write_jsonl(tmp_path / "processed" / CHUNKS_FILE, (c.to_dict() for c in sample_chunks))
    assert runner.invoke(cli.app, ["index"]).exit_code == 0
    questions = tmp_path / "questions.yaml"
    questions.write_text(
        yaml.safe_dump(
            {
                "questions": [
                    {"id": "q1", "language": "en", "question": "tuition fees refunded",
                     "pages": {"handbook": [7]}},
                    {"id": "u1", "language": "en", "question": "capital of Japan"},
                ]
            }
        ),
        encoding="utf-8",
    )  # fmt: skip
    output = tmp_path / "out" / "retrieval.json"

    result = runner.invoke(cli.app, ["eval", "retrieval", "-q", str(questions), "-o", str(output)])

    assert result.exit_code == 0, result.output
    assert "1 answerable questions (0 asked in Arabic, 1 in English)." in result.output
    record = json.loads(output.read_text(encoding="utf-8"))
    assert record["index"]["chunks"] == len(sample_chunks)
    assert [q["id"] for q in record["questions"]] == ["q1", "u1"]
    assert record["questions"][0]["ranks"]["bm25"]["any"] == 1

    questions.write_text(
        yaml.safe_dump(
            {"questions": [{"id": "q1", "language": "en", "question": "Visas?",
                            "pages": {"visa-rules": [1]}}]}
        ),
        encoding="utf-8",
    )  # fmt: skip
    result = runner.invoke(cli.app, ["eval", "retrieval", "-q", str(questions), "-o", str(output)])
    assert result.exit_code == 1
    assert "documents not in the sources file: visa-rules" in result.output
    get_settings.cache_clear()
