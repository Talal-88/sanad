import { describe, expect, it, vi } from "vitest";

import { ask, documentUrl, getHealth } from "./api";
import type { AskEvent } from "./types";

function streamOf(...pieces: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const piece of pieces) controller.enqueue(encoder.encode(piece));
      controller.close();
    },
  });
}

function sseResponse(...pieces: string[]): Response {
  return new Response(streamOf(...pieces), {
    headers: { "Content-Type": "text/event-stream" },
  });
}

async function collect(fetchImpl: typeof fetch, limit?: number): Promise<AskEvent[]> {
  const events: AskEvent[] = [];
  await ask("How are fees refunded?", (e) => events.push(e), { fetchImpl, limit });
  return events;
}

describe("ask", () => {
  it("posts the question and turns the stream into events", async () => {
    const fetchImpl = vi.fn<typeof fetch>(async () =>
      sseResponse(
        'event: sources\ndata: {"sources": [{"number": 1, "doc_id": "d"}]}\n\nevent: thi',
        'nking\ndata: {"text": "hmm"}\n\nevent: text\ndata: {"text": "Refunded [1]."}\n\n',
        "event: withdrawn\ndata: {}\n\n",
        'event: done\ndata: {"outcome": "answered", "cited": [1]}\n\nevent: future\ndata: {}\n\n',
      ),
    );

    const events = await collect(fetchImpl, 4);

    expect(fetchImpl).toHaveBeenCalledOnce();
    const [url, init] = fetchImpl.mock.calls[0] ?? [];
    expect(url).toBe("/api/ask");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({
      question: "How are fees refunded?",
      limit: 4,
    });
    expect(events.map((e) => e.type)).toEqual(["sources", "thinking", "text", "withdrawn", "done"]);
    expect(events[2]).toEqual({ type: "text", text: "Refunded [1]." });
    expect(events[3]).toEqual({ type: "withdrawn" });
    expect(events[4]).toMatchObject({ type: "done", answer: { outcome: "answered", cited: [1] } });
  });

  it("passes on errors the server reports in the stream", async () => {
    const events = await collect(async () =>
      sseResponse('event: error\ndata: {"code": "busy", "message": "Already answering."}\n\n'),
    );
    expect(events).toEqual([{ type: "error", code: "busy", message: "Already answering." }]);
  });

  it("reports an HTTP error as an error event", async () => {
    const events = await collect(async () => new Response("{}", { status: 422 }));
    expect(events).toEqual([
      {
        type: "error",
        code: "http_422",
        message: "The question must be between 1 and 1,000 characters.",
      },
    ]);
  });

  it("reports an unreachable server as an error event", async () => {
    const events = await collect(async () => {
      throw new TypeError("fetch failed");
    });
    expect(events).toEqual([
      { type: "error", code: "network", message: "Cannot reach the Sanad server." },
    ]);
  });

  it("lets an abort through to the caller", async () => {
    const controller = new AbortController();
    controller.abort();
    const fetchImpl = async () => {
      throw new DOMException("aborted", "AbortError");
    };
    await expect(
      ask("q", () => undefined, { fetchImpl, signal: controller.signal }),
    ).rejects.toThrow("aborted");
  });
});

describe("getHealth", () => {
  it("returns the health report", async () => {
    const health = await getHealth(async () => Response.json({ status: "ok" }));
    expect(health.status).toBe("ok");
  });

  it("throws on a server error", async () => {
    await expect(getHealth(async () => new Response("", { status: 500 }))).rejects.toThrow(
      "HTTP 500",
    );
  });
});

describe("documentUrl", () => {
  it("opens the PDF at a page", () => {
    expect(documentUrl("vision-2040-ar", 22)).toBe("/api/documents/vision-2040-ar#page=22");
  });
});
