import { SseParser, type SseMessage } from "./sse";
import type { AnswerResult, AskEvent, Health, Source } from "./types";

type Fetch = typeof fetch;

export async function getHealth(fetchImpl: Fetch = fetch): Promise<Health> {
  const response = await fetchImpl("/api/health");
  if (!response.ok) throw new Error(`health check failed: HTTP ${response.status}`);
  return (await response.json()) as Health;
}

/** Link to a source PDF, opened at a page by the browser's PDF viewer. */
export function documentUrl(docId: string, page: number): string {
  return `/api/documents/${encodeURIComponent(docId)}#page=${page}`;
}

export interface AskOptions {
  limit?: number;
  signal?: AbortSignal;
  fetchImpl?: Fetch;
}

/**
 * Ask a question and call `onEvent` for each event as it streams in. Failures the server
 * reports, and HTTP or network errors, arrive as an `error` event. Aborting through
 * `signal` rejects with an AbortError, which the caller handles.
 */
export async function ask(
  question: string,
  onEvent: (event: AskEvent) => void,
  { limit, signal, fetchImpl = fetch }: AskOptions = {},
): Promise<void> {
  let response: Response;
  try {
    response = await fetchImpl("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify(limit === undefined ? { question } : { question, limit }),
      signal,
    });
  } catch (error) {
    if (isAbort(error)) throw error;
    onEvent({ type: "error", code: "network", message: "Cannot reach the Sanad server." });
    return;
  }
  if (!response.ok || !response.body) {
    onEvent({ type: "error", code: `http_${response.status}`, message: await failure(response) });
    return;
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SseParser();
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      for (const message of parser.feed(value)) {
        const event = toEvent(message);
        if (event) onEvent(event);
      }
    }
  } catch (error) {
    if (isAbort(error)) throw error;
    onEvent({ type: "error", code: "network", message: "The connection to the server was lost." });
  }
}

function toEvent({ event, data }: SseMessage): AskEvent | null {
  const payload = JSON.parse(data) as Record<string, unknown>;
  switch (event) {
    case "sources":
      return { type: "sources", sources: payload.sources as Source[] };
    case "thinking":
    case "text":
      return { type: event, text: String(payload.text) };
    case "withdrawn":
      return { type: "withdrawn" };
    case "done":
      return { type: "done", answer: payload as unknown as AnswerResult };
    case "error":
      return { type: "error", code: String(payload.code), message: String(payload.message) };
    default:
      return null; // an event this version does not know
  }
}

async function failure(response: Response): Promise<string> {
  if (response.status === 422) return "The question must be between 1 and 1,000 characters.";
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    // not JSON
  }
  return `The server answered with HTTP ${response.status}.`;
}

export function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}
