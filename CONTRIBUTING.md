# Contributing to Ignis

Thank you! The most valuable contributions are **good questions** and **results from hardware we don't have**.

## Setup

```bash
git clone <repo> ignis && cd ignis
uv run ignis selftest                          # every question proves its grader
uv run python -m unittest discover -s tests    # unit + end-to-end tests (fake model server, no GPU)
```

No runtime dependency beyond the Python standard library (≥ 3.11). Keep it that way: it is what makes Ignis run
everywhere.

## Adding questions

Read [`src/ignis/tasks/README.md`](src/ignis/tasks/README.md) first: format, check types and the rules. In short:

- **Original** (never copied from a public benchmark), **realistic**, **one checkable answer**, **self-contained**.
- Every number computed in code; every fact stable over time; fictional people and companies.
- A `reference` answer that passes **and** at least one realistic `wrong` answer that fails.
- Checks lenient on phrasing, strict on what the prompt actually asks. Never require something the prompt does not.
- About a third of each category is `quick = true`.
- `uv run ignis selftest` stays green.

Please do not publish model answers to the questions in issues or PRs: the bank is only useful while it stays out of
training data.

## Changing the grader

- Never loosen a check to make a model pass. If a check is wrong, fix it and explain why in the PR.
- Add a unit test in `tests/` for the case.
- After a grader change, `uv run ignis bench rescore` re-grades saved answers without calling a model.

## Hardware reports

Ran Ignis on an AMD GPU, an Apple Silicon Mac, a Linux server, a laptop iGPU? Open an issue with `ignis probe`,
`ignis optimize` and anything that went wrong. Detection and llama.cpp build selection get better with every report.

## Code style

Small, readable functions; standard library only; every command offers `--json`. Things a program can measure are
done by the CLI; judgment calls (which models to try, how to explain) belong in `AGENTS.md`. User data lives in
`my-data/` (git-ignored); tests use a temporary `IGNIS_HOME` instead.

## Website

`website/` is the project page (https://nixiz0.github.io/Ignis/, deployed by `.github/workflows/pages.yml` on
every push to `website/`): plain HTML, CSS and JS, no build step. English is in `index.html`, French in `main.js` under the same
`data-i18n` keys: change both. Open `website/index.html` in a browser to preview.
