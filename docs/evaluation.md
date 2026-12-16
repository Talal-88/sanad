# Evaluation

Retrieval and answers are measured on a written question set,
[eval/questions.yaml](../eval/questions.yaml).

## The question set

- **70 questions.** The documents answer 60 of them, 30 asked in Arabic and 30 in English,
  and do not answer the other 10.
- **30 ask for a figure** from the performance-indicator tables, such as a 2040 target or a
  baseline value. The other 30 are answered by the text: the Royal Directives, how the vision
  was prepared, the strategic directions of the priorities, the closing chapter.
- **Answering pages in both documents.** The two documents are the Arabic and English editions
  of one text, so each answer is in both, and a question asked in English can be answered from
  the English page or from the Arabic one. A passage counts as relevant when it comes from an
  answering page.
- **Expected figures.** A figure question lists the numbers a correct answer states, and an
  answer passes when it writes each of them, in either script (`91.6` or `٩١٫٦`). A list of
  alternatives covers a target stated in two ways: the table gives 91.6% for the non-oil share
  of GDP, and the infographic on page 10 says "more than 90%".
- **Questions the documents do not answer.** Two are off topic (the 2022 World Cup, the capital
  of Japan). Eight ask about something close to what the documents cover that they do not
  state: a target for the unemployment rate, the number of tourists, the population in 2040,
  the cost of the vision, who heads its follow-up unit, VAT, a national railway, and the
  number of public universities.

Check the set against the ingested text:

```powershell
uv run sanad eval questions
```

It reports any answering page that no chunk covers, and any expected figure missing from the
extracted text of its pages. On the current documents it reports one: the 2040 target for the
current account deficit (-1.5%) is extracted as "%.5 -1" on Arabic page 31, so only the
English page states it.

**How the questions were written, and the bias that brings.** The developer wrote them after
reading the extracted text of both documents, set each question's pages and figures by hand,
and checked every figure against the page text with the command above. Questions written this
way tend to reuse the documents' words, which favours keyword search over a real user's
phrasing, and they ask only what the documents state clearly. They also come from one person.
The results describe Sanad on this set, not on real users' questions.

## Retrieval

```powershell
uv run sanad eval retrieval
```

Each question is searched once with each method (30 candidates each), and the rankings are
fused by RRF in all seven combinations, so the combinations are compared on the same searches.
For each combination the command records the rank of the first passage from an answering page:
from either document, from the document in the question's language, and from the document in
the other language. It prints a table for each, and writes every question's ranks to
[eval/results/retrieval.json](../eval/results/retrieval.json).

Results on the 60 answerable questions, run on 15 December 2026 over the index of the 116
chunks of version 1.0.0. The results file records version 0.7.0, because the version number
changes only in the release commit, after the run. Searching all 70 questions took 12 s once
the model was loaded.

| Methods | Either document: hit@1 | hit@5 | hit@8 | MRR@10 | Other-language document: hit@5 | hit@8 |
|---|---|---|---|---|---|---|
| Dense | 68% | 90% | 95% | 0.79 | 72% | 75% |
| Sparse | 60% | 75% | 87% | 0.67 | 2% | 2% |
| BM25 | 75% | 98% | 98% | 0.85 | 0% | 0% |
| Dense + BM25 | 72% | 98% | 98% | 0.82 | 0% | 2% |
| Dense + sparse + BM25 | 72% | 95% | 97% | 0.80 | 0% | 2% |

hit@k is the share of questions with a passage from an answering page in the top k; the model
sees the top 8 by default. MRR@10 is the mean of 1/rank of the first such passage, counting 0
below rank 10. The other two combinations are in the command's output and the results file.

- **Only dense search finds the other edition.** Dense search put the answering page of the
  other-language edition in the top 8 for 75% of the questions. Every combination with a
  keyword method did so for at most 15% (dense + sparse), because keyword methods only find
  passages in the question's language and outvote dense search in the fusion.
- **Keyword search finds the same-language page more often.** BM25 alone put an answering page
  first for 75% of the questions and in the top 5 for 98%; dense search for 68% and 90%. The
  question set favours keyword search, because its questions reuse the documents' words (see
  above), so the gap may be smaller on real users' questions.
- **Arabic passages are harder to find.** With dense search, an answering page from the Arabic
  edition was in the top 8 for 83% of the Arabic questions and 60% of the English ones; from
  the English edition, for 90% of both. Version 0.7.0 measured the same, except 93% for the
  English edition and the Arabic questions, so the extraction errors fixed in version 1.0 do
  not explain the gap. What does has not been measured.
