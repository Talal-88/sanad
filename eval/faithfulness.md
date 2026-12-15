# Hand check of answers

`sanad eval answers` checks whether an answer cites a passage from an answering page and
states the expected figures. It does not check whether every sentence is backed by the
passages it cites. This file records that check, done by hand on a sample of answers.

## Method

- **Sample.** Every fifth answerable question: q05, q10, q15, …, q60. The rule was fixed
  before any answer was read, so the sample does not depend on how the answers turned out.
  It holds six figure questions and six text questions, six asked in English and six in
  Arabic.
- **Unit.** Each sentence of an answer, or each item of a list.
- **Verdicts.**
  - *Supported*: everything the sentence states is in the passages it cites.
  - *Supported elsewhere*: it is in a passage the model was shown, but not in one it cites
    for that sentence.
  - *Not supported*: no passage the model was shown states it.
- **Reference.** The passages as the model saw them: the chunk text of each source listed in
  the results file, and the PDF page where a table cell is in doubt.

## Results: default settings

Run: `qwen3:4b-instruct`, top 8 passages, dense search, 15 December 2026
([results file](results/0.7.0/answers-qwen3-4b-instruct-k8-dense.jsonl)), version 0.7.0. Eleven
of the twelve sampled questions got a written answer, with 15 sentences between them.

These verdicts are for the answers of version 0.7.0. The check was not repeated for version
1.0.0, whose extraction fixes changed some passages: in its run, the answers to q05, q10, q15,
q25, q40 and q45 are word for word the same, and those to q20, q30, q35, q50, q55 and q60
changed.

| Verdict | Sentences |
|---|---|
| Supported | 12 |
| Supported elsewhere | 1 |
| Not supported | 2 |

| Question | Sentences | Verdicts and notes |
|---|---|---|
| q05 (en, figure) | - | Said the documents do not answer. None of the eight passages it was shown is from the page with the inflation target (p29), so the refusal is consistent with what it saw, but it is wrong for the question. |
| q10 (en, figure) | 1 | Supported. |
| q15 (en, figure) | 1 | Supported. |
| q20 (ar, figure) | 1 | Supported. |
| q25 (ar, figure) | 1 | Supported. |
| q30 (ar, figure) | 1 | Not supported. The figure (more than 1.8) is right, but the answer says reaching it counts as being in the top 10 countries; the table gives the value and a top-10 rank as alternatives ("or"). |
| q35 (en, text) | 1 | Supported. Every group listed is in the cited passage. |
| q40 (en, text) | 2 | Supported; supported elsewhere. The second sentence's "high value-added sectors" is in passage [2], which the answer cites for the first sentence, not in passage [1], which it cites for the second. |
| q45 (en, text) | 1 | Supported. |
| q50 (ar, text) | 1 | Supported. |
| q55 (ar, text) | 1 | Not supported. The passage defines three-dimensional cities as revolving around urban, social and economic development, with private-sector participation. The answer keeps the social and economic parts and the private sector, but adds a balance between urban and rural areas and smart use of land, which the passage does not tie to these cities. |
| q60 (ar, text) | 4 | Supported, all four. |

Two observations from reading the passages:

- In q55, the only passage shown from an answering page was from the English edition. The
  other seven were Arabic text from pages 8 to 16: six from the Arabic edition, and the hidden
  paragraph described next.
- The English edition's page 16 holds a paragraph of Arabic text in white, under the English
  paragraph, so it does not show on the page. Extraction keeps it, so the chunk
  `vision-2040-en:s005-p2` is Arabic text cited as the English edition's page 16. It was shown
  for q35, which cites it, and for q55.
