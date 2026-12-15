"""Measure retrieval: how high does the first passage from an answering page rank?

Every question is searched once with each method, and the rankings are fused in every
combination, so the combinations are compared on the same searches. For each combination the
rank of the first relevant passage is recorded three times: from either document, from the
document in the question's language, and from the document in the other language. The last is
what cross-lingual search is for.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import combinations
from statistics import median
from typing import Literal, Protocol

from sanad.chunk import Chunk
from sanad.config import SearchMethod
from sanad.evaluation.questions import Question
from sanad.fusion import FusedHit, rrf
from sanad.language import Language
from sanad.search import Hit

MethodSet = tuple[SearchMethod, ...]
Target = Literal["any", "same", "other"]

ALL_METHODS: MethodSet = ("dense", "sparse", "bm25")
METHOD_SETS: tuple[MethodSet, ...] = tuple(
    combo for size in (1, 2, 3) for combo in combinations(ALL_METHODS, size)
)
CUTOFFS = (1, 5, 8)
"""Ranks reported as hit@k; 8 is the number of passages the model sees by default."""
MRR_DEPTH = 10
TARGETS: dict[Target, str] = {
    "any": "a passage from either document",
    "same": "a passage from the document in the question's language",
    "other": "a passage from the document in the other language",
}


class Ranker(Protocol):
    def rankings(self, query: str) -> Mapping[str, Sequence[Hit]]: ...


@dataclass(frozen=True)
class Ranks:
    """1-based rank of the first relevant passage; None when none was retrieved."""

    any: int | None
    same: int | None
    other: int | None

    def get(self, target: Target) -> int | None:
        return {"any": self.any, "same": self.same, "other": self.other}[target]


@dataclass(frozen=True)
class QuestionResult:
    question: Question
    targets: frozenset[Target]
    """The targets the question can be scored on: ``same`` needs answering pages in a
    document in the question's language, ``other`` in a document in another language."""
    ranks: dict[MethodSet, Ranks] = field(default_factory=dict)
    """Empty for a question the documents do not answer."""
    top_dense_score: float | None = None
    """Cosine similarity of the best dense match, whether or not it is relevant."""


def label(methods: MethodSet) -> str:
    return "+".join(methods)


def first_rank(hits: Sequence[FusedHit], keep: Callable[[Chunk], bool]) -> int | None:
    return next((n for n, hit in enumerate(hits, start=1) if keep(hit.chunk)), None)


def _relevant(
    question: Question, languages: Mapping[str, Language], same: bool | None
) -> Callable[[Chunk], bool]:
    """Tells a relevant chunk, from any document (``same`` None) or only from a document in
    the question's language (True) or in another language (False)."""

    def keep(chunk: Chunk) -> bool:
        if same is not None and (languages.get(chunk.doc_id) == question.language) != same:
            return False
        return question.is_relevant(chunk)

    return keep


def evaluate_retrieval(
    ranker: Ranker,
    questions: Sequence[Question],
    languages: Mapping[str, Language],
    *,
    method_sets: Sequence[MethodSet] = METHOD_SETS,
) -> list[QuestionResult]:
    """Rank every question with every method set. ``languages`` maps document ids to the
    language each document is written in."""
    results = []
    for question in questions:
        rankings = ranker.rankings(question.text)
        dense = rankings.get("dense")
        top = dense[0].score if dense else None
        if not question.answerable:
            results.append(QuestionResult(question, frozenset(), top_dense_score=top))
            continue

        keep_any, keep_same, keep_other = (
            _relevant(question, languages, same) for same in (None, True, False)
        )
        ranks = {}
        for methods in method_sets:
            fused = rrf({m: rankings[m] for m in methods if m in rankings})
            ranks[methods] = Ranks(
                any=first_rank(fused, keep_any),
                same=first_rank(fused, keep_same),
                other=first_rank(fused, keep_other),
            )
        targets: set[Target] = {"any"}
        for doc_id in question.pages:
            targets.add("same" if languages.get(doc_id) == question.language else "other")
        results.append(QuestionResult(question, frozenset(targets), ranks, top))
    return results


@dataclass(frozen=True)
class Score:
    questions: int
    hits: dict[int, int]
    """For each cutoff k, the questions with a relevant passage in the top k."""
    mrr: float

    def share(self, k: int) -> float:
        return self.hits[k] / self.questions if self.questions else 0.0


