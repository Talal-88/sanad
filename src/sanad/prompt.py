"""Build the prompt that asks the model for an answer grounded in numbered sources.

The retrieved passages are shown as sources ``[1]`` to ``[n]`` in rank order, and the model
must cite them by number. Only the end of the passage heading and the text are shown: page
numbers and document ids stay out of the prompt, so the model cites numbers rather than
inventing its own reference format. Sanad turns the numbers back into exact citations.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sanad.chunk import Chunk
from sanad.language import LANGUAGE_NAMES, Language, detect_language
from sanad.llm import Message

MAX_SOURCE_CHARS = 12_000
"""Most characters of sources per prompt. Eight passages are usually about 7,000 characters;
with the instructions and the model's reasoning this stays well inside an 8K-token context."""

NOT_FOUND = "NOT_FOUND"
"""What the model replies, alone, when the sources do not answer the question."""

SYSTEM_PROMPT = f"""\
You answer questions using only the numbered sources the user gives you. The sources are \
passages from official documents, in Arabic or in English.

Rules:
- Use only facts stated in the sources. Do not add outside knowledge.
- After each sentence, cite the sources it uses by number in square brackets, such as [2] or \
[1][3].
- Write the answer in the language the user asks for, whatever the language of the sources.
- Keep the answer short and direct: a few sentences, or a short list.
- If the sources do not answer the question, reply with exactly {NOT_FOUND} and nothing else.
"""


@dataclass(frozen=True)
class Prompt:
    messages: list[Message]
    sources: list[Chunk]
    """The passages shown to the model: ``sources[n - 1]`` is source ``[n]``."""
    language: Language


def source_block(number: int, chunk: Chunk) -> str:
    heading = chunk.short_heading
    title = f"[{number}] {heading}" if heading else f"[{number}]"
    return f"{title}\n{chunk.text.strip()}"


def build_prompt(
    question: str,
    passages: Sequence[Chunk],
    *,
    language: Language | None = None,
    max_chars: int = MAX_SOURCE_CHARS,
) -> Prompt:
    """Number the passages, in order, until ``max_chars`` is reached, and ask the question.

    The first passage is always included, however long. Later ones that do not fit are left
    out rather than skipped over, so a lower-ranked passage never takes the place of a
    higher-ranked one.
    """
    question = question.strip()
    lang = language or detect_language(question)
    sources: list[Chunk] = []
    blocks: list[str] = []
    used = 0
    for chunk in passages:
        block = source_block(len(sources) + 1, chunk)
        if sources and used + len(block) > max_chars:
            break
        sources.append(chunk)
        blocks.append(block)
        used += len(block)

    user = (
        "Sources:\n\n"
        + "\n\n".join(blocks)
        + f"\n\nQuestion: {question}\n\n"
        + f"Answer in {LANGUAGE_NAMES[lang]} and cite the sources by number, such as [1]."
    )
    return Prompt(
        messages=[Message("system", SYSTEM_PROMPT), Message("user", user)],
        sources=sources,
        language=lang,
    )
