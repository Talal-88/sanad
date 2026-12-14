import { isActive, type Turn } from "../conversation";
import { direction } from "../language";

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

export function TurnView({ turn }: { turn: Turn }) {
  const status = statusText(turn);
  return (
    <article className="turn" aria-busy={isActive(turn)}>
      <p className="question" dir="auto">
        {turn.question}
      </p>
      {turn.text ? (
        <div className="answer" dir={direction(turn.language)} lang={turn.language}>
          <p className="answer-text">{turn.text}</p>
        </div>
      ) : null}
      {status ? (
        <p className={`turn-status turn-status-${turn.status}`} role="status">
          {status}
        </p>
      ) : null}
    </article>
  );
}
