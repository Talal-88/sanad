# Documents and ingestion

The documents Sanad indexes are listed in [sources.yaml](../sources.yaml): the Oman Vision 2040
document in Arabic and in English, as published by the Oman Vision 2040 Implementation
Follow-up Unit.

The PDFs are not stored in this repository. Download them from their official publishers into
`data/raw/`; each file is checked against the SHA-256 recorded in `sources.yaml`:

```powershell
uv run sanad download
```

The documents belong to their publishers. Sanad indexes them locally to search and quote short
passages with citations; check each publisher's terms before redistributing them.

Then extract and chunk them:

```powershell
uv run sanad ingest
```

This writes `data/processed/chunks.jsonl` (one cited chunk per line) and the cleaned text of
every page under `data/processed/pages/`.

## How ingestion works

1. **Extraction** (PyMuPDF) reads each page with the position of every character, and every
   line keeps its position on the page. Text drawn twice in the same place (a shadow effect)
   is read once, and a line is split where four font sizes of empty space separate its
   characters, which happens when a PDF stores two table cells on the same baseline.
   Text that the page paints over is left out (`sanad.hidden`): a span counts as hidden when
   an opaque shape with straight edges, drawn after it, covers it, and so does every clip in
   force. This removes an Arabic paragraph under the panel of English page 16, an old heading
   under a white box on Arabic page 8 (it gave the author an earlier title), old footers on
   13 Arabic pages, and an older copy of the table drawn under Arabic page 21. A shape with
   curves, or in a group that fades or blends it, is taken to hide nothing.
2. **Tables.** The 24 indicator tables (Arabic and English pages 21 to 43) store their text
   column by column: every indicator name, then every baseline value, then every target.
   `sanad.tables` finds them from the boxes drawn behind their column headers and indicator
   names, and rewrites each row as one line that keeps every value with its indicator and its
   column: "Oil/Non-Oil Share of GDP | Baseline Values: Oil: 39% Non-Oil: 61% (2017) |
   2030 Target: 16.1% 83.9% | 2040 Target: 8.4% 91.6%". Text set across several columns
   names all of them ("2030 Target, 2040 Target: Does not Exceed 60%"). On both documents it
   finds exactly these 24 tables, with all 136 rows, and nothing else; the diagram of the
   national priorities, also boxes in rows and columns, is told apart because its boxes are
   about as tall as they are wide, where table cells are at least 2.5 times wider than tall.
3. **Arabic repair.** Some Arabic PDFs use fonts with broken character maps: ligatures come
   out in the wrong order ("املادة" for "المادة"), hamza glyphs come out as `�`, and words are
   drawn out of order. `sanad.pdf_arabic` rebuilds the text from glyph positions; it repairs
   this damage in the Arabic Vision 2040 document, including a lam-alef glyph after a plain
   lam ("اللامركزية"), the single glyph for "الله", and number pairs that the tables set right
   to left ("4/140", which reads "140/4" on the page).
4. **OCR fallback.** Pages that are only a scanned image go through Tesseract (Arabic and
   English) when it is installed, and are reported as skipped when it is not.
5. **Normalisation.** Presentation forms, tatweel and invisible marks are cleaned for display;
   a stronger form (no diacritics, unified alef/yaa/taa marbuta, Western digits) is used only
   for keyword matching.
