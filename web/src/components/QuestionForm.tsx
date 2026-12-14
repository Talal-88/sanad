import { useState } from "react";

interface Props {
  busy: boolean;
  onAsk: (question: string) => void;
  onStop: () => void;
}

export function QuestionForm({ busy, onAsk, onStop }: Props) {
  const [question, setQuestion] = useState("");
  const trimmed = question.trim();

  function submit() {
    if (!trimmed || busy) return;
    onAsk(trimmed);
    setQuestion("");
  }

  return (
    <form
      className="ask"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <label htmlFor="question" className="visually-hidden">
        Question
      </label>
      <textarea
        id="question"
        dir="auto"
        rows={2}
        maxLength={1000}
        value={question}
        placeholder="Ask in Arabic or English · اسأل بالعربية أو بالإنجليزية"
        onChange={(event) => setQuestion(event.target.value)}
        onKeyDown={(event) => {
          // Enter asks; Shift+Enter adds a line. Composition keeps IME input working.
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            submit();
          }
        }}
      />
      {busy ? (
        <button type="button" className="stop" onClick={onStop}>
          Stop
        </button>
      ) : (
        <button type="submit" disabled={!trimmed}>
          Ask
        </button>
      )}
    </form>
  );
}
