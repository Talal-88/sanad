import { documentUrl } from "../api";
import { pageLabel } from "../citations";
import type { DocumentInfo, Source } from "../types";

interface Props {
  turnId: number;
  sources: Source[];
  cited: number[];
  documents: ReadonlyMap<string, DocumentInfo>;
  open: number | null;
  onToggle: (number: number) => void;
}

export function sourceElementId(turnId: number, number: number): string {
  return `turn-${turnId}-source-${number}`;
}

export function SourceList({ turnId, sources, cited, documents, open, onToggle }: Props) {
  const citedSet = new Set(cited);
  const citedSources = sources.filter((s) => citedSet.has(s.number));
  const others = sources.filter((s) => !citedSet.has(s.number));
  const card = (source: Source) => (
    <SourceCard
      key={source.number}
      id={sourceElementId(turnId, source.number)}
      source={source}
      doc={documents.get(source.doc_id)}
      open={open === source.number}
      onToggle={() => onToggle(source.number)}
    />
  );

  return (
    <div className="sources">
      {citedSources.length > 0 ? (
        <>
          <h3>Sources</h3>
          <ol>{citedSources.map(card)}</ol>
        </>
      ) : null}
      {others.length > 0 ? (
        <details className="other-sources">
          <summary>
            {citedSources.length > 0
              ? `${others.length} more passages were searched but not cited`
              : `${others.length} passages were searched`}
          </summary>
          <ol>{others.map(card)}</ol>
        </details>
      ) : null}
    </div>
  );
}

interface CardProps {
  id: string;
  source: Source;
  doc: DocumentInfo | undefined;
  open: boolean;
  onToggle: () => void;
}

function SourceCard({ id, source, doc, open, onToggle }: CardProps) {
  const language = doc?.language;
  return (
    <li id={id} className={open ? "source open" : "source"}>
      <button type="button" className="source-head" aria-expanded={open} onClick={onToggle}>
        <span className="source-number">{source.number}</span>
        <span className="source-title" dir="auto">
          {doc?.title ?? source.doc_id}
        </span>
        <span className="source-pages">{pageLabel(source)}</span>
        {source.heading ? (
          <span className="source-heading" dir="auto">
            {source.heading}
          </span>
        ) : null}
      </button>
      {open ? (
        <div className="source-body">
          <p dir={language === "ar" ? "rtl" : "auto"} lang={language}>
            {source.text}
          </p>
          <a href={documentUrl(source.doc_id, source.page_start)} target="_blank" rel="noreferrer">
            Open the PDF at page {source.page_start}
          </a>
        </div>
      ) : null}
    </li>
  );
}
