import { useEffect, useMemo, useRef, useState } from "react";

import { ask, getHealth, isAbort } from "./api";
import { QuestionForm } from "./components/QuestionForm";
import { TurnView } from "./components/TurnView";
import { applyEvent, isActive, newTurn, stopTurn, type Turn } from "./conversation";
import type { AskEvent, Health } from "./types";

const EXAMPLES = [
  "What are the goals for the health sector?",
  "How will Oman protect the environment and natural resources?",
  "ما هي أولويات التعليم والبحث العلمي؟",
  "ما أهداف رؤية عمان 2040 في سوق العمل والتشغيل؟",
];

export function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [unreachable, setUnreachable] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const controller = useRef<AbortController | null>(null);
  const nextId = useRef(1);
  const busy = turns.some(isActive);
  const documents = useMemo(
    () => new Map((health?.documents ?? []).map((doc) => [doc.id, doc])),
    [health],
  );

  useEffect(() => {
    getHealth().then(setHealth, () => setUnreachable(true));
  }, []);

  function update(id: number, change: (turn: Turn) => Turn) {
    setTurns((all) => all.map((turn) => (turn.id === id ? change(turn) : turn)));
  }

  async function handleAsk(question: string) {
    const id = nextId.current++;
    setTurns((all) => [...all, newTurn(id, question, Date.now())]);
    const abort = new AbortController();
    controller.current = abort;
    const onEvent = (event: AskEvent) => update(id, (turn) => applyEvent(turn, event, Date.now()));
    try {
      await ask(question, onEvent, { signal: abort.signal });
    } catch (error) {
      if (isAbort(error)) update(id, (turn) => stopTurn(turn, Date.now()));
      else onEvent({ type: "error", code: "client", message: String(error) });
    } finally {
      controller.current = null;
      // A stream that closes without a final event is an error, not a hang.
      update(id, (turn) =>
        isActive(turn)
          ? applyEvent(
              turn,
              { type: "error", code: "incomplete", message: "The answer ended early." },
              Date.now(),
            )
          : turn,
      );
    }
  }

  return (
    <main className="app">
      <header className="masthead">
        <h1>
          Sanad <span lang="ar">سند</span>
        </h1>
        <p>Ask about Oman Vision 2040 in Arabic or English. Every answer cites its sources.</p>
        <p className="status" role="status">
          {unreachable
            ? "Cannot reach the Sanad server."
            : health
              ? `${health.indexed_chunks} passages indexed · ${health.llm.model}`
              : "Connecting…"}
        </p>
      </header>

      <section className="conversation" aria-label="Questions and answers">
        {turns.length === 0 ? (
          <div className="examples">
            <p>Try one of these:</p>
            <ul>
              {EXAMPLES.map((example) => (
                <li key={example}>
                  <button type="button" dir="auto" onClick={() => void handleAsk(example)}>
                    {example}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          turns.map((turn) => <TurnView key={turn.id} turn={turn} documents={documents} />)
        )}
      </section>

      <QuestionForm
        busy={busy}
        onAsk={(question) => void handleAsk(question)}
        onStop={() => controller.current?.abort()}
      />
    </main>
  );
}
