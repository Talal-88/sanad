"""Measure answers: ask every question through the model and check each answer.

The checks are automatic and narrow. An answer *cites an answering page* when one of the
passages it cites comes from a page that answers the question; it *states the figures* when it
writes every expected number; it is *in the question's language* when most of its letters are.
None of them says whether each sentence is supported by what it cites: that is checked by hand
on a sample (see ``eval/faithfulness.md``).

Results are appended to a JSON-lines file one question at a time, so a long run can be stopped
and resumed.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from statistics import median
from typing import Literal

from sanad.answer import Answer
from sanad.evaluation.questions import Question, missing_figures
from sanad.language import Language, detect_language

Outcome = Literal["answered", "uncited", "not_found", "error"]


@dataclass(frozen=True)
class Run:
    """The settings an answer was produced with; one results file holds one run."""

    model: str
    top_k: int
    methods: tuple[str, ...]

    def slug(self) -> str:
        model = "".join(ch if ch.isalnum() or ch in ".-" else "-" for ch in self.model)
        return f"{model}-k{self.top_k}-{'+'.join(self.methods)}"


@dataclass(frozen=True)
class Shown:
    """A passage shown to the model, as source ``[number]``."""

    number: int
    chunk_id: str
    relevant: bool
    cited: bool


@dataclass(frozen=True)
class AnswerResult:
    id: str
    language: Language
    question: str
    answerable: bool
    run: Run
    outcome: Outcome
    answer: str = ""
    answer_language: Language | None = None
    """Language of a model-written answer; None for a not-found reply or an error."""
    shown: tuple[Shown, ...] = ()
    figures: tuple[tuple[str, ...], ...] = ()
    figures_missing: tuple[tuple[str, ...], ...] = ()
    seconds: float = 0.0
    """Wall time of the whole answer: retrieval, prompt reading and writing."""
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None

    @property
    def written(self) -> bool:
        """The model wrote an answer, rather than the not-found reply."""
        return self.outcome in ("answered", "uncited")

    @property
    def shown_relevant(self) -> bool:
        return any(s.relevant for s in self.shown)

    @property
    def cites_relevant(self) -> bool:
        return any(s.relevant and s.cited for s in self.shown)

    @property
    def figures_ok(self) -> bool:
        return self.written and not self.figures_missing

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> AnswerResult:
        fields = dict(data)
        run = fields.pop("run")
        shown = fields.pop("shown")
        figures = fields.pop("figures")
        missing = fields.pop("figures_missing")
        assert isinstance(run, dict) and isinstance(shown, list)
        assert isinstance(figures, list) and isinstance(missing, list)
        return cls(
            run=Run(run["model"], run["top_k"], tuple(run["methods"])),
            shown=tuple(Shown(**s) for s in shown),
            figures=tuple(tuple(f) for f in figures),
            figures_missing=tuple(tuple(f) for f in missing),
            **fields,  # type: ignore[arg-type]
        )


def _figures(groups: Iterable[Iterable[object]]) -> tuple[tuple[str, ...], ...]:
    return tuple(tuple(str(n) for n in group) for group in groups)


def judge(question: Question, answer: Answer, run: Run, *, seconds: float) -> AnswerResult:
    """Check one answer against its question."""
    shown = tuple(
        Shown(s.number, s.chunk.id, question.is_relevant(s.chunk), s.cited) for s in answer.sources
    )
    generation = answer.stats.generation
    written = answer.outcome != "not_found"
    return AnswerResult(
        id=question.id,
        language=question.language,
        question=question.text,
        answerable=question.answerable,
        run=run,
        outcome=answer.outcome,
        answer=answer.text,
        answer_language=detect_language(answer.text) if written else None,
        shown=shown,
        figures=_figures(question.figures),
        figures_missing=_figures(missing_figures(question, answer.text)) if written else (),
        seconds=round(seconds, 1),
        prompt_tokens=generation.prompt_tokens if generation else None,
        output_tokens=generation.output_tokens if generation else None,
    )


def failed(question: Question, run: Run, error: str, *, seconds: float) -> AnswerResult:
    """The record of a question the model could not answer, such as an empty reply."""
    return AnswerResult(
        id=question.id,
        language=question.language,
        question=question.text,
        answerable=question.answerable,
        run=run,
        outcome="error",
        figures=_figures(question.figures),
        seconds=round(seconds, 1),
        error=error,
    )


def read_results(path: Path) -> list[AnswerResult]:
    """Every result in a results file, in the order written."""
    with path.open(encoding="utf-8") as fh:
        return [AnswerResult.from_dict(json.loads(line)) for line in fh if line.strip()]


def append_result(path: Path, result: AnswerResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(result.to_json() + "\n")


def progress_line(result: AnswerResult) -> str:
    """One line per answer while a run is going: what happened and how long it took."""
    if result.outcome == "error":
        notes = [result.error or "error"]
    elif not result.answerable:
        notes = ["right: not found" if result.outcome == "not_found" else "should be not found"]
    else:
        notes = [result.outcome.replace("_", " ")]
        if result.written:
            notes.append("cites an answering page" if result.cites_relevant else "cites none")
            if result.figures:
                notes.append("figures ok" if result.figures_ok else "figures missing")
    return f"{result.id} [{result.language}] {', '.join(notes)} ({result.seconds:.0f} s)"


@dataclass(frozen=True)
class Count:
    n: int
    of: int

    def __str__(self) -> str:
        share = f"{self.n / self.of:.0%}" if self.of else "-"
        return f"{self.n}/{self.of} ({share})"


@dataclass(frozen=True)
class AnswerSummary:
    run: Run
    answerable: dict[str, Count] = field(default_factory=dict)
    unanswerable: dict[str, Count] = field(default_factory=dict)
    language: Count = Count(0, 0)
    seconds: tuple[float, float, float] | None = None
    """Min, median and max wall time of an answer."""
    prompt_tokens: tuple[int, int, int] | None = None


def summarize(results: Sequence[AnswerResult]) -> AnswerSummary:
    if not results:
        raise ValueError("no results to summarize")
    answerable = [r for r in results if r.answerable]
    figure = [r for r in answerable if r.figures]
    none = [r for r in results if not r.answerable]
    written = [r for r in results if r.written]

    def count(rs: Sequence[AnswerResult], keep: Iterable[bool]) -> Count:
        return Count(sum(keep), len(rs))

    seconds = sorted(r.seconds for r in results if r.outcome != "error")
    tokens = sorted(r.prompt_tokens for r in results if r.prompt_tokens is not None)
    return AnswerSummary(
        run=results[0].run,
        answerable={
            "answered with a citation": count(
                answerable, (r.outcome == "answered" for r in answerable)
            ),
            "cite a passage from an answering page": count(
                answerable, (r.cites_relevant for r in answerable)
            ),
            "were shown a passage from an answering page": count(
                answerable, (r.shown_relevant for r in answerable)
            ),
            "state the expected figures": count(figure, (r.figures_ok for r in figure)),
            "answered without a citation": count(
                answerable, (r.outcome == "uncited" for r in answerable)
            ),
            "said the documents do not answer": count(
                answerable, (r.outcome == "not_found" for r in answerable)
            ),
            "failed": count(answerable, (r.outcome == "error" for r in answerable)),
        },
        unanswerable={
            "said the documents do not answer": count(
                none, (r.outcome == "not_found" for r in none)
            ),
            "failed": count(none, (r.outcome == "error" for r in none)),
        },
        language=count(written, (r.answer_language == r.language for r in written)),
        seconds=(seconds[0], median(seconds), seconds[-1]) if seconds else None,
        prompt_tokens=(tokens[0], int(median(tokens)), tokens[-1]) if tokens else None,
    )


def format_summary(summary: AnswerSummary) -> list[str]:
    run = summary.run
    n_answerable = next(iter(summary.answerable.values())).of
    n_none = next(iter(summary.unanswerable.values())).of
    lines = [
        f"{run.model}, top {run.top_k} passages, {'+'.join(run.methods)} search",
        f"Questions the documents answer ({n_answerable}):",
    ]
    lines += [f"  {count!s:>14}  {name}" for name, count in summary.answerable.items()]
    lines.append(f"Questions they do not answer ({n_none}):")
    lines += [f"  {count!s:>14}  {name}" for name, count in summary.unanswerable.items()]
    lines.append("All questions:")
    lines.append(f"  {summary.language!s:>14}  written answers in the question's language")
    if summary.seconds:
        low, mid, high = summary.seconds
        lines.append(f"Time per answer: median {mid:.0f} s, {low:.0f} to {high:.0f} s")
    if summary.prompt_tokens:
        low_t, mid_t, high_t = summary.prompt_tokens
        lines.append(f"Prompt tokens: median {mid_t:,}, {low_t:,} to {high_t:,}")
    return lines
