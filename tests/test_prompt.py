from __future__ import annotations

import pytest

from sanad.chunk import Chunk
from sanad.language import Language, detect_language
from sanad.prompt import NOT_FOUND, SYSTEM_PROMPT, build_prompt, source_block


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("What are the goals for the health sector?", "en"),
        ("ما أهداف قطاع الصحة؟", "ar"),
        ("ما أولويات رؤية عمان 2040 في قطاع ICT؟", "ar"),
        ("What does the document say about التنويع الاقتصادي?", "en"),
        ("ﻣﺎ ﻫﻲ ﺍﻷﻭﻟﻮﻳﺎﺕ", "ar"),  # presentation forms, as some PDFs produce
        ("2040?", "en"),
        ("", "en"),
    ],
)
def test_detect_language(text: str, expected: Language) -> None:
    assert detect_language(text) == expected


def test_sources_are_numbered_in_rank_order(sample_chunks: list[Chunk]) -> None:
    prompt = build_prompt("How are fees refunded?", sample_chunks)

    assert prompt.sources == sample_chunks
    assert prompt.language == "en"
    system, user = prompt.messages
    assert system.role == "system"
    assert system.content == SYSTEM_PROMPT
    assert NOT_FOUND in system.content
    assert user.role == "user"
    assert user.content.startswith("Sources:\n\n[1] الباب الثالث › الفصل الأول\n")
    assert "\n\n[2]\nيستحق العامل" in user.content  # a passage without a heading
    assert "\n\n[4] Fees › Refunds\nTuition fees" in user.content
    assert user.content.index("[3]") < user.content.index("[4]")


def test_question_and_answer_language_come_last(sample_chunks: list[Chunk]) -> None:
    english = build_prompt("  How are fees refunded?  ", sample_chunks).messages[1].content
    assert english.endswith(
        "Question: How are fees refunded?\n\n"
        "Answer in English and cite the sources by number, such as [1]."
    )
    arabic = build_prompt("كيف تسترد الرسوم؟", sample_chunks)
    assert arabic.language == "ar"
    assert arabic.messages[1].content.endswith(
        "Answer in Arabic and cite the sources by number, such as [1]."
    )


def test_language_can_be_given(sample_chunks: list[Chunk]) -> None:
    assert build_prompt("Fees?", sample_chunks, language="ar").language == "ar"


def test_only_the_last_two_heading_levels_are_shown() -> None:
    chunk = Chunk(
        id="v:s009",
        doc_id="v",
        text="نظام صحي رائد.",
        page_start=30,
        page_end=30,
        heading="رؤيتنا › أولوياتنا الوطنية › الصحة › نظام صحي رائد بمعايير عالمية",
    )
    assert source_block(3, chunk) == "[3] الصحة › نظام صحي رائد بمعايير عالمية\nنظام صحي رائد."


def test_prompt_leaves_out_page_numbers_and_document_ids(sample_chunks: list[Chunk]) -> None:
    content = build_prompt("Fees?", sample_chunks).messages[1].content
    assert "handbook" not in content
    assert "p. 7" not in content


def test_sources_stop_at_the_character_budget(sample_chunks: list[Chunk]) -> None:
    first_two = sum(len(source_block(n, c)) for n, c in enumerate(sample_chunks[:2], start=1))
    prompt = build_prompt("Fees?", sample_chunks, max_chars=first_two)
    assert prompt.sources == sample_chunks[:2]
    assert "[3]" not in prompt.messages[1].content


def test_first_source_is_kept_even_when_too_long(sample_chunks: list[Chunk]) -> None:
    prompt = build_prompt("Fees?", sample_chunks, max_chars=10)
    assert prompt.sources == sample_chunks[:1]


def test_no_passages() -> None:
    prompt = build_prompt("Fees?", [])
    assert prompt.sources == []
    assert prompt.messages[1].content.startswith("Sources:\n\n\n\nQuestion: Fees?")
