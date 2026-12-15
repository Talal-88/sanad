from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from sanad import cli
from sanad.answer import Answerer
from sanad.chunk import Chunk
from sanad.config import get_settings
from sanad.evaluation.answers import (
    AnswerResult,
    Run,
    Shown,
    append_result,
    failed,
    format_summary,
    judge,
    progress_line,
    read_results,
    summarize,
)
from sanad.evaluation.questions import Question
from sanad.fusion import FusedHit
from sanad.ingest import CHUNKS_FILE, _write_jsonl
from sanad.llm import FakeLLM, OllamaStatus

runner = CliRunner()
RUN = Run("fake", 2, ("dense",))
TABLE = Chunk("en:s23", "en", "Gross Debt to GDP Ratio | 2040 Target: Does not Exceed 60%", 31, 31)
OTHER = Chunk("en:s29", "en", "Real GDP Growth | 2040 Target: 5%", 29, 29)
DEBT = Question(
    "q16", "ar", "ما الحد الأعلى المستهدف للدين العام؟", {"en": (31,)}, ((Decimal(60),),)
)


class StubSearcher:
    def __init__(self, chunks: Sequence[Chunk]) -> None:
        self._chunks = list(chunks)

    def search(self, query: str, limit: int) -> list[FusedHit]:
        return [FusedHit(c, 1.0 / n) for n, c in enumerate(self._chunks[:limit], start=1)]


def _answer(reply: str, question: Question = DEBT) -> AnswerResult:
    answerer = Answerer(StubSearcher([OTHER, TABLE]), FakeLLM(reply), top_k=2)
    return judge(question, answerer.answer(question.text), RUN, seconds=12.34)


def test_an_answer_citing_the_answering_page_with_its_figure_passes() -> None:
    result = _answer("ألا يتجاوز الدين ٦٠٪ من الناتج المحلي [2].")
    assert result.outcome == "answered"
    assert result.answer_language == "ar"
    assert result.shown == (
        Shown(1, "en:s29", relevant=False, cited=False),
        Shown(2, "en:s23", relevant=True, cited=True),
    )
    assert result.cites_relevant and result.shown_relevant
    assert result.figures == (("60",),)
    assert result.figures_ok
    assert result.seconds == 12.3
    assert progress_line(result) == (
        "q16 [ar] answered, cites an answering page, figures ok (12 s)"
    )


def test_an_answer_citing_another_page_and_figure_fails_both_checks() -> None:
    result = _answer("The target is 5% growth [1].")
    assert result.shown_relevant and not result.cites_relevant
    assert result.figures_missing == (("60",),)
    assert not result.figures_ok
    assert result.answer_language == "en"
    assert progress_line(result) == "q16 [ar] answered, cites none, figures missing (12 s)"


def test_a_not_found_reply_is_right_only_for_a_question_the_documents_do_not_answer() -> None:
    unanswerable = Question("u06", "ar", "ما عاصمة اليابان؟")
    result = _answer("NOT_FOUND", unanswerable)
    assert result.outcome == "not_found"
    assert result.answer_language is None
    assert not result.figures_ok
    assert progress_line(result) == "u06 [ar] right: not found (12 s)"
    assert progress_line(_answer("Tokyo [1].", unanswerable)).startswith(
        "u06 [ar] should be not found"
    )


def test_results_survive_a_round_trip_through_the_file(tmp_path: Path) -> None:
    path = tmp_path / "answers.jsonl"
    first = _answer("ألا يتجاوز ٦٠٪ [2].")
    second = failed(DEBT, RUN, "the model returned an empty answer", seconds=3.0)
    append_result(path, first)
    append_result(path, second)
    assert read_results(path) == [first, second]
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[0])["run"] == {
        "model": "fake",
        "top_k": 2,
        "methods": ["dense"],
    }
    assert progress_line(second) == "q16 [ar] the model returned an empty answer (3 s)"


def test_a_run_names_its_results_file() -> None:
    assert Run("qwen3:4b-instruct", 8, ("dense", "bm25")).slug() == (
        "qwen3-4b-instruct-k8-dense+bm25"
    )


