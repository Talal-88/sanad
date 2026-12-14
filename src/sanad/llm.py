"""Chat with a local language model served by Ollama.

Replies are streamed as :class:`Delta` pieces. Reasoning models think before they answer;
Ollama returns that reasoning separately, so a delta carries either answer ``text`` or
``thinking``, and the last one carries the :class:`GenerationStats`.

``think`` is sent only when it is set. A model that always reasons, such as the
``qwen3:4b`` build, ignores ``think: false`` and Ollama then mixes the reasoning into the
answer text, so by default the choice is left to the model.

A reply can be stopped from another thread with ``cancel()``: the API does this when the
person stops a question, so the model does not go on reading a prompt nobody is waiting for.

Tests and CI use :class:`FakeLLM`, which needs no Ollama.
"""

from __future__ import annotations

import json
import socket
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import suppress
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Literal, Protocol, runtime_checkable

import httpx

from sanad.config import Settings

Role = Literal["system", "user", "assistant"]

TIMEOUT = httpx.Timeout(5.0, read=600.0)
"""A long read timeout: on a CPU the first token can take minutes for a long prompt."""


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


@dataclass(frozen=True)
class GenerationStats:
    prompt_tokens: int
    output_tokens: int
    """Every generated token, thinking included."""
    load_seconds: float
    prompt_seconds: float
    generate_seconds: float
    truncated: bool
    """The model hit the token limit before it finished."""


@dataclass(frozen=True)
class Delta:
    """One streamed piece of a reply."""

    text: str = ""
    thinking: str = ""
    stats: GenerationStats | None = None


class LLMError(RuntimeError):
    """The model could not be reached or failed to reply."""


class LLM(Protocol):
    @property
    def name(self) -> str: ...

    def stream(self, messages: Sequence[Message]) -> Iterator[Delta]: ...


@runtime_checkable
class Cancellable(Protocol):
    """A model whose reply can be stopped from another thread."""

    def cancel(self) -> None:
        """End the reply in progress, and any reply started before :meth:`resume`."""

    def resume(self) -> None:
        """Let replies run again."""


class OllamaLLM:
    """Streams chat replies from Ollama's ``/api/chat``."""

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        context: int = 8192,
        max_tokens: int = 2048,
        seed: int | None = 0,
        think: bool | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._url = base_url.rstrip("/") + "/api/chat"
        self._base_url = base_url
        self._model = model
        self._options: dict[str, int] = {"num_ctx": context, "num_predict": max_tokens}
        if seed is not None:
            # Same prompt, same seed, same machine: same reply. Keeps runs comparable.
            self._options["seed"] = seed
        self._think = think
        self._client = client or httpx.Client(
            timeout=TIMEOUT,
            # A new connection for each reply, so cancel() can find the reply's socket.
            limits=httpx.Limits(max_keepalive_connections=0),
        )
        self._lock = threading.Lock()
        self._cancelled = False
        self._socket: socket.socket | None = None

    @property
    def name(self) -> str:
        return self._model

    def stream(self, messages: Sequence[Message]) -> Iterator[Delta]:
        body = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "options": self._options,
        }
        if self._think is not None:
            body["think"] = self._think
        if self._cancelled:
            return
        try:
            with self._client.stream(
                "POST", self._url, json=body, extensions={"trace": self._trace}
            ) as response:
                if response.is_error:
                    response.read()
                    raise self._http_error(response)
                for line in response.iter_lines():
                    if not line.strip():
                        continue
                    data: dict[str, Any] = json.loads(line)
                    if "error" in data:
                        raise LLMError(f"Ollama failed while replying: {data['error']}")
                    message = data.get("message") or {}
                    text = message.get("content") or ""
                    thinking = message.get("thinking") or ""
                    if text or thinking:
                        yield Delta(text=text, thinking=thinking)
                    if data.get("done"):
                        yield Delta(stats=_stats(data))
                        return
        except httpx.HTTPError as exc:
            if self._cancelled:
                return
            raise self._request_error(exc) from exc
        finally:
            with self._lock:
                self._socket = None
        if not self._cancelled:
            raise LLMError("Ollama closed the reply before it was done")

    def cancel(self) -> None:
        """End the reply in progress from any thread; replies end at once until :meth:`resume`.

        Ollama sends nothing, not even the response headers, until the first token, and on a
        CPU reading the prompt takes a minute or more. Closing the stream would wait for that
        token, so this shuts down the socket instead: the blocked read ends at once, and
        Ollama stops once it sees the connection has gone.
        """
        with self._lock:
            self._cancelled = True
            if self._socket is not None:
                _shutdown(self._socket)

    def resume(self) -> None:
        with self._lock:
            self._cancelled = False

    def _trace(self, event: str, info: dict[str, Any]) -> None:
        # httpcore reports each connection it opens; keep the socket for cancel().
        if event != "connection.connect_tcp.complete":
            return
        sock = info["return_value"].get_extra_info("socket")
        with self._lock:
            self._socket = sock
            if self._cancelled:
                _shutdown(sock)

    def _request_error(self, exc: httpx.HTTPError) -> LLMError:
        if isinstance(exc, httpx.ConnectError):
            return LLMError(
                f"cannot reach Ollama at {self._base_url}; is it running? (ollama serve)"
            )
        if isinstance(exc, httpx.TimeoutException):
            return LLMError(f"Ollama did not reply within {TIMEOUT.read:.0f} s")
        return LLMError(f"request to Ollama failed: {exc}")

    def _http_error(self, response: httpx.Response) -> LLMError:
        try:
            detail = str(response.json().get("error", response.text))
        except ValueError:
            detail = response.text
        if response.status_code == 404:
            return LLMError(f"model {self._model} not found; run: ollama pull {self._model}")
        return LLMError(f"Ollama returned HTTP {response.status_code}: {detail}")

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> OllamaLLM:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


