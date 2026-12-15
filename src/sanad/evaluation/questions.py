"""The evaluation question set: questions, the pages that answer them, and expected figures.

A passage counts as relevant to a question when it comes from a page the question lists for
its document. Relevance is judged by page, not by passage, so a passage from the right page
counts even when the answer sits in another passage of that page.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

from sanad.chunk import Chunk
from sanad.citations import CITATION
from sanad.language import Language, detect_language

DEFAULT_QUESTIONS = Path("eval/questions.yaml")

_KEYS = {"id", "language", "question", "pages", "figures"}
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")
_THOUSANDS = re.compile(r"(?<=\d)[,٬](?=\d{3}(?!\d))")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


class QuestionSetError(ValueError):
    """The question file is malformed."""


@dataclass(frozen=True)
class Question:
    id: str
    language: Language
    text: str
    pages: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    """For each document, the pages that answer the question. Empty when none does."""
    figures: tuple[tuple[Decimal, ...], ...] = ()
    """Numbers a correct answer states; each item holds alternatives, any one of which is
    enough."""

    @property
    def answerable(self) -> bool:
        return bool(self.pages)

    def is_relevant(self, chunk: Chunk) -> bool:
        """True when the chunk spans a page that answers the question."""
        pages = self.pages.get(chunk.doc_id, ())
        return any(chunk.page_start <= page <= chunk.page_end for page in pages)


def numbers_in(text: str) -> set[Decimal]:
    """Every number written in the text, with Arabic-Indic digits read as digits.

    Citation markers such as ``[2]`` are left out, and thousands separators are dropped, so
    ``"6,264"`` is 6264. Numbers compare by value: ``1.800`` equals ``1.8``.
    """
    text = CITATION.sub(" ", text).translate(_DIGITS)
    return {Decimal(match) for match in _NUMBER.findall(_THOUSANDS.sub("", text))}


def missing_figures(question: Question, text: str) -> list[tuple[Decimal, ...]]:
    """The expected figures the text does not state."""
    found = numbers_in(text)
    return [alternatives for alternatives in question.figures if found.isdisjoint(alternatives)]


def load_questions(path: Path) -> list[Question]:
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return parse_questions(data)


def parse_questions(data: object) -> list[Question]:
    """Build and check the questions read from YAML."""
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise QuestionSetError("the file must hold a list under `questions`")
    questions: list[Question] = []
    seen: set[str] = set()
    for n, item in enumerate(data["questions"], start=1):
        question = _parse_question(item, n)
        if question.id in seen:
            raise QuestionSetError(f"duplicate question id: {question.id}")
        seen.add(question.id)
        questions.append(question)
    if not questions:
        raise QuestionSetError("the file holds no questions")
    return questions


def _parse_question(item: object, n: int) -> Question:
    if not isinstance(item, dict):
        raise QuestionSetError(f"question {n} is not a mapping")
    qid = item.get("id")
    if not isinstance(qid, str) or not qid:
        raise QuestionSetError(f"question {n} has no id")
    where = f"question {qid}"
    unknown = set(item) - _KEYS
    if unknown:
        raise QuestionSetError(f"{where}: unknown field {', '.join(sorted(map(str, unknown)))}")

    language = item.get("language")
    if language not in ("ar", "en"):
        raise QuestionSetError(f"{where}: language must be ar or en")
    text = item.get("question")
    if not isinstance(text, str) or not text.strip():
        raise QuestionSetError(f"{where}: the question is empty")
    if detect_language(text) != language:
        raise QuestionSetError(f"{where}: the question is not written in {language}")

    pages = _parse_pages(item.get("pages", {}), where)
    figures = _parse_figures(item.get("figures", []), where)
    if figures and not pages:
        raise QuestionSetError(f"{where}: figures need the pages that state them")
    return Question(qid, language, text.strip(), pages, figures)


def _parse_pages(value: object, where: str) -> dict[str, tuple[int, ...]]:
    if not isinstance(value, dict):
        raise QuestionSetError(f"{where}: pages must map document ids to page lists")
    pages: dict[str, tuple[int, ...]] = {}
    for doc_id, numbers in value.items():
        if (
            not isinstance(numbers, list)
            or not numbers
            or not all(isinstance(p, int) and not isinstance(p, bool) and p >= 1 for p in numbers)
        ):
            raise QuestionSetError(f"{where}: pages of {doc_id} must be a list of page numbers")
        pages[str(doc_id)] = tuple(numbers)
    return pages


def _parse_figures(value: object, where: str) -> tuple[tuple[Decimal, ...], ...]:
    if not isinstance(value, list):
        raise QuestionSetError(f"{where}: figures must be a list")
    figures: list[tuple[Decimal, ...]] = []
    for item in value:
        alternatives = item if isinstance(item, list) else [item]
        if not alternatives:
            raise QuestionSetError(f"{where}: an empty list of alternative figures")
        figures.append(tuple(_number(a, where) for a in alternatives))
    return tuple(figures)


def _number(value: object, where: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        raise QuestionSetError(f"{where}: figure {value!r} is not a number")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise QuestionSetError(f"{where}: figure {value!r} is not a number") from None
    if number < 0:
        raise QuestionSetError(f"{where}: write figure {value!r} without its sign")
    return number


def check_against_chunks(questions: Sequence[Question], chunks: Iterable[Chunk]) -> list[str]:
    """Problems that make a question's pages or figures disagree with the ingested text.

    A document or page that no chunk covers means the question cannot be scored as written.
    A figure missing from a document's answering pages often means the extracted text of that
    page is garbled there; the question still holds for the other document.
    """
    text_by_page: dict[tuple[str, int], list[str]] = {}
    for chunk in chunks:
        for page in range(chunk.page_start, chunk.page_end + 1):
            text_by_page.setdefault((chunk.doc_id, page), []).append(chunk.text)
    documents = {doc_id for doc_id, _ in text_by_page}

    problems: list[str] = []
    for question in questions:
        for doc_id, pages in question.pages.items():
            if doc_id not in documents:
                problems.append(f"{question.id}: no ingested chunks for document {doc_id}")
                continue
            missing = [p for p in pages if (doc_id, p) not in text_by_page]
            if missing:
                listed = ", ".join(map(str, missing))
                problems.append(f"{question.id}: no chunk covers {doc_id} page {listed}")
            text = "\n".join(t for p in pages for t in text_by_page.get((doc_id, p), []))
            found = numbers_in(text)
            for alternatives in question.figures:
                if found.isdisjoint(alternatives):
                    figure = " or ".join(str(a) for a in alternatives)
                    problems.append(
                        f"{question.id}: {figure} is not in the text of {doc_id} "
                        f"page {', '.join(map(str, pages))}"
                    )
    return problems
