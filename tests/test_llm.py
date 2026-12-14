from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from sanad.config import Settings
from sanad.llm import Delta, FakeLLM, LLMError, Message, OllamaLLM, make_llm

QUESTION = [Message("system", "Be brief."), Message("user", "What is 2+2?")]


def _ndjson(*lines: dict[str, Any]) -> bytes:
    return b"".join(json.dumps(line).encode() + b"\n" for line in lines)


DONE = {
    "done": True,
    "done_reason": "stop",
    "prompt_eval_count": 24,
    "eval_count": 167,
    "load_duration": 9_000_000_000,
    "prompt_eval_duration": 650_000_000,
    "eval_duration": 15_500_000_000,
}


def _llm(handler: Callable[[httpx.Request], httpx.Response], **kwargs: Any) -> OllamaLLM:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OllamaLLM("http://ollama.test:11434/", "qwen3:4b", client=client, **kwargs)


def test_streams_thinking_then_text_then_stats() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://ollama.test:11434/api/chat"
        sent.append(json.loads(request.content))
        body = _ndjson(
            {"message": {"role": "assistant", "content": "", "thinking": "Two and two"}},
            {"message": {"role": "assistant", "content": "", "thinking": " make four."}},
            {"message": {"role": "assistant", "content": "4"}},
            {"message": {"role": "assistant", "content": "."}},
            {"message": {"role": "assistant", "content": ""}, **DONE},
        )
        return httpx.Response(200, content=body)

    deltas = list(_llm(handler, context=4096, max_tokens=512).stream(QUESTION))

    assert deltas[:4] == [
        Delta(thinking="Two and two"),
        Delta(thinking=" make four."),
        Delta(text="4"),
        Delta(text="."),
    ]
    stats = deltas[4].stats
    assert stats is not None
    assert (stats.prompt_tokens, stats.output_tokens) == (24, 167)
    assert stats.load_seconds == pytest.approx(9.0)
    assert stats.generate_seconds == pytest.approx(15.5)
    assert not stats.truncated

    (body,) = sent
    assert body["model"] == "qwen3:4b"
    assert body["stream"] is True
    assert "think" not in body
    assert body["options"] == {"num_ctx": 4096, "num_predict": 512, "seed": 0}
    assert body["messages"] == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "What is 2+2?"},
    ]


def test_reports_a_reply_cut_at_the_token_limit() -> None:
    body = _ndjson({"message": {"content": "4"}}, {**DONE, "done_reason": "length"})
    deltas = list(_llm(lambda r: httpx.Response(200, content=body)).stream(QUESTION))
    assert deltas[-1].stats is not None
    assert deltas[-1].stats.truncated


def test_missing_model_says_how_to_pull_it() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'qwen3:4b' not found"})

    with pytest.raises(LLMError, match=r"run: ollama pull qwen3:4b"):
        list(_llm(handler).stream(QUESTION))


def test_other_http_errors_include_ollamas_message() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "out of memory"})

    with pytest.raises(LLMError, match=r"HTTP 500: out of memory"):
        list(_llm(handler).stream(QUESTION))


def test_error_in_the_middle_of_a_stream() -> None:
    body = _ndjson({"message": {"content": "4"}}, {"error": "model runner crashed"})
    with pytest.raises(LLMError, match=r"model runner crashed"):
        list(_llm(lambda r: httpx.Response(200, content=body)).stream(QUESTION))


def test_stream_that_ends_early_is_an_error() -> None:
    body = _ndjson({"message": {"content": "4"}})
    with pytest.raises(LLMError, match=r"before it was done"):
        list(_llm(lambda r: httpx.Response(200, content=body)).stream(QUESTION))


def test_unreachable_ollama() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(LLMError, match=r"cannot reach Ollama at http://ollama.test:11434/"):
        list(_llm(handler).stream(QUESTION))


def test_seed_can_be_left_out() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, content=_ndjson(DONE))

    list(_llm(handler, seed=None).stream(QUESTION))
    assert "seed" not in sent[0]["options"]


@pytest.mark.parametrize("think", [False, True])
def test_think_is_sent_only_when_set(think: bool) -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, content=_ndjson(DONE))

    list(_llm(handler, think=think).stream(QUESTION))
    assert sent[0]["think"] is think


def test_make_llm_uses_the_settings() -> None:
    settings = Settings(llm_model="qwen3:1.7b", llm_context=4096, llm_max_tokens=1024)
    with make_llm(settings) as llm:
        assert llm.name == "qwen3:1.7b"


def test_fake_llm_streams_in_small_pieces_and_records_calls() -> None:
    llm = FakeLLM("Four [1].", thinking="easy")
    deltas = list(llm.stream(QUESTION))
    assert deltas[0] == Delta(thinking="easy")
    assert "".join(d.text for d in deltas) == "Four [1]."
    assert all(len(d.text) <= 3 for d in deltas)
    assert deltas[-1].stats is not None
    assert llm.calls == [QUESTION]


def test_fake_llm_can_compute_its_reply() -> None:
    llm = FakeLLM(lambda messages: messages[-1].content.upper())
    assert "".join(d.text for d in llm.stream(QUESTION)) == "WHAT IS 2+2?"
