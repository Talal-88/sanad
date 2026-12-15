from __future__ import annotations

from collections.abc import Iterator, Sequence

import pytest

from sanad.answer import (
    NOT_FOUND_REPLY,
    Answerer,
    AnswerText,
    Done,
    Event,
    SourcesFound,
    Thinking,
    Withdrawn,
)
from sanad.chunk import Chunk
from sanad.fusion import FusedHit
from sanad.llm import Delta, FakeLLM, GenerationStats, LLMError, Message
from sanad.prompt import source_block


class StubRetriever:
    def __init__(self, chunks: Sequence[Chunk]) -> None:
        self.chunks = list(chunks)
        self.queries: list[tuple[str, int]] = []

    def search(self, query: str, limit: int) -> list[FusedHit]:
        self.queries.append((query, limit))
        return [
            FusedHit(c, 1 / (61 + i), {"dense": i + 1}) for i, c in enumerate(self.chunks[:limit])
        ]


def _events(answerer: Answerer, question: str) -> list[Event]:
    return list(answerer.stream(question))


def _streamed_text(events: list[Event]) -> str:
    return "".join(e.text for e in events if isinstance(e, AnswerText))


def test_streams_sources_then_a_cited_answer(sample_chunks: list[Chunk]) -> None:
    retriever = StubRetriever(sample_chunks)
    llm = FakeLLM("Fees are refunded in full [4]. Absence warnings are issued [3, 9].")
    events = _events(Answerer(retriever, llm, top_k=6), "  How are fees refunded?  ")

    assert retriever.queries == [("How are fees refunded?", 6)]
    first = events[0]
    assert isinstance(first, SourcesFound)
    assert [s.number for s in first.sources] == [1, 2, 3, 4]
    assert not any(s.cited for s in first.sources)

    expected = "Fees are refunded in full [4]. Absence warnings are issued [3]."
    assert _streamed_text(events) == expected

    done = events[-1]
    assert isinstance(done, Done)
    answer = done.answer
    assert answer.text == expected
    assert answer.outcome == "answered"
    assert answer.language == "en"
    assert answer.model == "fake"
    assert [s.number for s in answer.cited_sources] == [3, 4]
    assert answer.cited_sources[1].chunk.id == "handbook:s002"
    assert answer.stats.generation is not None

    (messages,) = llm.calls
    assert "[4] Fees › Refunds" in messages[1].content


def test_thinking_is_passed_on_before_the_answer(sample_chunks: list[Chunk]) -> None:
    llm = FakeLLM("Refunded [4].", thinking="The refund rule is in source 4.")
    events = _events(Answerer(StubRetriever(sample_chunks), llm), "Refunds?")
    kinds = [type(e).__name__ for e in events]
    assert kinds.index("Thinking") < kinds.index("AnswerText")
    thinking = [e for e in events if isinstance(e, Thinking)]
    assert thinking == [Thinking("The refund rule is in source 4.")]


@pytest.mark.parametrize(
    "reply", ["NOT_FOUND", "  NOT_FOUND\n", "NOT_FOUND. The sources cover fees."]
)
def test_not_found_reply_is_replaced_by_a_message(sample_chunks: list[Chunk], reply: str) -> None:
    events = _events(Answerer(StubRetriever(sample_chunks), FakeLLM(reply)), "Who won in 1990?")
    assert _streamed_text(events) == NOT_FOUND_REPLY["en"]
    assert not any(isinstance(e, Withdrawn) for e in events)  # nothing was shown to withdraw
    done = events[-1]
    assert isinstance(done, Done)
    assert done.answer.outcome == "not_found"
    assert done.answer.cited_sources == []
    assert len(done.answer.sources) == 4


def test_not_found_message_follows_the_question_language(sample_chunks: list[Chunk]) -> None:
    answer = Answerer(StubRetriever(sample_chunks), FakeLLM("NOT_FOUND")).answer("من فاز؟")
    assert answer.language == "ar"
    assert answer.text == NOT_FOUND_REPLY["ar"]


def test_reply_that_only_starts_like_the_marker_is_kept(sample_chunks: list[Chunk]) -> None:
    llm = FakeLLM("NOTE: fees are refunded [4].")
    events = _events(Answerer(StubRetriever(sample_chunks), llm), "Refunds?")
    assert _streamed_text(events) == "NOTE: fees are refunded [4]."


