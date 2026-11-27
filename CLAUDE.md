@AGENTS.md

The instructions for agents are in AGENTS.md (shared by every coding agent). Follow them as written.

When working on Ignis's own code instead (contributors): standard library only, keep `uv run ignis selftest`
and `uv run python -m unittest discover -s tests` green, and never weaken a question's check to make a model pass.
