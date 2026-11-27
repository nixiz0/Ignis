"""Blind grading of open-ended writing (the only part not graded by a program). Answers from every run are
shuffled and anonymized; the user's agent grades them 1-5 against each question's rubric without knowing which
model wrote what. The report shows these grades apart from the verified scores."""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from ignis import tasks
from ignis.util import home, sub


def export() -> dict:
    by_id = {t["id"]: t for t in tasks.load_all()}
    items, key = [], {}
    for f in sorted((home() / "runs").glob("*/answers.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            t = by_id.get(r["id"])
            if not t or t["check"]["type"] != "judge" or r.get("error"):
                continue
            iid = hashlib.sha256(f"{f.parent.name}|{r['id']}".encode()).hexdigest()[:10]
            key[iid] = {"run": f.parent.name, "task": r["id"]}
            items.append({"item": iid, "task": r["id"], "question": t["prompt"].strip(),
                          "rubric": t["check"]["rubric"].strip(), "answer": r["response"]})
    random.Random(42).shuffle(items)
    items.sort(key=lambda x: x["task"])  # same question together, models shuffled within it
    d = sub("judge")
    (d / "blind.json").write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    (d / "key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    template = {i["item"]: {"score": None, "note": ""} for i in items}
    (d / "scores.json").write_text(json.dumps(template, indent=2), encoding="utf-8")
    return {"items": len(items), "blind_file": str(d / "blind.json"), "scores_file": str(d / "scores.json"),
            "instructions": "Read blind.json. For each item give a score 1-5 against its rubric (5 = excellent) "
                            "and a one-line note, in scores.json. Do not open key.json. Then: ignis judge "
                            "import <scores.json>"}


def import_scores(path: Path) -> dict:
    d = sub("judge")
    key = json.loads((d / "key.json").read_text(encoding="utf-8"))
    scores = json.loads(Path(path).read_text(encoding="utf-8"))
    per_run: dict[str, dict] = {}
    for iid, s in scores.items():
        if iid not in key or not isinstance(s, dict) or s.get("score") is None:
            continue
        k = key[iid]
        per_run.setdefault(k["run"], {})[k["task"]] = {"score": float(s["score"]), "note": s.get("note", "")}
    for run, items in per_run.items():
        (home() / "runs" / run / "judge.json").write_text(json.dumps(items, indent=2, ensure_ascii=False),
                                                         encoding="utf-8")
    return {"runs_graded": len(per_run), "items": sum(len(v) for v in per_run.values())}