@pytest.mark.parametrize(
    ("reply", "question"),
    [
        ("The sources do not name them.  \nNOT_FOUND", "What are the four pillars?"),
        ("Fees are refunded [4]. NOT_FOUND.", "Who won in 1990?"),
        # q48 of the evaluation, as qwen3:4b-instruct wrote it
        ("لم يُذكر في المصادر الأربعة محورات رؤية عُمان 2040 بشكل محدد.  \nNOT_FOUND", "ما المحاور؟"),
    ],
)
def test_reply_that_ends_with_the_marker_is_withdrawn(
    sample_chunks: list[Chunk], reply: str, question: str
) -> None:
    events = _events(Answerer(StubRetriever(sample_chunks), FakeLLM(reply)), question)
    kinds = [type(e).__name__ for e in events]
    withdrawn = kinds.index("Withdrawn")
    before = _streamed_text(events[:withdrawn])
    assert before.strip() and "NOT" not in before
    done = events[-1]
    assert isinstance(done, Done)
    assert _streamed_text(events[withdrawn:]) == done.answer.text
    assert done.answer.text == NOT_FOUND_REPLY[done.answer.language]
    assert done.answer.outcome == "not_found"
    assert done.answer.cited_sources == []


@pytest.mark.parametrize("reply", ["Fees are refunded [4]. NOTE", "Refunds are paid in OMAN [4]."])
def test_end_that_only_looks_like_the_marker_is_released(
    sample_chunks: list[Chunk], reply: str
) -> None:
    events = _events(Answerer(StubRetriever(sample_chunks), FakeLLM(reply)), "Refunds?")
    assert not any(isinstance(e, Withdrawn) for e in events)
    done = events[-1]
    assert isinstance(done, Done)
    assert _streamed_text(events) == done.answer.text == reply
    assert done.answer.outcome == "answered"


def test_answer_without_citations_is_flagged(sample_chunks: list[Chunk]) -> None:
    llm = FakeLLM("Fees are refunded [9].")
    answer = Answerer(StubRetriever(sample_chunks), llm).answer("Refunds?")
    assert answer.outcome == "uncited"
    assert answer.text == "Fees are refunded."
    assert answer.cited_sources == []


def test_no_passages_means_no_model_call(sample_chunks: list[Chunk]) -> None:
    llm = FakeLLM("should not be used")
    answer = Answerer(StubRetriever([]), llm).answer("Refunds?")
    assert answer.outcome == "not_found"
    assert answer.text == NOT_FOUND_REPLY["en"]
    assert answer.stats.generation is None
    assert llm.calls == []


def test_blank_question_is_not_searched(sample_chunks: list[Chunk]) -> None:
    retriever = StubRetriever(sample_chunks)
    answer = Answerer(retriever, FakeLLM("x")).answer("   ")
    assert answer.outcome == "not_found"
    assert retriever.queries == []


def test_source_budget_limits_the_passages(sample_chunks: list[Chunk]) -> None:
    budget = len(source_block(1, sample_chunks[0]))
    answerer = Answerer(
        StubRetriever(sample_chunks), FakeLLM("Notice [1]."), max_source_chars=budget
    )
    answer = answerer.answer("Notice period?")
    assert [s.number for s in answer.sources] == [1]


class ThinkingOnlyLLM:
    """Spends its whole budget thinking, as a reasoning model can."""

    def __init__(self, truncated: bool) -> None:
        self.truncated = truncated

    @property
    def name(self) -> str:
        return "thinker"

    def stream(self, messages: Sequence[Message]) -> Iterator[Delta]:
        yield Delta(thinking="Let me think about this for a long time")
        yield Delta(stats=GenerationStats(900, 2048, 0.0, 1.0, 170.0, self.truncated))


def test_reply_cut_off_while_thinking_says_which_setting_to_raise(
    sample_chunks: list[Chunk],
) -> None:
    answerer = Answerer(StubRetriever(sample_chunks), ThinkingOnlyLLM(truncated=True))
    with pytest.raises(LLMError, match=r"all 2048 tokens thinking.*SANAD_LLM_MAX_TOKENS"):
        answerer.answer("Refunds?")


def test_empty_reply_is_an_error(sample_chunks: list[Chunk]) -> None:
    answerer = Answerer(StubRetriever(sample_chunks), ThinkingOnlyLLM(truncated=False))
    with pytest.raises(LLMError, match=r"empty answer"):
        answerer.answer("Refunds?")
