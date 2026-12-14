import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";
import * as api from "./api";
import type { AnswerResult, AskEvent, Health } from "./types";

vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  getHealth: vi.fn(),
  ask: vi.fn(),
}));

const HEALTH: Health = {
  status: "ok",
  version: "0.4.0",
  embedding_model: "BAAI/bge-m3",
  indexed_chunks: 138,
  documents: [],
  llm: { model: "qwen3:4b-instruct", available: true, detail: "model is available" },
};

function answer(text: string, language: "ar" | "en"): AnswerResult {
  return {
    question: "q",
    language,
    text,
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
}

/** The answer paragraph whose whole text is `text`; citations split it into elements. */
function findAnswer(text: string) {
  return screen.findByText(
    (_content, element) =>
      element?.classList.contains("answer-text") === true && element.textContent === text,
  );
}

/** Make `ask` replay these events, then resolve. */
function replay(events: AskEvent[]) {
  vi.mocked(api.ask).mockImplementation(async (_question, onEvent) => {
    for (const event of events) onEvent(event);
  });
}

beforeEach(() => {
  vi.mocked(api.getHealth).mockResolvedValue(HEALTH);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("App", () => {
  it("shows what the server has loaded", async () => {
    render(<App />);
    expect(await screen.findByText("138 passages indexed · qwen3:4b-instruct")).toBeTruthy();
  });

  it("asks the typed question and shows the streamed answer", async () => {
    replay([
      { type: "sources", sources: [] },
      { type: "text", text: "An inclusive healthcare " },
      { type: "text", text: "system [1]." },
      { type: "done", answer: answer("An inclusive healthcare system [1].", "en") },
    ]);
    render(<App />);

    await userEvent.type(screen.getByLabelText("Question"), "Health goals?{Enter}");

    expect(api.ask).toHaveBeenCalledWith("Health goals?", expect.any(Function), {
      signal: expect.any(AbortSignal),
    });
    expect(screen.getByText("Health goals?")).toBeTruthy();
    expect(await findAnswer("An inclusive healthcare system [1].")).toBeTruthy();
    expect((screen.getByLabelText("Question") as HTMLTextAreaElement).value).toBe("");
  });

  it("writes an Arabic answer right to left", async () => {
    replay([
      { type: "text", text: "نظام صحي شامل [1]." },
      { type: "done", answer: answer("نظام صحي شامل [1].", "ar") },
    ]);
    render(<App />);

    await userEvent.click(screen.getByText("ما هي أولويات التعليم والبحث العلمي؟"));

    const text = await findAnswer("نظام صحي شامل [1].");
    expect(text.closest(".answer")?.getAttribute("dir")).toBe("rtl");
  });

  it("shows the server's error", async () => {
    replay([{ type: "error", code: "busy", message: "Sanad is already answering a question." }]);
    render(<App />);
    await userEvent.type(screen.getByLabelText("Question"), "Health?{Enter}");
    expect(await screen.findByText("Sanad is already answering a question.")).toBeTruthy();
  });

  it("stops an answer", async () => {
    vi.mocked(api.ask).mockImplementation(
      (_question, onEvent, options) =>
        new Promise((_resolve, reject) => {
          onEvent({ type: "sources", sources: [] });
          options?.signal?.addEventListener("abort", () =>
            reject(new DOMException("aborted", "AbortError")),
          );
        }),
    );
    render(<App />);
    await userEvent.type(screen.getByLabelText("Question"), "Health?{Enter}");
    expect(await screen.findByText(/^Reading 0 passages… \d+ s$/)).toBeTruthy();

    await userEvent.click(screen.getByRole("button", { name: "Stop" }));

    expect(await screen.findByText("Stopped.")).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("button", { name: "Ask" })).toBeTruthy());
  });

  it("shows a banner when the model is not ready, and checks again", async () => {
    vi.mocked(api.getHealth)
      .mockResolvedValueOnce({
        ...HEALTH,
        llm: { ...HEALTH.llm, available: false, detail: "cannot reach Ollama" },
      })
      .mockResolvedValueOnce(HEALTH);
    render(<App />);
    expect((await screen.findByRole("alert")).textContent).toContain("cannot reach Ollama");

    await userEvent.click(screen.getByRole("button", { name: "Check again" }));

    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(api.getHealth).toHaveBeenCalledTimes(2);
  });

  it("asks the same question again after an error", async () => {
    replay([{ type: "error", code: "llm", message: "cannot reach Ollama" }]);
    render(<App />);
    await userEvent.type(screen.getByLabelText("Question"), "Health?{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: "Ask again" }));

    expect(api.ask).toHaveBeenCalledTimes(2);
    expect(vi.mocked(api.ask).mock.calls[1]?.[0]).toBe("Health?");
    // A model failure also refreshes the health banner.
    expect(vi.mocked(api.getHealth).mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("treats a stream that ends without a result as an error", async () => {
    replay([{ type: "sources", sources: [] }]);
    render(<App />);
    await userEvent.type(screen.getByLabelText("Question"), "Health?{Enter}");
    expect(await screen.findByText("The answer ended early.")).toBeTruthy();
  });
});