6. **Chunking.** Documents are split by heading, and each chunk keeps its heading path
   ("أولوياتنا الوطنية وتوجهاتنا الاستراتيجية › الصحة نظام صحي رائد بمعايير عالمية ›
   مؤشرات الأداء"). Every chunk records its document, heading and page range, which is what
   citations use. Headings are found from font size and numbering, and nest by size. The
   Vision documents are designed pages rather than reports, so `sanad.chunk` also:
   - measures the body size of each page, because whole English pages are set in 11 pt where
     most text is 9 pt;
   - joins the lines of a heading set over several lines by their position, since the PDF
     may store other text between them;
   - reads a heading stored after the text under it ("مقدمة") before that text, and reads
     large labels drawn under all the text that follows them, such as the steps of a diagram,
     as text;
   - does not take a number that finishes a phrase in a figure ("Value > 51.98 / or Top /
     20 Countries") for a numbered heading;
   - treats a heading repeated on three or more pages ("Performance Indicators",
     "Objectives") as a label that never holds other headings;
   - counts sizes within 2 pt as one level, because sibling Arabic priorities are set at 22,
     24 and 26 pt;
   - joins the lines of a title page ("أولوياتنا الوطنية / وتوجهاتنا الاستراتيجية", set at 34 and
     26 pt) into one heading that starts a new part.

   Running headers and footers are removed, including a footer that repeats in the page
   margins with its page number set into it, and so are page numbers and tables of contents.
   (Splitting legal texts by article is also supported, for `kind: law` sources.)

To enable OCR on Windows, install Tesseract, then check it with `uv run sanad doctor`:

```powershell
winget install --id UB-Mannheim.TesseractOCR
```

## Known limitations

- Where a PDF draws a glyph with no character mapping at all, the letter cannot be recovered.
- Only tables drawn with a box behind each header and each row name are rebuilt. Figures in
  infographics, such as the Arabic overview on pages 10 and 11, still come out as separate
  labels and numbers.
- A few Arabic table cells are stored oddly in the PDF itself. On Arabic page 31 the 2030
  deficit target holds the digits 1 and 7 at the same position, and comes out as "%7-1 عجز"
  where the English page has "-7% Deficit". The 2040 target next to it comes out as
  "%.5 -1 عجز" for "-1.5% Deficit".
- The cover pages and the partners' logo pages (pages 7 and 48 in Arabic, 6 and 49 in English)
  are scanned artwork that OCR turns into noise, so they are listed as `skip_pages` in
  `sources.yaml` and left out. This also drops the short acknowledgements paragraph on English
  page 49.
- The title of the national priorities diagram (Arabic page 17) is stored after the diagram,
  so it heads nothing.
- Nothing in the layout closes the chapter of priorities, so in Arabic the closing chapter
  ("نتقدم بثقة") and the mapping to the Sustainable Development Goals sit under it.
- A priority's heading joins its name and its strategic direction, as the page sets them
  together, so the last two levels of a path average 135 characters.
- Hidden text is found only under shapes with straight edges. The old page number "12" on
  Arabic page 21 sits under a curved shape and is still read.

### Measured

Heading paths were checked against the documents' structure by a script, on the chunks of
version 0.5.0 and of this version (same PDFs, same settings). A priority chunk "names its
priority" when its path holds that priority's name and no other. The page text grew between
the two versions because table rows now name their columns.

| | Arabic, 0.5.0 | Arabic, now | English, 0.5.0 | English, now |
|---|---|---|---|---|
| Chunks on the priority pages (20 to 43) that name their priority | 9 of 39 | 37 of 37 | 32 of 56 | 42 of 42 |
| Chunks of the introduction, conclusion and SDG pages that name their section | 6 of 8 | 10 of 10 | 4 of 19 | 11 of 11 |
| Chunks that contain the running footer | 25 | 0 | 1 | 0 |
| Characters of page text found in no chunk | 873 of 53,019 | 71 of 57,108 | 6,385 of 66,311 | 18 of 68,046 |
| Chunks | 53 | 54 | 85 | 63 |

The lost text was the largest fault. Version 0.5.0 dropped pages as if they were an index (an
index page is mostly heading-sized lines, and 11 pt text counted as heading-sized against a
9 pt body): English pages 7, 8, 11, 12, 14 and 44, which hold the Royal Directives, the first
page of the address by His Majesty, the vision statement, two pages of the introduction and
the first page of the closing chapter, and Arabic pages 6 and 14. What is still lost is heading
lines with no text under them, such as "Our Vision" on English page 10. Every English path
started with "Vision Document", the cover title, which is also the running footer; it is now
recognised as the document's name.
