# Answering

Answers are written by a small language model that runs locally in
[Ollama](https://ollama.com), so questions and documents never leave the machine. Install
Ollama, then pull the default model, `qwen3:4b-instruct` (about 2.5 GB):

```powershell
ollama pull qwen3:4b-instruct
```

Ask in Arabic or English:

```powershell
uv run sanad ask "What are the goals for the health sector?"
```

```powershell
uv run sanad ask "ما أولويات قطاع التعليم؟"
```

The answer is printed as it is written, in the language of the question, with numbered
citations such as `[2]`. The cited sources follow, each with its document, pages and the end of its heading.
`--model qwen3:1.7b` tries another model, `-k` sets how many passages the model sees, and
`--show-thinking` prints the reasoning of models that reason before answering.

## How answering works

1. **Retrieval.** The question is searched as in `sanad search`, and the top passages
   (`SANAD_TOP_K`, 8 by default) become numbered sources.
2. **Prompt.** The model sees each source's text and the last two levels of its heading,
   numbered `[1]` to `[n]` in rank order, up to 12,000 characters. It is told to use only the sources, cite each sentence by
   number, answer in the question's language, and reply `NOT_FOUND` if the sources do not
   answer. Page numbers stay out of the prompt: the model cites numbers and Sanad turns them
   into exact citations.
3. **Generation.** The model streams its answer through Ollama. The context window is set
   explicitly (`SANAD_LLM_CONTEXT`, 8,192 tokens), because Ollama silently cuts a prompt that
   does not fit. Reasoning models also work: Ollama returns their reasoning apart from the
   answer, and only the answer is shown.
4. **Citation check.** Citation markers are rewritten in one form (`[1][3]`, also from Arabic
   digits or `[1-3]`), and numbers that point to no source are removed, while the answer
   streams. Each answer is marked *answered* (cites at least one source), *uncited* (cites
   none; the CLI warns) or *not found* (the model's reply starts or ends with `NOT_FOUND`, or
   nothing was retrieved), which prints a plain message in the question's language instead.
   The marker itself is never shown. A reply that ends with it has already streamed its first
   part, so the CLI marks that part withdrawn and the web app clears it.

Tests and CI use a scripted fake model, so they never need Ollama.

## Measured

A hand-checked smoke test on the development machine (CPU only) with `qwen3:4b-instruct` and
the default settings: six questions about Vision 2040 priorities (health, education, economic
diversification, the labour market, the environment, and governance; three asked in English and
three in Arabic) and two questions the documents cannot answer.

- All six were answered in the language of the question, and every answer cited at least one
  passage from the document in the other language.
- Each of the 27 sentences in those answers was checked against the passages it cites. 23 are
  fully supported by them. 4 also draw on another passage the model was shown but did not cite
  for that sentence. No sentence stated anything that is not in the passages.
- Both questions the documents cannot answer ("Who won the 2022 FIFA World Cup?", and an
  Arabic question about the capital of Japan) got the not-found reply.
- Two of the three Arabic answers have a language slip: one misspelled word, and one
  grammatical agreement error.
- An answer took 80 to 130 s, and 57 and 72 s for the two not found. Most of that is the model
  reading the prompt (1,853 to 3,706 tokens, at 36 to 41 tokens per second); writing the answer
  (126 to 235 tokens) took 21 to 35 s. Retrieval took about 0.3 s. Starting `sanad ask` also
  loads the embedding model, which took 30 to 60 s.

The planned default was `qwen3:4b`, but Ollama's `qwen3:4b` tag is now Qwen3-4B-Thinking-2507,
which always reasons before it answers. On the health question it read the prompt in 54 s, spent
all 2,048 output tokens reasoning (328 s), and wrote no answer. `qwen3:4b-instruct` is the same
model without the reasoning step. Showing only the last two heading levels of each source cut
that question's prompt from 2,088 to 1,853 tokens.

One more question, asked through `sanad ask` to try the command end to end (2 min 5 s, model
loading included), exposed a wrong figure. Asked about the private sector, the model gave 40%
as the target for the non-oil share of GDP. 40% is the 2040 target for Omanis' share of new
private-sector jobs; the documents give 91.6% for the non-oil share (English p. 31). The cited
passage is a table whose labels and values were extracted as two separate lists.

### Re-checked in version 0.6

After tables were read row by row and the documents re-ingested and re-indexed, that question
and three that need a figure from an indicator table were asked again through `sanad ask`, with
the same model and settings. Each answer was checked by hand against the table rows.

| Question | Answer | Table row |
|---|---|---|
| What does Vision 2040 say about the role of the private sector? | No figure (see below) | Gives none: "New Indicator, under development" (English p. 35) |
| What is the 2040 target for the non-oil share of GDP? | 91.6% | Right (English p. 31) |
| ما المستهدف لنسبة إجمالي الدين العام إلى الناتج المحلي الإجمالي؟ | لا يتجاوز 60% in 2030 and 2040 | Right (both p. 31) |
| What is Oman's baseline in the Global Innovation Index, and what is the 2040 target? | 32.8 (out of 100); above 51.98 or top 20 | Right (both p. 21) |

For each question a search with the same settings put the passage holding the right table row
first among the eight passages shown to the model, or second for the Arabic debt question. The
answers were asked before a last change to headings, which moved only the introduction pages
(English 10 and 11, Arabic 13 to 17); the searches were run again after it, with the same
ranks.

The private-sector answer no longer gives a wrong figure, but it is not fully supported. Of its
four sentences, two are supported by the passages they cite. The other two say the private
sector is key to "an enabling environment and effective policies", "creating employment" and
"social well-being", which the cited passages do not say. The model was shown a table row with
the Omanis' share of new private-sector jobs (11.6% in 2016), and did not use it.

An answer took 95 to 137 s end to end, model loading included; the model took 65 to 105 s.
Prompts are longer than before (3,011 to 4,664 tokens), because a table row now carries its
column names.

Twelve questions are a smoke test, not an evaluation; the [evaluation](evaluation.md#answers) measures
answers on 70 questions.

## Limitations

- An answer takes one and a half to two minutes on a CPU, most of it spent reading the prompt.
  Fewer passages (`-k`) shorten it. `sanad serve` (see [Web app](web-app.md)) keeps both models loaded, so the
  embedding model's start-up cost is paid once.
- Figures from infographics are not reliable: their labels and numbers are extracted as
  separate lists, so the model can pair them wrongly (see above). The indicator tables are
  read row by row since version 0.6 (see How ingestion works).
- A sentence sometimes cites one of two passages that support it, or a weaker one.
- A broad question can get general statements that the cited passages do not make (two of the
  four sentences of the private-sector answer above).
- The 4B model makes occasional spelling and grammar mistakes in Arabic.
- Whether the documents answer a question is the model's decision; there is no retrieval-score
  threshold, because none separates the questions in the [evaluation](evaluation.md#retrieval). A question
  they cannot answer still costs a full prompt read.
