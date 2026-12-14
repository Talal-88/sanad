import { describe, expect, it } from "vitest";

import { detectLanguage } from "./language";

describe("detectLanguage", () => {
  it.each([
    ["What are the goals for the health sector?", "en"],
    ["ما أهداف قطاع الصحة؟", "ar"],
    ["ما أولويات رؤية عمان 2040 في قطاع ICT؟", "ar"],
    ["What does the document say about التنويع الاقتصادي?", "en"],
    ["2040?", "en"],
  ])("%s → %s", (text, expected) => {
    expect(detectLanguage(text)).toBe(expected);
  });
});
