import { describe, expect, it } from "vitest";

import { applyEvent, isActive, newTurn, stopTurn } from "./conversation";
import type { AnswerResult, AskEvent, Source } from "./types";

const SOURCE: Source = {
  number: 1,
  chunk_id: "vision-2040-en:s037",
  doc_id: "vision-2040-en",
  citation: "vision-2040-en, p. 22",
  heading: "Health",
  page_start: 22,
  page_end: 22,
  text: "An inclusive and equitable healthcare system…",
};

const ANSWER: AnswerResult = {
  question: "Health goals?",
  language: "en",
  text: "An inclusive healthcare system [1].",
  outcome: "answered",
  model: "qwen3:4b-instruct",
  cited: [1],
  stats: {
    retrieve_seconds: 0.3,
    generate_seconds: 80,
    prompt_tokens: 1853,
    output_tokens: 185,
    truncated: false,
  },
};

function play(events: AskEvent[]) {
  return events.reduce(
    (turn, event) => applyEvent(turn, event, 99),
    newTurn(1, "Health goals?", 0),
  );
}

describe("applyEvent", () => {
  it("moves through the stages of an answer", () => {
    let turn = newTurn(1, "ما أهداف قطاع الصحة؟", 0);
    expect(turn.status).toBe("searching");
    expect(turn.language).toBe("ar");

    turn = applyEvent(turn, { type: "sources", sources: [SOURCE] }, 1);
    expect(turn.status).toBe("reading");
    expect(turn.sources).toEqual([SOURCE]);

    turn = applyEvent(turn, { type: "thinking", text: "Source 1" }, 2);
    expect(turn.status).toBe("thinking");

    turn = applyEvent(turn, { type: "text", text: "An inclusive" }, 3);
    turn = applyEvent(turn, { type: "text", text: " healthcare system [1]." }, 4);
    expect(turn.status).toBe("writing");
    expect(turn.text).toBe("An inclusive healthcare system [1].");
    expect(isActive(turn)).toBe(true);

    turn = applyEvent(turn, { type: "done", answer: ANSWER }, 5);
    expect(turn.status).toBe("done");
    expect(turn.answer).toBe(ANSWER);
    expect(turn.finishedAt).toBe(5);
    expect(isActive(turn)).toBe(false);
  });

  it("keeps writing when thinking arrives after the text has started", () => {
    const turn = play([
      { type: "text", text: "A" },
      { type: "thinking", text: "late" },
    ]);
    expect(turn.status).toBe("writing");
  });

  it("clears withdrawn text before the not-found message", () => {
    const turn = play([
      { type: "text", text: "The sources do not name them." },
      { type: "withdrawn" },
      { type: "text", text: "The documents do not answer this question." },
    ]);
    expect(turn.text).toBe("The documents do not answer this question.");
    expect(turn.status).toBe("writing");
  });

  it("records an error", () => {
    const turn = play([{ type: "error", code: "busy", message: "Already answering." }]);
    expect(turn.status).toBe("error");
    expect(turn.error).toEqual({ code: "busy", message: "Already answering." });
  });
});

describe("stopTurn", () => {
  it("stops an active turn and leaves a finished one alone", () => {
    expect(stopTurn(newTurn(1, "q", 0), 3)).toMatchObject({ status: "stopped", finishedAt: 3 });
    const done = play([{ type: "done", answer: ANSWER }]);
    expect(stopTurn(done, 3)).toBe(done);
  });
});
