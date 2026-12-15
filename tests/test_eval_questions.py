from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from sanad import cli
from sanad.chunk import Chunk
from sanad.config import get_settings
from sanad.evaluation.questions import (
    DEFAULT_QUESTIONS,
    Question,
    QuestionSetError,
    check_against_chunks,
    load_questions,
    missing_figures,
    numbers_in,
    parse_questions,
)
from sanad.ingest import CHUNKS_FILE, _write_jsonl
from sanad.sources import load_sources

ROOT = Path(__file__).resolve().parents[1]
runner = CliRunner()


def _one(**fields: object) -> dict[str, object]:
    question: dict[str, object] = {
        "id": "q1",
        "language": "en",
        "question": "What is the refund policy?",
        "pages": {"handbook": [7]},
    }
    question.update(fields)
    return {"questions": [question]}


def test_a_question_lists_its_pages_and_figures() -> None:
    (question,) = parse_questions(_one(figures=["85", ["30", "31"]]))
    assert question.answerable
    assert question.pages == {"handbook": (7,)}
    assert question.figures == ((Decimal("85"),), (Decimal("30"), Decimal("31")))


def test_a_question_without_pages_is_not_answerable() -> None:
    data = _one()
    del data["questions"][0]["pages"]  # type: ignore[index]
    (question,) = parse_questions(data)
    assert not question.answerable


def test_a_chunk_is_relevant_when_it_spans_an_answering_page(
    sample_chunks: list[Chunk],
) -> None:
    question = Question("q1", "en", "Refunds?", {"handbook": (8,)})
    relevant = [c.id for c in sample_chunks if question.is_relevant(c)]
    assert relevant == ["handbook:s002"]  # pages 7-8


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"language": "fr"}, "language must be ar or en"),
        ({"question": "ما سياسة الاسترداد؟"}, "not written in en"),
        ({"question": "  "}, "the question is empty"),
        ({"page": [7]}, "unknown field page"),
        ({"pages": {"handbook": []}}, "must be a list of page numbers"),
        ({"pages": {"handbook": [0]}}, "must be a list of page numbers"),
        ({"pages": [7]}, "pages must map document ids"),
        ({"pages": {}, "figures": ["85"]}, "figures need the pages"),
        ({"figures": ["about 85"]}, "is not a number"),
        ({"figures": ["-3"]}, "without its sign"),
        ({"figures": [[]]}, "empty list of alternative figures"),
    ],
)
def test_malformed_questions_are_refused(fields: dict[str, object], message: str) -> None:
    with pytest.raises(QuestionSetError, match=message):
        parse_questions(_one(**fields))


def test_question_ids_are_unique() -> None:
    data = _one()
    data["questions"] = data["questions"] * 2  # type: ignore[operator]
    with pytest.raises(QuestionSetError, match="duplicate question id: q1"):
        parse_questions(data)


def test_a_file_without_questions_is_refused() -> None:
    with pytest.raises(QuestionSetError, match="list under `questions`"):
        parse_questions({"items": []})
    with pytest.raises(QuestionSetError, match="no questions"):
        parse_questions({"questions": []})


def test_numbers_are_read_in_either_script() -> None:
    assert numbers_in("الهدف ٩١٫٦٪ عام 2040") == {Decimal("91.6"), Decimal("2040")}
    assert numbers_in("6,264 RO, and 35%, 39%") == {Decimal(6264), Decimal(35), Decimal(39)}
    assert Decimal("1.8") in numbers_in("above 1.800")


def test_citation_markers_are_not_figures() -> None:
    assert numbers_in("The target is 5% [1][3].") == {Decimal(5)}


def test_missing_figures_accept_any_alternative() -> None:
    question = Question(
        "q1", "en", "Targets?", {"d": (1,)}, ((Decimal("91.6"), Decimal(90)), (Decimal(60),))
    )
    assert missing_figures(question, "more than 90% and at most 60% [2]") == []
    assert missing_figures(question, "91.6% [1]") == [(Decimal(60),)]


def test_questions_are_checked_against_the_ingested_text(sample_chunks: list[Chunk]) -> None:
    questions = parse_questions(
        {
            "questions": [
                {"id": "ok", "language": "en", "question": "Attendance?",
                 "pages": {"handbook": [5]}, "figures": ["85"]},
                {"id": "garbled", "language": "en", "question": "Refunds?",
                 "pages": {"handbook": [7]}, "figures": ["50"]},
                {"id": "page", "language": "en", "question": "Fees?",
                 "pages": {"handbook": [6, 7]}},
                {"id": "doc", "language": "en", "question": "Visas?",
                 "pages": {"visa-rules": [1]}},
            ]
        }
    )  # fmt: skip
    assert check_against_chunks(questions, sample_chunks) == [
        "garbled: 50 is not in the text of handbook page 7",
        "page: no chunk covers handbook page 6",
        "doc: no ingested chunks for document visa-rules",
    ]


def test_the_shipped_question_set_is_balanced_and_names_known_documents() -> None:
    questions = load_questions(ROOT / DEFAULT_QUESTIONS)
    documents = {s.id for s in load_sources(ROOT / "sources.yaml")}
    answerable = [q for q in questions if q.answerable]
    assert len(answerable) == 60
    assert sum(q.language == "ar" for q in answerable) == 30
    assert sum(not q.answerable for q in questions) == 10
    # The documents are two editions of one text, so each question is answered by both.
    for question in answerable:
        assert set(question.pages) == {"vision-2040-ar", "vision-2040-en"} <= documents


def test_eval_questions_reports_the_set_and_its_problems(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sample_chunks: list[Chunk]
) -> None:
    monkeypatch.setenv("SANAD_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    path = tmp_path / "questions.yaml"
    path.write_text(yaml.safe_dump(_one(figures=["100"])), encoding="utf-8")

    result = runner.invoke(cli.app, ["eval", "questions", "-q", str(path)])
    assert result.exit_code == 0, result.output
    assert "no ingested chunks" in result.output

    _write_jsonl(tmp_path / "processed" / CHUNKS_FILE, (c.to_dict() for c in sample_chunks))
    result = runner.invoke(cli.app, ["eval", "questions", "-q", str(path)])
    assert result.output.splitlines() == [
        "1 questions: 1 answerable (0 ar, 1 en), 0 the documents do not answer; 1 expect figures",
        "[warn] q1: 100 is not in the text of handbook page 7",
    ]

    path.write_text("questions: oops", encoding="utf-8")
    result = runner.invoke(cli.app, ["eval", "questions", "-q", str(path)])
    assert result.exit_code == 1
    get_settings.cache_clear()
