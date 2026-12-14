import { useState } from "react";

import { citedNumbers } from "../citations";
import { isActive, type Turn } from "../conversation";
import { direction } from "../language";
import type { DocumentInfo } from "../types";
import { AnswerText } from "./AnswerText";
import { SourceList, sourceElementId } from "./SourceList";

function statusText(turn: Turn): string {
  switch (turn.status) {
    case "searching":
      return "Searching the documents…";
    case "reading":
      return `Reading ${turn.sources.length} passages…`;
    case "thinking":
      return "Thinking…";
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
}

export function TurnView({ turn, documents }: Props) {
  const [open, setOpen] = useState<number | null>(null);
  const sourceNumbers = new Set(turn.sources.map((source) => source.number));
  const cited = turn.answer
    ? turn.answer.cited
    : citedNumbers(turn.text).filter((number) => sourceNumbers.has(number));
  const showSources =
    turn.sources.length > 0 && !["searching", "reading", "thinking"].includes(turn.status);
  const status = statusText(turn);

  function cite(number: number) {
    setOpen(number);
    document
      .getElementById(sourceElementId(turn.id, number))
      ?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }

  return (
    <article className="turn" aria-busy={isActive(turn)}>
      <p className="question" dir="auto">
        {turn.question}
      </p>
      {turn.text ? (
        <div className="answer" dir={direction(turn.language)} lang={turn.language}>
          <AnswerText text={turn.text} sourceNumbers={sourceNumbers} onCite={cite} />
        </div>
      ) : null}
      {status ? (
        <p className={`turn-status turn-status-${turn.status}`} role="status">
          {status}
        </p>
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
    </article>
  );
}
