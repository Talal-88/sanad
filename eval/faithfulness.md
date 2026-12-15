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
