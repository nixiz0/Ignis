---
description: Uninstall Ignis cleanly, keeping only what the user chooses (models, engine, notes, uv, Python)
---

Follow AGENTS.md step 9, in the user's language. Start with `uv run ignis --json status`, the Setup section of
`my-data/notes.md` and the dry run `uv run ignis --json uninstall`; then ask, in one message, what to keep (models,
llama.cpp, notes and results, Ollama / LM Studio entries, uv and its Python, the Ignis folder), with your
recommendation and the space each frees. Nothing is deleted before their clear yes. The user's own words, if any:
$ARGUMENTS