- **No score tells the questions the documents cannot answer.** The best dense score of the
  10 such questions ranged from 0.353 to 0.637 (median 0.585), against 0.452 to 0.749 (median
  0.610) for the 60 answerable ones. A cut-off at 0.5 would refuse only 2 of the 10, and 4
  answerable questions with them; one at 0.6 would refuse 5 of the 10 and 28 answerable ones.
  Sanad leaves that decision to the model.

**Before and after the extraction fixes.** Version 1.0 fixed the three extraction faults the
first evaluation found: swapped letters in Arabic ligatures, number pairs reversed in Arabic
tables, and text the page paints over (see [How ingestion works](ingestion.md#how-ingestion-works)). This
changed 21 of the 54 Arabic chunks and merged two English chunks into one, so the index went
from 117 chunks to 116. Retrieval barely moved. With dense search, hit@8 stayed at 95%, and
hit@1 went from 70% to 68%, which is one question. Ranks changed for 18 of the 60 questions,
almost all by one to three places. The question that lost its first place shows a fault in the
old result, not in the new search: for the four pillars of the vision (q48, Arabic), the
passage dense search ranked first in version 0.7.0 came from English page 16 and counted as a
hit in the English edition, but its text was the Arabic paragraph hidden on that page. Now
the first answering passage is third, from the Arabic edition, and the text English page 16
shows is not in the top 30. The version 0.7.0 results are kept in
[eval/results/0.7.0/](../eval/results/0.7.0/).

## Answers

```powershell
uv run sanad eval answers
```

Every question is asked through the model with the current settings (`-k`, `--method` and
`--model` change them), and each answer is checked automatically:

- **Answered with a citation**: the model wrote an answer that cites at least one passage.
- **Cites a passage from an answering page**: at least one cited passage comes from a page
  that answers the question, in either document.
- **States the expected figures**: for a figure question, the answer writes every expected
  number.
- **Not found**: the model replied that the documents do not answer, which is right only for
  the questions they do not answer.
- **Language**: a written answer is in the language of the question.

The command also records how long each answer took and how long the prompt was. It writes
each result to a file under `eval/results/`, named after the model, `-k` and the search
methods, as soon as the answer is checked, so a run of about two hours can be stopped and
continued with `--resume`. `--only` asks a few questions by id.

These checks are narrow. An answer can cite the right page and state the right figure and
still add a sentence its passages do not support, and a text question has no figure to check.
So a sample of answers is also checked by hand, sentence by sentence, in
[eval/faithfulness.md](../eval/faithfulness.md).

Results with the default settings (`qwen3:4b-instruct`, top 8 passages, dense search) on the
development machine: AMD Ryzen 7 7730U (8 cores, 16 threads), 16 GB RAM, no GPU, Ollama
0.40.21. Both versions were run on 15 December 2026: version 0.7.0 before the extraction
fixes, in 2.5 hours for all 70 questions, and version 1.0.0 after them, in 3 hours 16 minutes.

| Check | Version 0.7.0 | Version 1.0.0 |
|---|---|---|
| Answerable questions answered with a citation | 58 of 60 (97%) | 58 of 60 (97%) |
| ... that cite a passage from an answering page | 56 of 60 (93%) | 56 of 60 (93%) |
| ... that were shown a passage from an answering page | 57 of 60 (95%) | 57 of 60 (95%) |
| Figure questions whose answer states the expected figures | 28 of 30 (93%) | 29 of 30 (97%) |
| Answerable questions the model said the documents do not answer | 1 of 60 | 2 of 60 |
| Questions the documents do not answer that got the not-found reply | 10 of 10 | 9 of 10 |
| Written answers in the language of the question | 59 of 59 | 59 of 59 |
| Time per answer | median 90 s, 47 to 584 s | median 126 s, 41 to 824 s (68 answers, see below) |
| Prompt length | median 3,558 tokens, 2,104 to 5,011 | median 3,556 tokens, 2,104 to 5,008 |

The model runs with a fixed seed, so the same prompt gets the same reply. But the fixes changed
the text of 21 Arabic chunks, and so the passages shown or their wording for many questions:
43 of the 70 answers came out word for word the same. The two columns compare the two
versions, not the effect of each fix alone.

What went wrong in version 1.0.0, and what changed since 0.7.0:

- **Retrieval missed the same three questions.** For the inflation target (q05), the national
  priorities (q36) and the government's future role in public services (q59), no passage from
  an answering page was among the eight shown (dense ranks 12, 20 and 10). The model said the
  documents do not answer q05, and answered q36 and q59 from other pages.
- **The wrong figure is fixed.** Asked for Oman's 2018 rank on the security pillar of the
  Global Competitiveness Index (q13), the model now answers "4th out of 140", citing the Arabic
  table row. In version 0.7.0 that row read "140/4", and the model answered "140 out of 140".
- **One question the documents do not answer got an answer.** Asked how much the government
  will spend on implementing the vision (u03), the model gave the 2040 target for public
  expenditure as a share of GDP (25%), citing the English indicator table. The figure is in the
  documents, but it is not the cost of the vision. In version 0.7.0, shown 6 of the same
  passages, the model replied that the documents do not answer.
- **The four pillars (q48) are still not answered.** The model said the documents do not
  answer, although a passage from the answering Arabic page was shown. In version 0.7.0 it
  wrote a sentence saying so and then `NOT_FOUND`, which counted as an answer without a
  citation; a reply that ends with the marker now counts as not found.
- **Time.** Answers took a median of 126 s, against 90 s in version 0.7.0, although the prompts
  were as long and the replies as short (a median of 35.5 generated tokens, against 35). So
  the model had the same work to do; why it was slower was not measured, and times varied
  widely within both runs. The slowest answer took 824 s (q46). Two answers are left out of
  the time figures: q01 and q02 took 7 and 10 s, because Ollama still held their prompts from
  screenshots taken just before the run. A not-found reply took 41 to 101 s.

The hand check of twelve answers from version 0.7.0 found 12 of 15 sentences supported by the
passages they cite, 1 supported by another passage the model was shown, and 2 that state
something the passages do not: a target's "or top 10 countries" turned into "counts as top
10", and a definition of three-dimensional cities that adds ideas from nearby sentences. The
details are in [eval/faithfulness.md](../eval/faithfulness.md). It was not repeated for version
1.0.0, where 6 of those 12 answers are word for word the same and 6 changed.

### Comparing two settings

This comparison was run on version 0.7.0 and not repeated for 1.0.0. Retrieval suggested one
alternative to the default: dense + BM25 put an answering page in the
top 5 for 98% of the questions, against 95% in the top 8 for dense alone, so the model could
read shorter prompts. Both settings were run through the model on all 70 questions on the same
day and machine:

```powershell
uv run sanad eval answers -m dense -m bm25 -k 5
```

| Check | Dense, top 8 (default) | Dense + BM25, top 5 |
|---|---|---|
| Answerable questions answered with a citation | 58 of 60 | 59 of 60 |
| ... that cite a passage from an answering page | 56 of 60 | 57 of 60 |
| ... that were shown a passage from an answering page | 57 of 60 | 59 of 60 |
| Figure questions whose answer states the expected figures | 28 of 30 | 30 of 30 |
| Answerable questions the model said the documents do not answer | 1 of 60 | 1 of 60 |
| Questions the documents do not answer that got the not-found reply | 10 of 10 | 10 of 10 |
| Answers that cite an answering page of the other-language edition | 40 of 60 | 1 of 60 |
| Prompt length, median | 3,558 tokens | 2,488 tokens |
| Time per answer, median | 90 s | 91 s |
| Time for the not-found replies to the 10 unanswerable questions, median | 77 s | 40 s |

Five questions came out differently. Dense + BM25 found the inflation target (q05) and the
government's future role (q59), which dense search had missed, and cited the English row for
the security rank (q13) instead of the Arabic one the model misread. It stated the right share
of private-sector jobs for Omanis (q03) but cited the infographic, which does not give it,
instead of the table row it was also shown. For the four pillars (q48) it said the documents do
not answer. Time per answer varied too much on this laptop to show the effect of shorter
prompts; both runs had slow stretches. The not-found replies, whose time is almost all prompt
reading, show it best.

**The default stays dense search with 8 passages.** Dense + BM25 did better on 3 questions and
worse on 1, a small difference on a set that favours keyword search (see
[the question set](#the-question-set)). It gets there by showing passages in the question's
language: 1 answer cited the other edition, against 40. Here that costs nothing, because the two
editions say the same thing. But a corpus where some documents exist in one language only is
the case Sanad is built for, and there keyword methods find same-language passages from other
documents and push the answer down (see [Why dense only by default](search.md#how-retrieval-works)).
For a corpus where every document exists in both languages, `SANAD_SEARCH_METHODS=["dense","bm25"]`
with `SANAD_TOP_K=5` measured slightly better and reads shorter prompts.