def score(
    results: Sequence[QuestionResult],
    methods: MethodSet,
    target: Target,
    *,
    language: Language | None = None,
) -> Score:
    ranks = [
        r.ranks[methods].get(target)
        for r in results
        if target in r.targets and (language is None or r.question.language == language)
    ]
    hits = {k: sum(1 for rank in ranks if rank is not None and rank <= k) for k in CUTOFFS}
    reciprocal = [1 / rank if rank is not None and rank <= MRR_DEPTH else 0.0 for rank in ranks]
    return Score(len(ranks), hits, sum(reciprocal) / len(ranks) if ranks else 0.0)


def format_report(results: Sequence[QuestionResult], method_sets: Sequence[MethodSet]) -> list[str]:
    """The tables ``sanad eval retrieval`` prints: one per target, one row per method set."""
    answerable = [r for r in results if r.question.answerable]
    lines = [
        f"{len(answerable)} answerable questions "
        f"({_count(answerable, 'ar')} asked in Arabic, {_count(answerable, 'en')} in English). "
        f"hit@k: share with a relevant passage in the top k; MRR@{MRR_DEPTH}: mean of "
        f"1/rank of the first one, 0 below rank {MRR_DEPTH}."
    ]
    k_cols = "".join(f"{'hit@' + str(k):>8}" for k in CUTOFFS)
    for target, description in TARGETS.items():
        n = score(answerable, method_sets[0], target).questions if method_sets else 0
        lines += ["", f"First relevant passage: {description} ({n} questions)"]
        mrr_col = f"MRR@{MRR_DEPTH}"
        lines.append(f"{'methods':<20}{k_cols}{mrr_col:>8}{'ar hit@8':>10}{'en hit@8':>10}")
        for methods in method_sets:
            s = score(answerable, methods, target)
            by_lang = [score(answerable, methods, target, language=lang) for lang in ("ar", "en")]
            lines.append(
                f"{label(methods):<20}"
                + "".join(f"{s.share(k):>8.0%}" for k in CUTOFFS)
                + f"{s.mrr:>8.2f}"
                + "".join(f"{b.share(8):>10.0%}" if b.questions else f"{'-':>10}" for b in by_lang)
            )
    lines += ["", *format_scores(results)]
    return lines


def format_scores(results: Sequence[QuestionResult]) -> list[str]:
    """How the best dense score of questions the documents answer compares with the others."""
    groups = {
        "answerable": [r.top_dense_score for r in results if r.question.answerable],
        "not answerable": [r.top_dense_score for r in results if not r.question.answerable],
    }
    lines = ["Best dense score of each question (cosine similarity):"]
    for name, scores in groups.items():
        values = [s for s in scores if s is not None]
        if values:
            lines.append(
                f"  {name:<15} {len(values):>3} questions: min {min(values):.3f}, "
                f"median {median(values):.3f}, max {max(values):.3f}"
            )
    return lines


def to_json(
    results: Sequence[QuestionResult], method_sets: Sequence[MethodSet]
) -> dict[str, object]:
    """Per-question ranks and the summary, for the results file."""
    answerable = [r for r in results if r.question.answerable]
    summary = []
    for methods in method_sets:
        for target in TARGETS:
            for language in _LANGUAGES:
                s = score(answerable, methods, target, language=language)
                summary.append(
                    {
                        "methods": label(methods),
                        "target": target,
                        "language": language or "all",
                        "questions": s.questions,
                        **{f"hit@{k}": s.hits[k] for k in CUTOFFS},
                        f"mrr@{MRR_DEPTH}": round(s.mrr, 4),
                    }
                )
    per_question = [
        {
            "id": r.question.id,
            "language": r.question.language,
            "answerable": r.question.answerable,
            "top_dense_score": None if r.top_dense_score is None else round(r.top_dense_score, 4),
            "ranks": {
                label(m): {"any": rk.any, "same": rk.same, "other": rk.other}
                for m, rk in r.ranks.items()
            },
        }
        for r in results
    ]
    return {"summary": summary, "questions": per_question}


_LANGUAGES: tuple[Language | None, ...] = (None, "ar", "en")


def _count(results: Sequence[QuestionResult], language: Language) -> int:
    return sum(r.question.language == language for r in results)
