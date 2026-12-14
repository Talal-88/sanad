import type { Source } from "./types";

const MARKER = /\[(\d+)\]/g;

/** Split an answer into text and citation numbers: "A [1]." → ["A ", 1, "."]. */
export function splitCitations(text: string): (string | number)[] {
  const parts: (string | number)[] = [];
  let last = 0;
  for (const match of text.matchAll(MARKER)) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    parts.push(Number(match[1]));
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

/** Source numbers cited in the text, in number order. */
export function citedNumbers(text: string): number[] {
  const numbers = splitCitations(text).filter((part) => typeof part === "number");
  return [...new Set(numbers)].sort((a, b) => a - b);
}

export function pageLabel(source: Pick<Source, "page_start" | "page_end">): string {
  return source.page_start === source.page_end
    ? `p. ${source.page_start}`
    : `pp. ${source.page_start}–${source.page_end}`;
}
