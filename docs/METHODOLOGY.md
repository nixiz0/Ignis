# How Ignis measures — and what it cannot tell you

Ignis exists to answer practical questions *on your own hardware*: which model, which quantization, thinking or
not, for which task. This page explains how each number is produced so you can judge how much to trust it.

## 1. The questions

- **Original.** Every question was written for Ignis. None is copied from a public benchmark (MMLU, GPQA, GSM8K,
  IFEval, BFCL, HumanEval…), so a model cannot have memorized the answer. Public benchmarks leak into training
  data; that is why leaderboards keep retiring them.
- **Realistic.** They look like what people actually ask: a receipt to turn into JSON, a pagination bug, "book me a
  table tonight", a contract clause amended later in the document, a bill to split.
- **One checkable answer.** If two experts could disagree, the question is rewritten or dropped. Numbers are
  computed in Python, facts are stable (nothing that changes over time).
- **Proven graders.** Each question carries a reference answer that must pass and typical wrong answers that must
  fail. `ignis selftest` runs them all; CI runs it on Windows, Linux and macOS.
- **Tiers.** The *quick* tier is about a third of each category (screening); the *full* tier is everything
  (finalists). Results from different tiers are never mixed in one comparison; hand-picked question sets are shown
  apart and never recommended.

## 2. Grading (no model grades another)

| Category | Graded by |
|---|---|
| Code | the code is executed against hidden tests (standard library only, temp folder, timeout) |
| Data & SQL | the query is executed on SQLite; rows compared with a reference query's rows |
| Tools & agents | a scripted environment answers tool calls; checks the calls, their arguments, forbidden actions, asking first, and the final answer |
| Instructions | every constraint checked by a program (counts, words, format, language…) |
| Extraction | the JSON compared field by field (formats normalized, order-insensitive lists) |
| Summaries | required facts present, forbidden claims absent, **no number that is not in the source**, length |
| Reasoning / knowledge / long documents / languages | the final `ANSWER:` line (numbers in any common format) or a multiple-choice letter |
| Writing | optional, **blind** 1–5 grading by your agent with a rubric; always reported separately |

An error, a refusal, an empty answer or an answer cut off by the token budget counts as wrong. The token budget
(8,192 by default, thinking included) is deliberate: a model that thinks forever is unusable in practice.

## 3. Scores

- **Question score** = pass rate over repeats (`--repeat N`; 3 by default, so one lucky or unlucky answer does not
  decide a question): passed in 2 runs of 3 = 0.67. The report shows the number of runs per configuration
  ("Runs" column, a note above each leaderboard) and "2/3" in the question grid. Raising `--repeat` on an existing run
  (same command, same `--name`) adds only the missing runs.
- **Category score** = mean of its question scores.
- **Overall score** = mean of the category scores, so a category with many questions does not dominate.
- **95% interval** = bootstrap over questions (2,000 resamples, fixed seed): resample the questions, recompute the
  score exactly as above. It reflects how much the score would move with a different set of similar questions.

## 4. Comparisons ("does it matter?")

- **Paired**: two configurations are compared only on the questions both answered, question by question. Pairing
  removes the difficulty of each question from the comparison, which makes it far more sensitive than comparing two
  overall scores.
- **The difference** (in points) gets its own bootstrap 95% interval. It is **significant** when the interval
  excludes 0. Otherwise the report says **"no measurable difference"** — which means the test could not show one,
  *not* that the two are identical. More questions (full tier) or repeats narrow the interval.
- **One axis at a time**: the "What actually matters" section only compares runs of the same model that differ on
  exactly one setting — the quantization, or the reasoning setting (on/off, effort, budget). Comparisons that change
  two things at once are not drawn.
- **Routing table**: per task, the fastest configuration that is not measurably worse than the best one. When that
  pick scores lower but the gap cannot be shown with the available questions, it is flagged "to confirm".

## 5. Speed, memory, energy

- **Speed** (tokens/s writing and reading) is measured at rest, one request at a time, before the questions.
- **Time per question** is the median wall time per answer, thinking included: what you actually wait.
- **VRAM peak, GPU energy** come from `nvidia-smi` every 2 s (NVIDIA only for now). Energy covers the GPU only.
- **Placement** (how much of the model sits in GPU memory vs RAM) is read from llama.cpp's log.
- **Context**: every test runs at the same 16k-token context (the longest question ~5k + up to 8k of answer), on
  every machine, so scores stay comparable. **Max context in GPU** (report column, `fit` → `max_ctx`) is an
  *estimate* for daily use: the largest context that keeps the whole model in GPU memory on this machine, from the
  file size and the context memory per token read in the GGUF header (minus ~8% of VRAM kept free and ~0.8 GiB of
  compute buffers). It is not measured; speed at that context is not measured either.
- Close GPU-heavy programs (games, OBS, video editors) before benchmarking; `ignis optimize` lists them.

## 6. Known limits

- **Sample size.** Dozens of questions, not thousands. Per-category conclusions on the quick tier are fragile; the
  report says so. Use the full tier for decisions that matter.
- **Randomness.** At the recommended temperatures, answers vary between runs. Repeats (3 by default) average it out;
  they do not replace more questions: the 95% interval still comes from the number of questions.
- **Settings.** Results hold for the sampling, context and llama.cpp build used (all saved in each run's
  `summary.json`). Use each model card's recommended settings for a fair comparison.
- **Code execution.** Model-written code runs locally in a temp folder with a timeout and isolated Python. That is
  not a security sandbox: benchmark models from unknown sources in a VM or container.
- **Language detection** for the "answer in Spanish" type of constraint is a stop-word heuristic (en, fr, es, de, it).
- **Writing grades** are subjective by nature, hence blind, rubric-based and kept apart from verified scores.

## 7. Reproducibility

Every run folder (`my-data/runs/<name>/`) keeps every answer, the server command, the server log, GPU samples,
the hardware probe, and a fingerprint of the question set. The report is rebuilt from those files only
(`ignis report`), and `ignis bench rescore` re-grades saved answers after a grader fix without calling the model.
