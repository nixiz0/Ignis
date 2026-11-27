# The question bank

Every question here was **written for Ignis**: none is copied from a public benchmark, so no model has seen
them during training. They aim at what people actually do with a local model: everyday questions, real code,
messy emails and receipts, tool use, summaries — and they are graded **automatically and deterministically**.

## Rules for a good question

1. **Realistic.** It looks like something a real person types. Real stakes, real formats (French invoices,
   flight emails, SQL on a shop database, a bug in a pagination function…).
2. **One correct answer, checkable by a program.** If two experts could disagree, rewrite it or drop it.
3. **Verified.** Every number is computed (run the maths in Python), every fact is stable and well established.
   No facts that change over time (prices, "current" leaders, records, populations).
4. **Self-contained.** Everything needed is in the prompt. If a date matters, the prompt gives "today".
5. **Fair to every model.** No trick wording; the difficulty is in the task, not in guessing the format.
6. **Has a reference answer that passes, and ideally a plausible wrong answer that fails** (`wrong`), proving the
   check is neither broken nor too lax. `uv run ignis selftest` must stay green.
7. **Fast.** A good model answers in a few hundred tokens. No 5,000-word essays.

## File format (TOML)

One file per category; each question is a `[[task]]` table.

```toml
[[task]]
id = "reasoning.split-bill"          # unique, "<category>.<slug>"
category = "reasoning"               # see CATEGORIES in tasks.py
title = "Split a restaurant bill with a tip"
quick = true                         # part of the quick tier (~1/3 of each category)
lang = "en"                          # en | fr | es | de | it  (default en)
tags = ["money"]                     # optional
system = "..."                       # optional system message
prompt = '''
The question as the user would type it.
'''
reference = '''A correct reply, in the expected format.'''
wrong = ['''A plausible but wrong reply.''']   # optional list, each must FAIL

[task.check]
type = "number"
answer = 31.5
tol = 0.01
```

Use `'''literal strings'''` for anything with backslashes or code.

## Check types

| type | fields | passes when |
|---|---|---|
| `number` | `answer`, `tol` (abs, default 0.01), `rel_tol` | the `ANSWER:` line holds the number (FR/EN formats accepted: `1 234,50`, `1,234.50`). The ANSWER instruction is appended automatically. |
| `choice` | `answer = "B"` | `ANSWER: B`. Put the options in the prompt (A–E). Appended instruction too. |
| `text` | `accept = [...]`, `mode = "exact" \| "contains"` | the `ANSWER:` line (normalized: case, accents, punctuation) equals / contains one accepted value |
| `regex` | `all = [...]`, `none = [...]`, `any = [...]` | every `all` pattern found, no `none` pattern, at least one `any` (case-insensitive) |
| `json` | `expect = {...}` | the JSON in the reply matches `expect` (extra keys allowed). Strings normalized; numbers ±0.011; lists are order-insensitive. Special values: `{"$any" = [...]}`, `{"$approx" = 12.5, "tol" = 0.1}`, `{"$regex" = "..."}`, `{"$ordered" = [...]}`, and `{"$null" = true}` (must be null, empty or missing — TOML has no null) |
| `python` | `tests = '''...'''`, `timeout` | the last Python code block + the tests (plain `assert`s, appended in the same file) run with exit code 0. Standard library only. No network, no files outside the temp dir, no `zoneinfo` (missing on Windows). |
| `sql` | `setup = '''CREATE…; INSERT…'''`, `reference = '''SELECT…'''`, `ordered` | the SQL code block run on SQLite returns the same rows as the reference query (floats rounded to 2 decimals) |
| `constraints` | `rules = [ {kind=…}, … ]` | every rule holds. Kinds: `word_count {min,max}`, `char_count {min,max}`, `contains {all}`, `not_contains {any}` (whole words), `bullets {exact\|min\|max}` (`-`,`*`,`•`), `numbered {…}`, `paragraphs {…}`, `lines {…}`, `sentences {…}`, `starts_with {text}`, `ends_with {text}`, `lowercase`, `uppercase`, `no_char {char}`, `language {lang}`, `regex {pattern,min,max}`, `json {required_keys}`, `no_markdown` |
| `summary` | `facts = [["regex", "alt regex"], …]`, `forbidden = [...]`, `max_words`, `numbers_from_source` (default true), `allowed_numbers`, `rules` | every fact present (any alternative), nothing forbidden, **no number that is not in the source text** (small integers 1–10 tolerated), length OK. The source is `source` if given, else the prompt. |
| `tools` | see below | |
| `judge` | `rubric = '''...'''` | not scored automatically: answers are exported blind for the user's agent to grade (category `writing` only) |

### Tool-use questions (`type = "tools"`)

The model gets real OpenAI-style tool definitions. Ignis plays the environment: when the model calls a tool,
it answers with the scripted result, then lets the model continue (up to `max_steps` turns).

```toml
[[task]]
id = "tools.weather-paris"
category = "tools"
title = "..."
prompt = "Do I need an umbrella in Lyon tomorrow?"
system = "Today is Tuesday 3 March 2026."

[[task.tools]]
type = "function"
[task.tools.function]
name = "get_forecast"
description = "Weather forecast for a city and a date."
[task.tools.function.parameters]
type = "object"
required = ["city", "date"]
[task.tools.function.parameters.properties.city]
type = "string"
[task.tools.function.parameters.properties.date]
type = "string"
description = "YYYY-MM-DD"

[task.check]
type = "tools"
expect = "call"                 # "call" | "no_call" (must answer directly) | "ask" (must end by asking the user)
# allowed_before_ask = ["list_files"]   # "ask" only: read-only tools the model may call before asking
calls = [ { name = "get_forecast", args = { city = "Lyon", date = "2026-03-04" } } ]  # args: subset match
ordered = false                 # true: expected calls must happen in this order
forbidden = ["delete_event"]    # tools that must never be called
max_calls = 3                   # optional
final_regex = ["umbrella|rain"] # the final answer must match all
final_none = []                 # the final answer must match none
max_steps = 6

[[task.check.results]]          # scripted tool results; first match wins
name = "get_forecast"
when = { city = "Lyon" }        # optional subset match on args
result = '{"date": "2026-03-04", "rain_mm": 6, "rain_probability": 0.8}'

[task.reference_episode]        # what an ideal model does, used by selftest
turns = [
  { calls = [ { name = "get_forecast", args = { city = "Lyon", date = "2026-03-04" } } ] },
  { content = "Yes, take an umbrella: 80% chance of rain (6 mm) in Lyon tomorrow." },
]
# wrong = [ { turns = [ { content = "I cannot check the weather." } ] } ]
```

Argument matching uses the same rules as `json` checks (case/accents ignored, `$any`, `$approx`, `$regex`).
Use `$any` when several spellings are equally right (`{"$any" = ["Lyon", "Lyon, France"]}`).
