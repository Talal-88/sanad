import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import { applyEvent, newTurn, type Turn } from "../conversation";
import type { DocumentInfo, Source } from "../types";
import { TurnView } from "./TurnView";

afterEach(cleanup);

const DOCUMENTS = new Map<string, DocumentInfo>([
  ["vision-2040-ar", { id: "vision-2040-ar", title: "وثيقة رؤية عُمان ٢٠٤٠", language: "ar" }],
  ["vision-2040-en", { id: "vision-2040-en", title: "Oman Vision 2040", language: "en" }],
]);

function source(number: number, doc_id: string, page: number, text: string): Source {
  return {
    number,
    chunk_id: `${doc_id}:s${number}`,
    doc_id,
    citation: `${doc_id}, p. ${page}`,
    heading: `Heading ${number}`,
    page_start: page,
    page_end: page,
    text,
  };
}

const SOURCES = [
  source(1, "vision-2040-en", 22, "An inclusive and equitable healthcare system."),
  source(2, "vision-2040-ar", 23, "نظام صحي يتسم باللامركزية."),
  source(3, "vision-2040-en", 26, "Objectives for the private sector."),
];

function answeredTurn(text: string): Turn {
  let turn = newTurn(7, "What are the goals for the health sector?", 0);
  turn = applyEvent(turn, { type: "sources", sources: SOURCES }, 1);
  turn = applyEvent(turn, { type: "text", text }, 2);
  return applyEvent(
    turn,
    {
      type: "done",
      answer: {
        question: turn.question,
        language: "en",
        text,
        outcome: "answered",
        model: "qwen3:4b-instruct",
        cited: [1, 2],
        stats: {
          retrieve_seconds: 0.3,
          generate_seconds: 80,
          prompt_tokens: 1853,
          output_tokens: 185,
          truncated: false,
        },
      },
    },
    3,
  );
}

describe("TurnView", () => {
  it("turns citations into buttons and lists the cited sources", () => {
    render(
      <TurnView
        turn={answeredTurn("Inclusive care [1]. Decentralised [2].")}
        documents={DOCUMENTS}
      />,
    );

    expect(screen.getByRole("button", { name: "Source 1" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Source 2" })).toBeTruthy();
    const list = screen.getByRole("heading", { name: "Sources" }).nextElementSibling as HTMLElement;
    expect(within(list).getByText("Oman Vision 2040")).toBeTruthy();
    expect(within(list).getByText("وثيقة رؤية عُمان ٢٠٤٠")).toBeTruthy();
    expect(within(list).getByText("p. 23")).toBeTruthy();
    expect(screen.getByText("1 more passages were searched but not cited")).toBeTruthy();
  });

  it("opens the cited passage with a link to its PDF page", async () => {
    render(
      <TurnView
        turn={answeredTurn("Inclusive care [1]. Decentralised [2].")}
        documents={DOCUMENTS}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: "Source 2" }));

    const passage = screen.getByText("نظام صحي يتسم باللامركزية.");
    expect(passage.getAttribute("dir")).toBe("rtl");
    const link = screen.getByRole("link", { name: "Open the PDF at page 23" });
    expect(link.getAttribute("href")).toBe("/api/documents/vision-2040-ar#page=23");
    expect(link.getAttribute("target")).toBe("_blank");

    // The card header toggles it closed again.
    await userEvent.click(screen.getByRole("button", { expanded: true }));
    expect(screen.queryByText("نظام صحي يتسم باللامركزية.")).toBeNull();
  });

  it("shows a number with no source as plain text", () => {
    render(<TurnView turn={answeredTurn("Inclusive care [1] and [9].")} documents={DOCUMENTS} />);
    expect(screen.queryByRole("button", { name: "Source 9" })).toBeNull();
    expect(screen.getByText("[9]")).toBeTruthy();
  });

  it("falls back to the document id when titles are not loaded", () => {
    render(<TurnView turn={answeredTurn("Inclusive care [1].")} documents={new Map()} />);
    expect(screen.getAllByText("vision-2040-en").length).toBeGreaterThan(0);
  });

  it("lists cited sources while the answer is still being written", () => {
    let turn = newTurn(8, "Health?", 0);
    turn = applyEvent(turn, { type: "sources", sources: SOURCES }, 1);
    turn = applyEvent(turn, { type: "text", text: "Inclusive care [1]" }, 2);
    render(<TurnView turn={turn} documents={DOCUMENTS} />);
    expect(screen.getByRole("heading", { name: "Sources" })).toBeTruthy();
    expect(screen.getByText("2 more passages were searched but not cited")).toBeTruthy();
  });
});
