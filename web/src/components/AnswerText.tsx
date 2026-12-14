import { splitCitations } from "../citations";

interface Props {
  text: string;
  sourceNumbers: ReadonlySet<number>;
  onCite: (number: number) => void;
}

/** The answer with each [n] as a button that opens source n. */
export function AnswerText({ text, sourceNumbers, onCite }: Props) {
  return (
    <p className="answer-text">
      {splitCitations(text).map((part, index) =>
        typeof part === "number" && sourceNumbers.has(part) ? (
          <button
            key={index}
            type="button"
            className="cite"
            aria-label={`Source ${part}`}
            onClick={() => onCite(part)}
          >
            {part}
          </button>
        ) : (
          <span key={index}>{typeof part === "number" ? `[${part}]` : part}</span>
        ),
      )}
    </p>
  );
}