def _shutdown(sock: socket.socket) -> None:
    with suppress(OSError):  # already closed
        sock.shutdown(socket.SHUT_RDWR)


def _stats(data: dict[str, Any]) -> GenerationStats:
    def seconds(key: str) -> float:
        return float(data.get(key, 0)) / 1e9

    return GenerationStats(
        prompt_tokens=int(data.get("prompt_eval_count", 0)),
        output_tokens=int(data.get("eval_count", 0)),
        load_seconds=seconds("load_duration"),
        prompt_seconds=seconds("prompt_eval_duration"),
        generate_seconds=seconds("eval_duration"),
        truncated=data.get("done_reason") == "length",
    )


@dataclass(frozen=True)
class OllamaStatus:
    reachable: bool
    model_available: bool
    detail: str


def check_ollama(settings: Settings, client: httpx.Client | None = None) -> OllamaStatus:
    """Check that Ollama answers and that the configured model has been pulled."""
    url = str(settings.ollama_url).rstrip("/") + "/api/tags"
    owns_client = client is None
    http = client or httpx.Client(timeout=3.0)
    try:
        response = http.get(url)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        return OllamaStatus(False, False, f"cannot reach Ollama at {settings.ollama_url}: {exc}")
    finally:
        if owns_client:
            http.close()

    names = {m.get("name", "") for m in response.json().get("models", [])}
    # Ollama reports "qwen3:4b"; a bare "qwen3" means the ":latest" tag.
    wanted = settings.llm_model if ":" in settings.llm_model else f"{settings.llm_model}:latest"
    if wanted in names:
        return OllamaStatus(True, True, f"model {wanted} is available")
    return OllamaStatus(True, False, f"model {wanted} not found; run: ollama pull {wanted}")


def make_llm(settings: Settings) -> OllamaLLM:
    """The configured Ollama model."""
    return OllamaLLM(
        str(settings.ollama_url),
        settings.llm_model,
        context=settings.llm_context,
        max_tokens=settings.llm_max_tokens,
        think=settings.llm_think,
    )


Reply = str | Callable[[Sequence[Message]], str]


class FakeLLM:
    """A scripted model for tests. It records every conversation it is sent.

    The reply is streamed in pieces of a few characters, so code that reads the stream must
    cope with markers such as ``[12]`` arriving split across pieces, as they do from Ollama.
    """

    def __init__(self, reply: Reply = "", *, thinking: str = "", piece: int = 3) -> None:
        self._reply = reply
        self._thinking = thinking
        self._piece = piece
        self._cancelled = threading.Event()
        self.calls: list[list[Message]] = []

    @property
    def name(self) -> str:
        return "fake"

    def close(self) -> None:
        """Nothing to release; present so it can stand in for :class:`OllamaLLM`."""

    def cancel(self) -> None:
        self._cancelled.set()

    def resume(self) -> None:
        self._cancelled.clear()

    def stream(self, messages: Sequence[Message]) -> Iterator[Delta]:
        self.calls.append(list(messages))
        text = self._reply(messages) if callable(self._reply) else self._reply
        if self._thinking:
            yield Delta(thinking=self._thinking)
        for start in range(0, len(text), self._piece):
            if self._cancelled.is_set():
                return
            yield Delta(text=text[start : start + self._piece])
        prompt = sum(len(m.content) for m in messages)
        yield Delta(
            stats=GenerationStats(
                prompt_tokens=prompt // 4,
                output_tokens=(len(self._thinking) + len(text)) // 4,
                load_seconds=0.0,
                prompt_seconds=0.0,
                generate_seconds=0.0,
                truncated=False,
            )
        )
