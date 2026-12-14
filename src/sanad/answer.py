"""Answer a question: retrieve passages, ask the model, check its citations.

:meth:`Answerer.stream` yields events as they happen, so a caller can show the sources at
once and the answer as it is written. :meth:`Answerer.answer` waits for the whole answer.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Literal, Protocol

from sanad.chunk import Chunk
from sanad.citations import CitationFilter, check_citations, clean_citations
from sanad.fusion import FusedHit
from sanad.language import Language, detect_language
from sanad.llm import LLM, GenerationStats, LLMError
from sanad.prompt import MAX_SOURCE_CHARS, NOT_FOUND, build_prompt

Outcome = Literal["answered", "uncited", "not_found"]
"""``answered`` cites at least one source; ``uncited`` cites none and should not be trusted;
``not_found`` means the sources do not answer the question."""

NOT_FOUND_REPLY: dict[Language, str] = {
    "en": "The documents do not answer this question.",
    "ar": "لا تجيب الوثائق عن هذا السؤال.",
}


class Searcher(Protocol):
    def search(self, query: str, limit: int) -> list[FusedHit]: ...


@dataclass(frozen=True)
class Source:
    number: int
    """The number the answer cites it by."""
    chunk: Chunk
    cited: bool


@dataclass(frozen=True)
class AnswerStats:
    retrieve_seconds: float
    generate_seconds: float
    """Wall time of the model call, from request to last token."""
    generation: GenerationStats | None
    """Token counts and timings reported by the model; None when it was not called."""


@dataclass(frozen=True)
class Answer:
    question: str
    language: Language
    text: str
    outcome: Outcome
    sources: list[Source]
    """Every passage shown to the model, cited or not, in number order."""
    model: str
    stats: AnswerStats

    @property
    def cited_sources(self) -> list[Source]:
        return [s for s in self.sources if s.cited]


@dataclass(frozen=True)
class SourcesFound:
    sources: list[Source]


@dataclass(frozen=True)
class Thinking:
    text: str


@dataclass(frozen=True)
class AnswerText:
    text: str


@dataclass(frozen=True)
class Done:
    answer: Answer


Event = SourcesFound | Thinking | AnswerText | Done


class Answerer:
    def __init__(
        self,
        retriever: Searcher,
        llm: LLM,
        *,
        top_k: int = 8,
        max_source_chars: int = MAX_SOURCE_CHARS,
    ) -> None:
        self._retriever = retriever
        self._llm = llm
        self._top_k = top_k
        self._max_source_chars = max_source_chars

    def answer(self, question: str) -> Answer:
        for event in self.stream(question):
            if isinstance(event, Done):
                return event.answer
        raise AssertionError("stream ended without an answer")  # pragma: no cover

    def stream(self, question: str) -> Iterator[Event]:
        question = question.strip()
        language = detect_language(question)

        started = time.perf_counter()
        hits = self._retriever.search(question, self._top_k) if question else []
        retrieve_seconds = time.perf_counter() - started

        prompt = build_prompt(
            question,
            [hit.chunk for hit in hits],
            language=language,
            max_chars=self._max_source_chars,
        )
        sources = [Source(n, chunk, False) for n, chunk in enumerate(prompt.sources, start=1)]
        yield SourcesFound(sources)

        if not sources:
            text = NOT_FOUND_REPLY[language]
            yield AnswerText(text)
            stats = AnswerStats(retrieve_seconds, 0.0, None)
            yield Done(Answer(question, language, text, "not_found", [], self._llm.name, stats))
            return

        started = time.perf_counter()
        citations = CitationFilter(len(sources))
        raw = ""
        releasing = False
        generation: GenerationStats | None = None
        for delta in self._llm.stream(prompt.messages):
            if delta.thinking:
                yield Thinking(delta.thinking)
            if delta.text:
                raw += delta.text
                if releasing:
                    ready = citations.feed(delta.text)
                elif _may_be_not_found(raw):
                    continue
                else:
                    # The reply is a real answer: release what was held back.
                    releasing = True
                    ready = citations.feed(raw.lstrip())
                if ready:
                    yield AnswerText(ready)
            if delta.stats:
                generation = delta.stats
        generate_seconds = time.perf_counter() - started
        stats = AnswerStats(retrieve_seconds, generate_seconds, generation)

        if not raw.strip():
            if generation and generation.truncated:
                raise LLMError(
                    f"the model used all {generation.output_tokens} tokens thinking and wrote no "
                    "answer; raise SANAD_LLM_MAX_TOKENS"
                )
            raise LLMError("the model returned an empty answer")

        if not releasing:
            text = NOT_FOUND_REPLY[language]
            yield AnswerText(text)
            outcome: Outcome = "not_found"
            cited: list[int] = []
        else:
            rest = citations.flush().rstrip()
            if rest:
                yield AnswerText(rest)
            text = clean_citations(raw.strip(), len(sources))
            cited = check_citations(raw, len(sources)).cited
            outcome = "answered" if cited else "uncited"

        sources = [replace(s, cited=s.number in cited) for s in sources]
        yield Done(Answer(question, language, text, outcome, sources, self._llm.name, stats))


def _may_be_not_found(raw: str) -> bool:
    """True while the reply so far is, or could still become, the not-found marker."""
    head = raw.lstrip()
    return NOT_FOUND.startswith(head) or head.startswith(NOT_FOUND)
