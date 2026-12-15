"""The ``sanad`` command-line interface."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import typer

from sanad import __version__
from sanad.answer import Answer, Answerer, AnswerText, Done, Event, Thinking, Withdrawn
from sanad.bge import EmbedderUnavailableError
from sanad.config import SearchMethod, Settings, get_settings
from sanad.download import DownloadError, download, make_client
from sanad.embed import Embedder, make_embedder
from sanad.evaluation.answers import (
    Run,
    append_result,
    failed,
    format_summary,
    judge,
    progress_line,
    read_results,
    summarize,
)
from sanad.evaluation.questions import (
    DEFAULT_QUESTIONS,
    Question,
    QuestionSetError,
    check_against_chunks,
    load_questions,
)
from sanad.evaluation.retrieval import (
    ALL_METHODS,
    METHOD_SETS,
    evaluate_retrieval,
    format_report,
    to_json,
)
from sanad.index import IndexStateError, build_index, outdated, read_meta
from sanad.ingest import CHUNKS_FILE, IngestError, ingest, load_chunks
from sanad.language import Language
from sanad.llm import LLMError, check_ollama, make_llm
from sanad.ocr import available_languages, find_tessdata
from sanad.retrieve import CANDIDATES, Retriever
from sanad.sources import Language as SourceLanguage
from sanad.sources import load_sources

app = typer.Typer(
    name="sanad",
    help="Cross-lingual question answering over Oman Vision 2040, with exact citations.",
    no_args_is_help=True,
    add_completion=False,
)
eval_app = typer.Typer(
    help="Measure retrieval and answers on the evaluation question set.",
    no_args_is_help=True,
)
app.add_typer(eval_app, name="eval")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"sanad {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show the version."
    ),
) -> None:
    """Sanad command-line tools."""


@app.command("config")
def show_config() -> None:
    """Print the active settings."""
    settings = get_settings()
    for name, value in settings.model_dump().items():
        typer.echo(f"{name:<16} {value}")


@app.command("download")
def download_sources() -> None:
    """Download the documents listed in the sources file into the raw data folder."""
    settings = get_settings()
    failures = 0
    with make_client() as client:
        for source in load_sources(settings.sources_file):
            try:
                result = download(source, settings.raw_dir, client)
            except DownloadError as exc:
                failures += 1
                typer.echo(f"[FAIL] {exc}", err=True)
                continue
            size_mb = result.path.stat().st_size / 1_000_000
            typer.echo(f"[ok  ] {source.id}: {result.outcome} ({size_mb:.1f} MB)")
            if source.sha256 is None:
                typer.echo(f"       no checksum in sources file; add: sha256: {result.sha256}")
    if failures:
        raise typer.Exit(code=1)


@app.command("ingest")
def ingest_sources(
    doc: list[str] | None = typer.Option(  # noqa: B008
        None, "--doc", help="Only these document ids (repeatable). Default: all."
    ),
) -> None:
    """Extract text from the downloaded documents and split it into cited chunks."""
    settings = get_settings()
    sources = load_sources(settings.sources_file)
    if doc:
        unknown = set(doc) - {s.id for s in sources}
        if unknown:
            typer.echo(f"unknown document id: {', '.join(sorted(unknown))}", err=True)
            raise typer.Exit(code=2)
        sources = [s for s in sources if s.id in doc]

    tessdata = find_tessdata()
    try:
        reports = ingest(sources, settings.raw_dir, settings.processed_dir, tessdata=tessdata)
    except IngestError as exc:
        typer.echo(f"[FAIL] {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"{'document':<28}{'pages':>6}{'chunks':>8}  notes")
    for r in reports:
        notes = []
        if r.ocr_pages:
            notes.append(f"OCR on pages {_page_list(r.ocr_pages)}")
        if r.excluded_pages:
            notes.append(f"excluded pages {_page_list(r.excluded_pages)}")
        if r.skipped_pages:
            notes.append(
                f"scanned pages skipped (install Tesseract): {_page_list(r.skipped_pages)}"
            )
        typer.echo(f"{r.doc_id:<28}{r.pages:>6}{r.chunks:>8}  {'; '.join(notes)}")
    total = sum(r.chunks for r in reports)
    typer.echo(f"wrote {total} chunks to {settings.processed_dir / CHUNKS_FILE}")


def _page_list(pages: list[int]) -> str:
    return ", ".join(str(p) for p in pages)


def _load_embedder(model: str) -> Embedder:
    try:
        return make_embedder(model)
    except EmbedderUnavailableError as exc:
        typer.echo(f"[FAIL] {exc}", err=True)
        raise typer.Exit(code=1) from exc


@app.command("index")
def index_chunks() -> None:
    """Embed the ingested chunks and build the search index."""
    settings = get_settings()
    try:
        chunks = load_chunks(settings.processed_dir)
    except FileNotFoundError as exc:
        typer.echo("[FAIL] no chunks found; run `sanad ingest` first", err=True)
        raise typer.Exit(code=1) from exc

    embedder = _load_embedder(settings.embedding_model)
    started = time.perf_counter()
    with typer.progressbar(length=len(chunks), label="embedding", file=None) as bar:
        meta = build_index(chunks, embedder, settings.index_dir, progress=bar.update)
    elapsed = time.perf_counter() - started
    typer.echo(
        f"indexed {meta.chunks} chunks with {meta.model} ({meta.dim} dims) "
        f"in {elapsed:.1f} s to {settings.index_dir}"
    )


_METHODS: dict[str, SearchMethod] = {"dense": "dense", "sparse": "sparse", "bm25": "bm25"}


def _parse_methods(names: list[str]) -> list[SearchMethod]:
    unknown = [n for n in names if n not in _METHODS]
    if unknown:
        typer.echo(
            f"unknown search method: {', '.join(unknown)} (use dense, sparse or bm25)", err=True
        )
        raise typer.Exit(code=2)
    return [_METHODS[n] for n in names]


def _snippet(text: str, width: int = 160) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= width else flat[: width - 1] + "…"


@app.command("search")
def search_index(
    query: str = typer.Argument(..., help="Question or keywords, in Arabic or English."),
    limit: int | None = typer.Option(
        None, "--limit", "-k", min=1, max=50, help="Results to show. Default: top_k setting."
    ),
    method: list[str] | None = typer.Option(  # noqa: B008
        None,
        "--method",
        "-m",
        help="dense, sparse or bm25 (repeatable). Default: search_methods setting.",
    ),
) -> None:
    """Search the index and print the best matching passages with their citations."""
    settings = get_settings()
    methods = _parse_methods(method) if method else settings.search_methods
    with _open_retriever(settings, methods) as retriever:
        hits = retriever.search(query, limit or settings.top_k)
    if not hits:
        typer.echo("no matching passages")
        return
    for n, hit in enumerate(hits, start=1):
        found_by = ", ".join(f"{name} #{rank}" for name, rank in hit.ranks.items())
        typer.echo(f"{n}. {hit.chunk.citation}  [rrf {hit.score:.4f}; {found_by}]")
        if hit.chunk.heading:
            typer.echo(f"   {hit.chunk.heading}")
        typer.echo(f"   {_snippet(hit.chunk.text)}")


def _index_warning(settings: Settings) -> str | None:
    """Why the index may not hold the ingested chunks; None if it does, or if either is missing
    (opening a missing index fails with its own message)."""
    try:
        meta = read_meta(settings.index_dir)
        chunks = load_chunks(settings.processed_dir)
    except (IndexStateError, FileNotFoundError):
        return None
    return outdated(meta, chunks)


def _warn_if_outdated(settings: Settings) -> None:
    warning = _index_warning(settings)
    if warning:
        typer.echo(f"[warn] {warning}", err=True)


def _open_retriever(settings: Settings, methods: list[SearchMethod]) -> Retriever:
    _warn_if_outdated(settings)
    embedder = _load_embedder(settings.embedding_model)
    try:
        return Retriever.open(settings.index_dir, embedder, methods=methods)
    except IndexStateError as exc:
        typer.echo(f"[FAIL] {exc}", err=True)
        raise typer.Exit(code=1) from exc


@app.command("ask")
def ask_question(
    question: str = typer.Argument(..., help="Question, in Arabic or English."),
    limit: int | None = typer.Option(
        None, "--limit", "-k", min=1, max=20, help="Passages shown to the model. Default: top_k."
    ),
    model: str | None = typer.Option(
        None, "--model", help="Ollama model tag. Default: llm_model setting."
    ),
    show_thinking: bool = typer.Option(
        False, "--show-thinking", help="Print the model's reasoning as it thinks."
    ),
) -> None:
    """Answer a question from the documents, citing the passages the answer uses."""
    settings = get_settings()
    if model:
        settings = settings.model_copy(update={"llm_model": model})
    # Fail before the embedding model spends half a minute loading.
    status = check_ollama(settings)
    if not status.model_available:
        typer.echo(f"[FAIL] ollama: {status.detail}", err=True)
        raise typer.Exit(code=1)
    retriever = _open_retriever(settings, settings.search_methods)
    llm = make_llm(settings)
    try:
        answerer = Answerer(retriever, llm, top_k=limit or settings.top_k)
        answer = _print_answer(answerer.stream(question), show_thinking)
    except LLMError as exc:
        typer.echo(f"\n[FAIL] {exc}", err=True)
        raise typer.Exit(code=1) from exc
    finally:
        llm.close()
        retriever.close()

    if answer.cited_sources:
        typer.echo("\nSources:")
        for source in answer.cited_sources:
            short = source.chunk.short_heading
            heading = f" · {short}" if short else ""
            typer.echo(f"  [{source.number}] {source.chunk.citation}{heading}")
    if answer.outcome == "uncited":
        typer.echo("\n[warn] the answer cites no source; check it with `sanad search`", err=True)
    generation = answer.stats.generation
    if generation and generation.truncated:
        typer.echo("[warn] the reply hit SANAD_LLM_MAX_TOKENS and may be cut off", err=True)
    typer.echo(f"\n{_answer_stats(answer)}")


def _print_answer(events: Iterator[Event], show_thinking: bool) -> Answer:
    """Print the answer as it streams; show that the model is thinking, or what it thinks."""
    thinking = False
    for event in events:
        if isinstance(event, Thinking):
            if show_thinking:
                typer.secho(event.text, nl=False, dim=True, err=True)
            elif not thinking:
                typer.echo("thinking…", err=True)
            thinking = True
        elif isinstance(event, AnswerText):
            if thinking and show_thinking:
                typer.echo("\n", err=True)
                show_thinking = False
            typer.echo(event.text, nl=False)
        elif isinstance(event, Withdrawn):
            typer.echo()
            typer.echo("[withdrawn: the model ended by saying the sources do not answer]", err=True)
        elif isinstance(event, Done):
            typer.echo()
            return event.answer
    raise AssertionError("answer stream ended without an answer")  # pragma: no cover


def _answer_stats(answer: Answer) -> str:
    stats = answer.stats
    parts = [
        f"{len(answer.sources)} passages",
        f"retrieval {stats.retrieve_seconds:.1f} s",
    ]
    if stats.generation is not None:
        g = stats.generation
        parts.append(
            f"{answer.model} {stats.generate_seconds:.1f} s "
            f"({g.prompt_tokens:,} prompt tokens, {g.output_tokens:,} generated)"
        )
    return " · ".join(parts)


@app.command("serve")
def serve(
    host: str = typer.Option(
        "127.0.0.1", "--host", help="Address to listen on. The API has no login; keep it local."
    ),
    port: int = typer.Option(8000, "--port", min=1, max=65535, help="Port to listen on."),
) -> None:
    """Run the web app and its API, with both models loaded once."""
    # Imported here so the other commands start without loading the web stack.
    import uvicorn

    from sanad.api import create_app, load_services

    settings = get_settings()
    status = check_ollama(settings)
    if not status.model_available:
        typer.echo(f"[warn] ollama: {status.detail}", err=True)
        typer.echo("[warn] the page will say so; questions fail until it is ready", err=True)

    web_dir: Path | None = settings.web_dir
    if not (settings.web_dir / "index.html").is_file():
        typer.echo(
            f"[warn] no web app in {settings.web_dir}; serving the API only. "
            "Build it with: npm run --prefix web build",
            err=True,
        )
        web_dir = None

    _warn_if_outdated(settings)
    typer.echo(f"Loading {settings.embedding_model} and the index…")
    started = time.perf_counter()
    try:
        services = load_services(settings)
    except (IndexStateError, EmbedderUnavailableError) as exc:
        typer.echo(f"[FAIL] {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Loaded in {time.perf_counter() - started:.1f} s.")
    typer.echo(f"Sanad is running at http://{host}:{port} (Ctrl+C to stop)")
    uvicorn.run(create_app(services=services, web_dir=web_dir), host=host, port=port)


@app.command()
def doctor() -> None:
    """Check that local dependencies are ready."""
    settings = get_settings()
    status = check_ollama(settings)
    mark = "ok  " if status.model_available else "FAIL"
    typer.echo(f"[{mark}] ollama: {status.detail}")

    # OCR is optional: without it, scanned pages are skipped and reported.
    tessdata = find_tessdata()
    if tessdata is None:
        typer.echo("[warn] tesseract: not installed; scanned pages will be skipped")
    else:
        missing = {"ara", "eng"} - available_languages(tessdata)
        if missing:
            typer.echo(f"[warn] tesseract: missing language data: {', '.join(sorted(missing))}")
        else:
            typer.echo(f"[ok  ] tesseract: Arabic and English data in {tessdata}")

    _check_index(settings)

    if not status.model_available:
        raise typer.Exit(code=1)


def _check_index(settings: Settings) -> None:
    """Report whether the search index holds the chunks that were last ingested."""
    try:
        meta = read_meta(settings.index_dir)
    except IndexStateError as exc:
        typer.echo(f"[warn] index: {exc}")
        return
    try:
        chunks = load_chunks(settings.processed_dir)
    except FileNotFoundError:
        typer.echo("[warn] index: no ingested chunks to compare it with; run `sanad ingest`")
        return
    problem = outdated(meta, chunks)
    if problem:
        typer.echo(f"[warn] index: {problem}")
    else:
        typer.echo(f"[ok  ] index: the {meta.chunks} ingested chunks, embedded with {meta.model}")


_QUESTIONS_OPTION = typer.Option(
    DEFAULT_QUESTIONS, "--questions", "-q", help="Question set (YAML).", dir_okay=False
)


def _load_question_set(path: Path) -> list[Question]:
    try:
        return load_questions(path)
    except FileNotFoundError as exc:
        typer.echo(f"[FAIL] no question set at {path}", err=True)
        raise typer.Exit(code=1) from exc
    except QuestionSetError as exc:
        typer.echo(f"[FAIL] {path}: {exc}", err=True)
        raise typer.Exit(code=1) from exc


@eval_app.command("questions")
def eval_questions(questions: Path = _QUESTIONS_OPTION) -> None:
    """Count the questions and check their pages and figures against the ingested text."""
    settings = get_settings()
    question_set = _load_question_set(questions)
    answerable = [q for q in question_set if q.answerable]
    by_language = ", ".join(
        f"{sum(q.language == lang for q in answerable)} {lang}" for lang in ("ar", "en")
    )
    typer.echo(
        f"{len(question_set)} questions: {len(answerable)} answerable ({by_language}), "
        f"{len(question_set) - len(answerable)} the documents do not answer; "
        f"{sum(bool(q.figures) for q in question_set)} expect figures"
    )
    try:
        chunks = load_chunks(settings.processed_dir)
    except FileNotFoundError:
        typer.echo("[warn] no ingested chunks to check the pages against; run `sanad ingest`")
        return
    problems = check_against_chunks(question_set, chunks)
    for problem in problems:
        typer.echo(f"[warn] {problem}")
    if not problems:
        typer.echo("[ok  ] every answering page and expected figure is in the ingested text")


DEFAULT_RESULTS = Path("eval/results")


def _document_languages(settings: Settings) -> dict[str, Language]:
    """The language each source document is written in, by document id."""
    return {
        s.id: "ar" if s.language == SourceLanguage.ARABIC else "en"
        for s in load_sources(settings.sources_file)
    }


@eval_app.command("retrieval")
def eval_retrieval(
    questions: Path = _QUESTIONS_OPTION,
    output: Path = typer.Option(  # noqa: B008
        DEFAULT_RESULTS / "retrieval.json",
        "--output",
        "-o",
        help="Where to write the ranks of every question (JSON).",
        dir_okay=False,
    ),
) -> None:
    """Rank every question with each search method and their combinations, and report how
    high the first passage from an answering page comes."""
    settings = get_settings()
    question_set = _load_question_set(questions)
    languages = _document_languages(settings)
    unknown = sorted({d for q in question_set for d in q.pages} - set(languages))
    if unknown:
        typer.echo(f"[FAIL] documents not in the sources file: {', '.join(unknown)}", err=True)
        raise typer.Exit(code=1)

    with _open_retriever(settings, list(ALL_METHODS)) as retriever:
        started = time.perf_counter()
        results = evaluate_retrieval(retriever, question_set, languages)
        elapsed = time.perf_counter() - started
    for line in format_report(results, METHOD_SETS):
        typer.echo(line)

    meta = read_meta(settings.index_dir)
    record = {
        "sanad": __version__,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "questions_file": questions.as_posix(),
        "index": {"model": meta.model, "chunks": meta.chunks, "chunks_digest": meta.chunks_digest},
        "candidates_per_method": CANDIDATES,
        "seconds": round(elapsed, 1),
        **to_json(results, METHOD_SETS),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(record, ensure_ascii=False, indent=1) + "\n"
    output.write_text(text, encoding="utf-8", newline="\n")
    typer.echo(f"\nsearched {len(question_set)} questions in {elapsed:.1f} s; wrote {output}")


@eval_app.command("answers")
def eval_answers(
    questions: Path = _QUESTIONS_OPTION,
    output: Path | None = typer.Option(  # noqa: B008
        None,
        "--output",
        "-o",
        help="Results file (JSON lines). Default: named after the model, -k and methods.",
        dir_okay=False,
    ),
    limit: int | None = typer.Option(
        None, "--limit", "-k", min=1, max=20, help="Passages shown to the model. Default: top_k."
    ),
    method: list[str] | None = typer.Option(  # noqa: B008
        None, "--method", "-m", help="dense, sparse or bm25 (repeatable). Default: setting."
    ),
    model: str | None = typer.Option(
        None, "--model", help="Ollama model tag. Default: llm_model setting."
    ),
    only: list[str] | None = typer.Option(  # noqa: B008
        None, "--only", help="Only these question ids (repeatable)."
    ),
    resume: bool = typer.Option(
        False, "--resume", help="Continue a results file, skipping the questions it holds."
    ),
) -> None:
    """Ask every question through the model, check each answer, and summarize the run.

    Each answer is written to the results file as soon as it is checked, so a run that is
    stopped can be continued with --resume.
    """
    settings = get_settings()
    if model:
        settings = settings.model_copy(update={"llm_model": model})
    question_set = _load_question_set(questions)
    if only:
        unknown = set(only) - {q.id for q in question_set}
        if unknown:
            typer.echo(f"[FAIL] unknown question id: {', '.join(sorted(unknown))}", err=True)
            raise typer.Exit(code=2)
        question_set = [q for q in question_set if q.id in only]
    methods = _parse_methods(method) if method else settings.search_methods
    run = Run(settings.llm_model, limit or settings.top_k, tuple(methods))
    output = output or DEFAULT_RESULTS / f"answers-{run.slug()}.jsonl"

    done = read_results(output) if output.exists() else []
    if done and not resume:
        typer.echo(
            f"[FAIL] {output} already holds {len(done)} answers; "
            "continue it with --resume, or choose another --output",
            err=True,
        )
        raise typer.Exit(code=1)
    other = next((r.run for r in done if r.run != run), None)
    if other is not None:
        typer.echo(f"[FAIL] {output} holds answers from another run: {other}", err=True)
        raise typer.Exit(code=1)
    done_ids = {r.id for r in done}
    todo = [q for q in question_set if q.id not in done_ids]

    if todo:
        status = check_ollama(settings)
        if not status.model_available:
            typer.echo(f"[FAIL] ollama: {status.detail}", err=True)
            raise typer.Exit(code=1)
        typer.echo(f"Answering {len(todo)} questions; writing to {output}")
        with _open_retriever(settings, methods) as retriever:
            llm = make_llm(settings)
            try:
                answerer = Answerer(retriever, llm, top_k=run.top_k)
                for n, question in enumerate(todo, start=1):
                    started = time.perf_counter()
                    try:
                        answer = answerer.answer(question.text)
                    except LLMError as exc:
                        elapsed = time.perf_counter() - started
                        result = failed(question, run, str(exc), seconds=elapsed)
                    else:
                        elapsed = time.perf_counter() - started
                        result = judge(question, answer, run, seconds=elapsed)
                    append_result(output, result)
                    typer.echo(f"[{n:>2}/{len(todo)}] {progress_line(result)}")
            finally:
                llm.close()

    wanted = {q.id for q in question_set}
    results = [r for r in read_results(output) if r.id in wanted]
    if results:
        typer.echo("")
        for line in format_summary(summarize(results)):
            typer.echo(line)
