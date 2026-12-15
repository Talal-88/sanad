// Shapes of the API's JSON, as sent by src/sanad/api.py. Field names follow the API.

export type Language = "ar" | "en";

export interface Source {
  number: number;
  chunk_id: string;
  doc_id: string;
  citation: string;
  heading: string | null;
  page_start: number;
  page_end: number;
  text: string;
}

/** answered: cites a source; uncited: cites none; not_found: the documents do not answer. */
export type Outcome = "answered" | "uncited" | "not_found";

export interface AnswerResult {
  question: string;
  language: Language;
  text: string;
  outcome: Outcome;
  model: string;
  cited: number[];
  stats: {
    retrieve_seconds: number;
    generate_seconds: number;
    prompt_tokens: number | null;
    output_tokens: number | null;
    truncated: boolean;
  };
}

export interface DocumentInfo {
  id: string;
  title: string;
  language: Language;
}

export interface Health {
  status: string;
  version: string;
  embedding_model: string;
  indexed_chunks: number;
  documents: DocumentInfo[];
  llm: { model: string; available: boolean; detail: string };
}

export type AskEvent =
  | { type: "sources"; sources: Source[] }
  | { type: "thinking"; text: string }
  | { type: "text"; text: string }
  /** The text so far is withdrawn: the model ended by saying the sources do not answer. */
  | { type: "withdrawn" }
  | { type: "done"; answer: AnswerResult }
  | { type: "error"; code: string; message: string };
