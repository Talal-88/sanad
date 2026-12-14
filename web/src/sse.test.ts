import { describe, expect, it } from "vitest";

import { SseParser } from "./sse";

const STREAM =
  'event: sources\ndata: {"sources": []}\n\n' +
  ": keep-alive comment\n\n" +
  'event: text\ndata: {"text": "تسترد الرسوم [1]"}\n\n' +
  "data: first line\ndata: second line\n\n" +
  'event: done\ndata: {"outcome": "answered"}\n\n';

const EXPECTED = [
  { event: "sources", data: '{"sources": []}' },
  { event: "text", data: '{"text": "تسترد الرسوم [1]"}' },
  { event: "message", data: "first line\nsecond line" },
  { event: "done", data: '{"outcome": "answered"}' },
];

describe("SseParser", () => {
  it("parses a whole stream", () => {
    expect(new SseParser().feed(STREAM)).toEqual(EXPECTED);
  });

  it.each([1, 2, 3, 7, 50])("gives the same events when fed %i characters at a time", (size) => {
    const parser = new SseParser();
    const messages = [];
    for (let i = 0; i < STREAM.length; i += size) {
      messages.push(...parser.feed(STREAM.slice(i, i + size)));
    }
    expect(messages).toEqual(EXPECTED);
  });

  it("accepts CRLF line endings split across chunks", () => {
    const parser = new SseParser();
    expect(parser.feed("event: text\r\ndata: a\r")).toEqual([]);
    expect(parser.feed("\n\r\n")).toEqual([{ event: "text", data: "a" }]);
  });

  it("holds an incomplete event until it ends", () => {
    const parser = new SseParser();
    expect(parser.feed("event: text\ndata: partial")).toEqual([]);
    expect(parser.feed("\n\n")).toEqual([{ event: "text", data: "partial" }]);
  });
});