def test_the_summary_counts_each_check() -> None:
    results = [
        _answer("ألا يتجاوز ٦٠٪ [2]."),
        _answer("النمو ٥٪ [1]."),
        _answer("NOT_FOUND"),
        _answer("NOT_FOUND", Question("u06", "ar", "ما عاصمة اليابان؟")),
    ]
    lines = format_summary(summarize(results))
    assert lines[0] == "fake, top 2 passages, dense search"
    rows = [" ".join(line.split()) for line in lines]
    assert rows[1:9] == [
        "Questions the documents answer (3):",
        "2/3 (67%) answered with a citation",
        "1/3 (33%) cite a passage from an answering page",
        "3/3 (100%) were shown a passage from an answering page",
        "1/3 (33%) state the expected figures",
        "0/3 (0%) answered without a citation",
        "1/3 (33%) said the documents do not answer",
        "0/3 (0%) failed",
    ]
    assert "1/1 (100%) said the documents do not answer" in rows
    assert "2/2 (100%) written answers in the question's language" in rows
    assert lines[-2] == "Time per answer: median 12 s, 12 to 12 s"
    with pytest.raises(ValueError, match="no results"):
        summarize([])


@pytest.fixture
def indexed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sample_chunks: list[Chunk]
) -> Iterator[Path]:
    monkeypatch.setenv("SANAD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SANAD_EMBEDDING_MODEL", "fake")
    get_settings.cache_clear()
    monkeypatch.setattr(cli, "check_ollama", lambda s: OllamaStatus(True, True, "available"))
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
    yield tmp_path
    get_settings.cache_clear()


def test_eval_answers_runs_records_and_resumes(
    indexed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reply(messages: object) -> str:
        return "NOT_FOUND" if "Japan" in str(messages) else "Fees are refunded in full [1]."

    monkeypatch.setattr(cli, "make_llm", lambda settings: FakeLLM(reply))
    output = indexed / "answers.jsonl"
    args = ["eval", "answers", "-q", str(indexed / "questions.yaml"), "-o", str(output), "-k", "2"]

    result = runner.invoke(cli.app, [*args, "--only", "q1"])
    assert result.exit_code == 0, result.output
    assert "[ 1/1] q1 [en] answered, cites an answering page" in result.output
    assert [r.id for r in read_results(output)] == ["q1"]

    result = runner.invoke(cli.app, args)
    assert result.exit_code == 1
    assert "already holds 1 answers" in result.output

    result = runner.invoke(cli.app, [*args, "--resume"])
    assert result.exit_code == 0, result.output
    assert "Answering 1 questions" in result.output
    assert "[ 1/1] u1 [en] right: not found" in result.output
    assert "1/1 (100%)  said the documents do not answer" in result.output
    assert [r.id for r in read_results(output)] == ["q1", "u1"]

    result = runner.invoke(cli.app, [*args[:-1], "3", "--resume"])
    assert result.exit_code == 1
    assert "holds answers from another run" in result.output


def test_eval_answers_records_a_failed_answer_and_goes_on(
    indexed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "make_llm", lambda settings: FakeLLM(""))
    monkeypatch.chdir(indexed)  # the default results file is relative to the project
    result = runner.invoke(
        cli.app, ["eval", "answers", "-q", str(indexed / "questions.yaml"), "--model", "m:1"]
    )
    assert result.exit_code == 0, result.output
    assert "q1 [en] the model returned an empty answer" in result.output
    assert "u1 [en] the model returned an empty answer" in result.output
    output = indexed / "eval" / "results" / "answers-m-1-k8-dense.jsonl"
    assert [r.outcome for r in read_results(output)] == ["error", "error"]


def test_eval_answers_refuses_unknown_question_ids(indexed: Path) -> None:
    result = runner.invoke(
        cli.app, ["eval", "answers", "-q", str(indexed / "questions.yaml"), "--only", "q9"]
    )
    assert result.exit_code == 2
    assert "unknown question id: q9" in result.output
