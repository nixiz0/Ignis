"""The question bank: TOML files in ignis/tasks/. Original questions written for Ignis (not copied from
public benchmarks, so no model has trained on them). `selftest` proves every question is answerable and correctly
graded: each one carries a reference answer that must pass, and optional wrong answers that must fail."""

from __future__ import annotations

import tomllib
from pathlib import Path

from ignis import scoring

TASK_DIR = Path(__file__).parent / "tasks"

CATEGORIES = {
    "code": "Code — write or fix real functions, run against tests",
    "data": "Data & SQL — queries and data wrangling, checked by execution",
    "tools": "Tools & agents — call the right tool with the right arguments, or not at all",
    "instructions": "Following instructions — exact format and constraints",
    "extraction": "Extraction — turn messy emails, receipts, documents into clean JSON",
    "summary": "Summaries — keep the key facts, invent nothing",
    "reasoning": "Everyday reasoning — money, time, units, planning, logic",
    "knowledge": "Reliable knowledge — facts, and admitting what does not exist",
    "long_context": "Long documents — find and combine details in a long text",
    "multilingual": "Other languages — understand and answer in French, Spanish, German…",
    "writing": "Writing quality — judged blind by your agent (separate from verified scores)",
}
CHECK_TYPES = {"number", "choice", "text", "regex", "json", "python", "sql", "constraints", "summary", "tools", "judge"}

SUFFIX = {
    "number": {"en": "End your reply with a last line of the form `ANSWER: <number>` (just the number).",
               "fr": "Termine ta réponse par une dernière ligne de la forme `ANSWER: <nombre>` (juste le nombre).",
               "es": "Termina tu respuesta con una última línea de la forma `ANSWER: <número>` (solo el número).",
               "de": "Beende deine Antwort mit einer letzten Zeile der Form `ANSWER: <Zahl>` (nur die Zahl)."},
    "choice": {"en": "End your reply with a last line of the form `ANSWER: <letter>`.",
               "fr": "Termine ta réponse par une dernière ligne de la forme `ANSWER: <lettre>`.",
               "es": "Termina tu respuesta con una última línea de la forma `ANSWER: <letra>`.",
               "de": "Beende deine Antwort mit einer letzten Zeile der Form `ANSWER: <Buchstabe>`."},
    "text": {"en": "End your reply with a last line of the form `ANSWER: <your answer>`.",
             "fr": "Termine ta réponse par une dernière ligne de la forme `ANSWER: <ta réponse>`.",
             "es": "Termina tu respuesta con una última línea de la forma `ANSWER: <tu respuesta>`.",
             "de": "Beende deine Antwort mit einer letzten Zeile der Form `ANSWER: <deine Antwort>`."},
}


def load_all() -> list[dict]:
    tasks, seen = [], set()
    for f in sorted(TASK_DIR.glob("*.toml")):
        data = tomllib.loads(f.read_text(encoding="utf-8"))
        for t in data.get("task", []):
            t["_file"] = f.name
            if t["id"] in seen:
                raise ValueError(f"duplicate task id {t['id']} in {f.name}")
            seen.add(t["id"])
            tasks.append(t)
    return tasks


def validate(t: dict) -> list[str]:
    errs = []
    for k in ("id", "category", "title", "check"):
        if k not in t:
            errs.append(f"missing '{k}'")
    if "prompt" not in t and "messages" not in t:
        errs.append("missing 'prompt' (or 'messages')")
    if t.get("category") not in CATEGORIES:
        errs.append(f"unknown category {t.get('category')!r}")
    ct = (t.get("check") or {}).get("type")
    if ct not in CHECK_TYPES:
        errs.append(f"unknown check type {ct!r}")
    if ct == "tools" and not t.get("tools"):
        errs.append("tools check without 'tools'")
    if ct not in ("judge",) and "reference" not in t and "reference_episode" not in t:
        errs.append("no reference answer (needed by selftest)")
    if t.get("lang", "en") not in ("en", "fr", "es", "de", "it"):
        errs.append(f"unsupported lang {t.get('lang')}")
    return errs


def full_prompt(t: dict) -> str:
    p = t["prompt"].strip()
    s = SUFFIX.get(t["check"]["type"], {})
    if s and not t.get("no_suffix"):
        p += "\n\n" + s.get(t.get("lang", "en"), s["en"])
    return p


def messages(t: dict) -> list[dict]:
    msgs = []
    if t.get("system"):
        msgs.append({"role": "system", "content": t["system"].strip()})
    for m in t.get("messages", []):  # prior conversation turns, if any
        msgs.append(dict(m))
    if "prompt" in t:
        msgs.append({"role": "user", "content": full_prompt(t)})
    return msgs


def select(tier: str = "quick", categories: list[str] | None = None, ids: list[str] | None = None) -> list[dict]:
    ts = load_all()
    if ids:
        return [t for t in ts if t["id"] in ids]
    if tier == "quick":
        ts = [t for t in ts if t.get("quick")]
    if categories:
        ts = [t for t in ts if t["category"] in categories]
    return ts


def reference_episode(t: dict) -> list[dict]:
    ep = t.get("reference_episode", {}).get("turns", [])
    return [{"tool_calls": [{"name": c["name"], "args": c.get("args", {})} for c in turn.get("calls", [])],
             "content": turn.get("content", "")} for turn in ep]


def selftest(only: str | None = None) -> dict:
    report = {"ok": 0, "failed": [], "by_category": {}, "quick": 0, "total": 0}
    for t in load_all():
        if only and only not in t["id"] and only != t["_file"]:
            continue
        report["total"] += 1
        report["quick"] += bool(t.get("quick"))
        report["by_category"][t.get("category")] = report["by_category"].get(t.get("category"), 0) + 1
        errs = validate(t)
        if not errs and t["check"]["type"] != "judge":
            try:
                ref = reference_episode(t) if t["check"]["type"] == "tools" else t["reference"]
                r = scoring.score(t, ref)
                if not r["pass"]:
                    errs.append(f"reference answer FAILS its own check: {r['detail']}")
                for i, w in enumerate(t.get("wrong", [])):
                    if t["check"]["type"] == "tools":
                        w = [{"tool_calls": [{"name": c["name"], "args": c.get("args", {})}
                                             for c in turn.get("calls", [])], "content": turn.get("content", "")}
                             for turn in w["turns"]]
                    rw = scoring.score(t, w)
                    if rw["pass"]:
                        errs.append(f"wrong answer #{i + 1} PASSES the check (check too lax)")
            except Exception as e:
                errs.append(f"crash: {e!r}")
        if errs:
            report["failed"].append({"id": t.get("id"), "file": t["_file"], "errors": errs})
        else:
            report["ok"] += 1
    return report
