import { useState } from "react";

import { citedNumbers } from "../citations";
import { isActive, type Turn } from "../conversation";
import { direction } from "../language";
import type { DocumentInfo } from "../types";
import { seconds, useNow } from "../useNow";
import { AnswerText } from "./AnswerText";
import { SourceList, sourceElementId } from "./SourceList";

function statusText(turn: Turn, elapsed: number): string {
  switch (turn.status) {
    case "searching":
      return "Searching the documents…";
    case "reading":
      return `Reading ${turn.sources.length} passages… ${elapsed} s`;
    case "thinking":
      return `Thinking… ${elapsed} s`;
    case "stopped":
      return "Stopped.";
    case "error":
      return turn.error?.message ?? "Something went wrong.";
    default:
      return "";
  }
}

interface Props {
  turn: Turn;
  documents: ReadonlyMap<string, DocumentInfo>;
  /** Ask the same question again; offered after an error or a stop. */
  onRetry?: () => void;
}

export function TurnView({ turn, documents, onRetry }: Props) {
  const [open, setOpen] = useState<number | null>(null);
  const active = isActive(turn);
  const now = useNow(active);
  const elapsed = seconds(turn.startedAt, turn.finishedAt ?? now);
  const answer = turn.answer;

  const sourceNumbers = new Set(turn.sources.map((source) => source.number));
  const cited = answer
    ? answer.cited
    : citedNumbers(turn.text).filter((number) => sourceNumbers.has(number));
  const showSources =
    turn.sources.length > 0 && !["searching", "reading", "thinking"].includes(turn.status);
  const status = statusText(turn, elapsed);
  const notFound = answer?.outcome === "not_found";

  function cite(number: number) {
    setOpen(number);
    document
      .getElementById(sourceElementId(turn.id, number))
      ?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }

  return (
    <article id={`turn-${turn.id}`} className="turn" aria-busy={active}>
      <p className="question" dir="auto">
        {turn.question}
      </p>
      {turn.text ? (
        <div
          className={notFound ? "answer not-found" : "answer"}
          dir={direction(turn.language)}
          lang={turn.language}
        >
          <AnswerText text={turn.text} sourceNumbers={sourceNumbers} onCite={cite} />
        </div>
      ) : null}
      {status ? (
        <p className={`turn-status turn-status-${turn.status}`} role="status">
          {status}
        </p>
      ) : null}
      {turn.status === "reading" ? (
        <p className="hint">
          The model reads every passage before it writes. On a CPU this takes a minute or two.
        </p>
      ) : null}
      {answer?.outcome === "uncited" ? (
        <p className="warning">
          This answer cites no source, so it may not come from the documents. Check it against the
          passages below.
        </p>
      ) : null}
      {answer?.stats.truncated ? (
        <p className="warning">The answer reached the length limit and may be cut off.</p>
      ) : null}
      {onRetry && (turn.status === "error" || turn.status === "stopped") ? (
        <button type="button" className="retry" onClick={onRetry}>
          Ask again
        </button>
      ) : null}
      {showSources ? (
        <SourceList
          turnId={turn.id}
          sources={turn.sources}
          cited={cited}
          documents={documents}
          open={open}
          onToggle={(number) => setOpen(open === number ? null : number)}
        />
      ) : null}
      {answer ? (
        <p className="meta">
          {elapsed} s · {answer.model} · {turn.sources.length} passages searched
        </p>
      ) : null}
    </article>
  );
}
