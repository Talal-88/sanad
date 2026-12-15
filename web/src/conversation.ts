import { detectLanguage } from "./language";
import type { AnswerResult, AskEvent, Language, Source } from "./types";

/**
 * Where an answer is: retrieving passages, the model reading them (the slow part on a
 * CPU), the model thinking, the answer being written, or finished.
 */
export type TurnStatus =
  "searching" | "reading" | "thinking" | "writing" | "done" | "error" | "stopped";

export interface Turn {
  id: number;
  question: string;
  language: Language;
  status: TurnStatus;
  sources: Source[];
  text: string;
  thinking: string;
  answer: AnswerResult | null;
  error: { code: string; message: string } | null;
  startedAt: number;
  finishedAt: number | null;
}

export function newTurn(id: number, question: string, now: number): Turn {
  return {
    id,
    question,
    language: detectLanguage(question),
    status: "searching",
    sources: [],
    text: "",
    thinking: "",
    answer: null,
    error: null,
    startedAt: now,
    finishedAt: null,
  };
}

export function isActive(turn: Turn): boolean {
  return ["searching", "reading", "thinking", "writing"].includes(turn.status);
}

/** The turn after one streamed event. */
export function applyEvent(turn: Turn, event: AskEvent, now: number): Turn {
  switch (event.type) {
    case "sources":
      return { ...turn, sources: event.sources, status: "reading" };
    case "thinking":
      return {
        ...turn,
        thinking: turn.thinking + event.text,
        status: turn.text ? turn.status : "thinking",
      };
    case "text":
      return { ...turn, text: turn.text + event.text, status: "writing" };
    case "withdrawn":
      return { ...turn, text: "" };
    case "done":
      return {
        ...turn,
        answer: event.answer,
        text: event.answer.text,
        status: "done",
        finishedAt: now,
      };
    case "error":
      return {
        ...turn,
        error: { code: event.code, message: event.message },
        status: "error",
        finishedAt: now,
      };
  }
}

export function stopTurn(turn: Turn, now: number): Turn {
  return isActive(turn) ? { ...turn, status: "stopped", finishedAt: now } : turn;
}
