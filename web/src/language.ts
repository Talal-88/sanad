import type { Language } from "./types";

const ARABIC = /[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]/;
const LETTER = /\p{L}/u;

/** "ar" when the text has more Arabic letters than Latin ones, as the server decides. */
export function detectLanguage(text: string): Language {
  let arabic = 0;
  let latin = 0;
  for (const char of text) {
    if (!LETTER.test(char)) continue;
    if (ARABIC.test(char)) arabic += 1;
    else if (/[a-z]/i.test(char)) latin += 1;
  }
  return arabic > latin ? "ar" : "en";
}

export function direction(language: Language): "rtl" | "ltr" {
  return language === "ar" ? "rtl" : "ltr";
}
