import { describe, expect, it } from "vitest";

import { citedNumbers, pageLabel, splitCitations } from "./citations";

describe("splitCitations", () => {
  it("separates citation numbers from text", () => {
    expect(splitCitations("Health [1][3]. Education [2].")).toEqual([
      "Health ",
      1,
      3,
      ". Education ",
      2,
      ".",
    ]);
  });

  it("leaves text without citations whole", () => {
    expect(splitCitations("No sources.")).toEqual(["No sources."]);
    expect(splitCitations("")).toEqual([]);
  });

  it("works in Arabic text", () => {
    expect(splitCitations("نظام صحي [2]، وتعليم [1].")).toEqual([
      "نظام صحي ",
      2,
      "، وتعليم ",
      1,
      ".",
    ]);
  });
});

describe("citedNumbers", () => {
  it("lists each cited number once, in order", () => {
    expect(citedNumbers("A [3]. B [1][3]. C [2].")).toEqual([1, 2, 3]);
  });
});

describe("pageLabel", () => {
  it("formats one page or a range", () => {
    expect(pageLabel({ page_start: 22, page_end: 22 })).toBe("p. 22");
    expect(pageLabel({ page_start: 22, page_end: 23 })).toBe("pp. 22–23");
  });
});
