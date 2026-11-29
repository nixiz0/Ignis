# my-data — yours, on this computer only

Everything Ignis and your agent learn about **you and your machine** is kept here, so the next session (with any
agent) starts where the last one stopped instead of from zero. Git ignores this folder: nothing in it is ever pushed.

| File | Written by | What it holds |
|---|---|---|
| `notes.md` | your agent | what is true now: your needs, your machine, your setup, the latest recommendation, what's next |
| `journal.md` | your agent | one dated entry per session: what was done, decided and measured |
| `profile.json` | Ignis | your priorities per task category, report language, models to keep |
| `probe.json` | Ignis | your hardware at the last check (and what changed since the one before) |
| `runs/` | Ignis | every test: each answer, its grade, speed, settings, logs |
| `report/` | Ignis | the visual report (`index.html`) and its data (`results.json`) |
| `state.json`, `config.json` | Ignis | engines and models installed, where big files are stored |
| `models/`, `engines/` | Ignis | the downloads, unless you chose another disk (`uv run ignis storage D:\ignis`) |

Delete this folder's contents to start over (it deletes models downloaded here too). To remove Ignis but keep some
models, ask your agent to uninstall (`uv run ignis uninstall`: dry run first, you choose what stays).
