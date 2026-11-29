# ✦ Ignis

*Ignis aurum probat* — fire tests gold.

**Your AI agent finds the best local AI model for *your* machine and *your* needs — and proves it with measurements
on your hardware, not opinions.**

![An Ignis report: one model, thinking on vs off and two quantizations, compared per task](docs/images/report.png)
<sub>Example report built from **illustrative data** ([`docs/demo/make_demo_report.py`](docs/demo/make_demo_report.py),
a fake model), not a real result.</sub>

## What you get

- **The right model for your PC**: Ignis reads your graphics card, memory and disk, finds the newest open-weight
  models, and checks what fits **before** downloading anything, including how much text each one can read at once
  at full speed on your machine.
- **Proof, not hype**: every candidate answers 124 original questions (code, SQL, tools, extraction, summaries,
  reasoning, long documents, other languages), 3 times each and averaged, in the app you will really use:
  **llama.cpp, Ollama or LM Studio**.
- **Answers to the real questions**: is "thinking" mode worth the wait? Does a smaller quantization lose anything
  *on your tasks*? Which setting for which task? With honest 95% ranges ("no measurable difference" when that's true).
- **A clean finish**: the winner set up for daily use, everything else deleted (with your yes).
- **It remembers**: your needs, your machine, every measurement and decision are kept in `my-data/` on your
  computer. Next month, any agent picks up from there: "you tested these on Nov 28; three newer models came out,
  shall we compare?"

You talk, the agent does the work, you decide. Nothing is downloaded, installed or deleted without asking.

## Start

You need [uv](https://docs.astral.sh/uv/) (it fetches Python by itself) and a coding agent: Claude Code, Codex,
OpenCode, Cursor, Gemini CLI, Copilot…

```bash
git clone https://github.com/nixiz0/ignis && cd ignis
uv run ignis selftest          # proves the questions and their graders work on your machine
```

Then start your agent **in this folder** (`claude`, `codex`, `gemini`… or open it in Cursor). It loads its
instructions by itself ([`AGENTS.md`](AGENTS.md)). In Claude Code you can type `/ignis`; elsewhere, just say what you
want:

> *"I want a private ChatGPT on this laptop to rewrite emails and summarize PDFs."*
>
> *"Best local model for coding with tools on my RTX 4070. I have the afternoon."*
>
> *"I already use Ollama with qwen3:8b. Is there something better now? Test it."*

## How it goes

| Step | What happens | Your part |
|---|---|---|
| 1. Needs | a few questions: what for, quality or speed, which app, how much time | answer |
| 2. Machine | graphics card, memory, disk; safe speed-ups explained | say yes or no |
| 3. Research | newest models, real files on Hugging Face, fit checked remotely | — |
| 4. Proposal | 2–6 configurations with sizes and estimated time | approve |
| 5. Install | the app and the approved models | — |
| 6. Test | every configuration answers the questions; progress shown | wait |
| 7. Report | a visual report, explained in plain words | ask questions |
| 8. Keep | the winner ready to use; the rest deleted; notes saved for next time | approve the cleanup |

Count an hour or more for a first session, mostly downloads and tests running on their own: the agent measures your
machine's speed and gives you an estimate before anything long starts.

## What it measures

| Category | Examples | Graded by |
|---|---|---|
| Code | IBAN check, free calendar slots, fix a pagination bug | tests executed |
| Data & SQL | monthly revenue, customers without orders, retention | SQLite, rows compared |
| Tools & agents | choosing among close tools, chains, asking first, refusing destructive actions | scripted environment |
| Instructions | exact formats and constraints | constraint checks |
| Extraction | receipts, flight emails, invoices, payslips → JSON | field by field |
| Summaries | meeting notes, postmortems, customer emails | required facts, nothing invented |
| Reasoning | loans, unit prices, time zones, planning | exact answer |
| Knowledge | first aid, security, science — and "this does not exist" | multiple choice / honesty |
| Long documents | handbooks, leases with later amendments (~10 pages) | exact answer |
| Languages | French, Spanish, German, Italian | answer + language |
| Writing | letters, explanations | blind grading by the agent, kept apart |

**Why trust it**: the questions are original (in no public dataset, so not memorized), graded by programs (code and
SQL run, JSON compared field by field, tool calls in a scripted environment), and every question ships with a
reference answer that must pass and wrong answers that must fail (`ignis selftest`, CI on Windows, Linux, macOS).
Each question is asked 3 times by default and its score is the average, so one lucky or unlucky answer decides
nothing (the report shows how many runs each score averages). Comparisons are paired on the same questions with
95% intervals. Details: [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

**Not measured**: PDF/RAG pipelines, images, whole-project coding, documents much longer than ~10 pages. The agent
tells you when your main need falls there.

## Where it runs

| | Detection | Tested end-to-end |
|---|---|---|
| NVIDIA · Windows | ✅ (CUDA build matched to the driver) | ✅ with llama.cpp, Ollama and LM Studio |
| CPU only · Windows / Linux | ✅ | ✅ (Linux: weekly CI with a real model) |
| NVIDIA · Linux | ✅ | needs reports |
| AMD · Windows / Linux | ✅ (Vulkan, ROCm when installed) | needs reports |
| Intel GPUs | ✅ (Vulkan) | needs reports |
| Apple Silicon | ✅ (Metal, unified memory) | CI probe only — needs reports |

Ran it on a "needs reports" machine? Please open an issue with `uv run ignis probe` and what happened.

## Safety and privacy

- Models and tests run **on your machine**. Ignis only connects to Hugging Face and GitHub (official llama.cpp
  releases) to download. Your conversation with the agent goes to that agent's provider: don't paste confidential
  documents into it.
- Your notes, results and models stay in `my-data/` (models can go to another disk: `uv run ignis storage
  D:\ignis`). Git ignores that folder: none of it is ever pushed.
- Ignis deletes only files **it downloaded into its own folder**, after a dry run and your yes.
- It never changes system settings, and never stops a program it did not start.
- Model-written code runs in a temporary folder with a timeout. That is not a security sandbox: for models from
  unknown sources, use a VM or container.

## Uninstall

Ask your agent ("uninstall Ignis", or `/ignis-uninstall` in Claude Code). It lists everything Ignis put on the
machine with its size and asks what to keep: the model you liked and the llama.cpp engine (moved out of the folder,
its launcher still works), your notes and results, uv and its Python. Nothing is deleted before your yes. By hand:

```bash
uv run ignis uninstall --keep <model id>,<engine id> --move-kept-to "D:\my-models"   # dry run; add --apply
```

Then, if nothing else uses them: `uv cache clean`, `uv python uninstall <version>`, uninstall uv the way it was
installed, and delete this folder.

## Without an agent

Every step is a plain command (add `--json` for machine-readable output); `uv run ignis --help` lists them.

```bash
uv run ignis status                                   # where things stand (notes, machine, runs, report)
uv run ignis probe                                    # what's in the machine
uv run ignis fit --repo unsloth/SomeModel-GGUF        # will each file fit? (no download)
uv run ignis engine install                           # the right llama.cpp build
uv run ignis models pull unsloth/SomeModel-GGUF SomeModel-Q4_K_M.gguf
uv run ignis bench run --model somemodel-q4_k_m --think off --sampling "temp=0.7,top_p=0.8" --tier quick
uv run ignis bench run --base-url http://127.0.0.1:11434 --api-model <ollama model> --tier quick   # Ollama
uv run ignis report                                   # the HTML report
uv run ignis cleanup --keep somemodel-q4_k_m          # dry run; add --apply to delete
uv run ignis uninstall                                # everything Ignis installed; dry run, --apply to remove
```

## Contributing

New questions, hardware reports and fixes are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) and
[the question format](src/ignis/tasks/README.md). Please don't post model answers to the questions publicly: the
bank is only useful while it stays out of training data.

MIT license. Fonts in the report: Barlow Condensed and IBM Plex Mono (SIL Open Font License, `src/ignis/assets/fonts`).
