import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { applyEvent, newTurn, type Turn } from "../conversation";
import type { AnswerResult, Health, Outcome, Source } from "../types";
import { HealthBanner } from "./HealthBanner";
import { TurnView } from "./TurnView";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const NO_DOCUMENTS = new Map();
const SOURCES: Source[] = [1, 2, 3].map((number) => ({
  number,
  chunk_id: `d:s${number}`,
  doc_id: "d",
  citation: `d, p. ${number}`,
  heading: null,
  page_start: number,
  page_end: number,
  text: `Passage ${number}.`,
}));

function finished(text: string, outcome: Outcome, truncated = false): Turn {
  const answer: AnswerResult = {
    question: "q",
    language: "en",
    text,
    outcome,
    model: "qwen3:4b-instruct",
    cited: outcome === "answered" ? [1] : [],
    stats: {
      retrieve_seconds: 0.3,
      generate_seconds: 84,
      prompt_tokens: 2558,
      output_tokens: 139,
      truncated,
    },
  };
  let turn = newTurn(1, "q", 0);
  turn = applyEvent(turn, { type: "sources", sources: SOURCES }, 300);
  turn = applyEvent(turn, { type: "text", text }, 60_000);
  return applyEvent(turn, { type: "done", answer }, 85_000);
}

describe("TurnView states", () => {
  it("counts the seconds while the model reads the passages", () => {
    vi.useFakeTimers();
    vi.setSystemTime(0);
    const turn = applyEvent(newTurn(1, "Health?", 0), { type: "sources", sources: SOURCES }, 0);
    render(<TurnView turn={turn} documents={NO_DOCUMENTS} />);

    expect(screen.getByText("Reading 3 passages… 0 s")).toBeTruthy();
    expect(screen.getByText(/On a CPU this takes a minute or two/)).toBeTruthy();
    act(() => vi.advanceTimersByTime(42_000));
    expect(screen.getByText("Reading 3 passages… 42 s")).toBeTruthy();
  });

  it("shows the time, model and passages under a finished answer", () => {
    render(<TurnView turn={finished("Cited [1].", "answered")} documents={NO_DOCUMENTS} />);
    expect(screen.getByText("85 s · qwen3:4b-instruct · 3 passages searched")).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("warns about an answer without citations", () => {
    render(<TurnView turn={finished("Fees are refunded.", "uncited")} documents={NO_DOCUMENTS} />);
    expect(screen.getByText(/This answer cites no source/)).toBeTruthy();
    expect(screen.getByText("3 passages were searched")).toBeTruthy();
  });

  it("warns about an answer cut off at the length limit", () => {
    render(<TurnView turn={finished("Partial [1]", "answered", true)} documents={NO_DOCUMENTS} />);
    expect(screen.getByText(/may be cut off/)).toBeTruthy();
  });

  it("marks a not-found answer", () => {
    const turn = finished("The documents do not answer this question.", "not_found");
    const { container } = render(<TurnView turn={turn} documents={NO_DOCUMENTS} />);
    expect(container.querySelector(".answer.not-found")?.textContent).toBe(
      "The documents do not answer this question.",
    );
    expect(screen.queryByText(/cites no source/)).toBeNull();
  });

  it("offers to ask again after an error", async () => {
    const onRetry = vi.fn();
    const turn = applyEvent(
      newTurn(1, "Health?", 0),
      { type: "error", code: "llm", message: "cannot reach Ollama" },
      1,
    );
    render(<TurnView turn={turn} documents={NO_DOCUMENTS} onRetry={onRetry} />);
    expect(screen.getByText("cannot reach Ollama")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Ask again" }));
    expect(onRetry).toHaveBeenCalledOnce();
  });

  it("does not offer to ask again while answering", () => {
    render(<TurnView turn={newTurn(1, "Health?", 0)} documents={NO_DOCUMENTS} onRetry={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Ask again" })).toBeNull();
  });
});

const HEALTH: Health = {
  status: "ok",
  version: "0.4.0",
  embedding_model: "BAAI/bge-m3",
  indexed_chunks: 138,
  documents: [],
  llm: { model: "qwen3:4b-instruct", available: true, detail: "model is available" },
};

describe("HealthBanner", () => {
  it("is hidden when everything is ready", () => {
    const { container } = render(
      <HealthBanner health={HEALTH} unreachable={false} onRecheck={vi.fn()} />,
    );
    expect(container.textContent).toBe("");
  });

  it("says why the model is not ready and checks again", async () => {
    const onRecheck = vi.fn();
    const down = {
      ...HEALTH,
      llm: { ...HEALTH.llm, available: false, detail: "run: ollama pull qwen3:4b-instruct" },
    };
    render(<HealthBanner health={down} unreachable={false} onRecheck={onRecheck} />);
    expect(screen.getByRole("alert").textContent).toContain("ollama pull qwen3:4b-instruct");
    await userEvent.click(screen.getByRole("button", { name: "Check again" }));
    expect(onRecheck).toHaveBeenCalledOnce();
  });

  it("says when the server cannot be reached", () => {
    render(<HealthBanner health={null} unreachable onRecheck={vi.fn()} />);
    expect(screen.getByRole("alert").textContent).toContain("sanad serve");
  });
});
