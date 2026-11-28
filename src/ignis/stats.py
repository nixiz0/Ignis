"""Statistics that keep Ignis honest. Everything is deterministic (fixed seeds): same answers in, same numbers out.

- A question's score is its pass rate over repeats (0, 0.5, 1 with 2 repeats…).
- A run's score is the average of its category averages (every skill counts the same).
- Confidence intervals come from a bootstrap over questions (resampled from the whole pool, then averaged per
  category like the real score; resampling inside each category would hide most of the uncertainty with so few
  questions per category). Repeats are handled through the per-question pass rate.
- Two configurations are compared on the SAME questions (paired): the difference per question, bootstrapped the
  same way. "Significant" = the 95% interval of the difference excludes 0.
"""

from __future__ import annotations

import random
import statistics

N_BOOT = 2000


def question_scores(recs: list[dict]) -> dict[str, dict]:
    """answers (one record per attempt) -> per question: category, score (mean pass), repeats, seconds, tokens."""
    out: dict[str, dict] = {}
    for r in recs:
        if r["score"].get("needs_judge"):
            continue
        q = out.setdefault(r["id"], {"category": r["category"], "passes": [], "seconds": [], "tokens": [],
                                     "cut": 0})
        q["passes"].append(1.0 if r["score"].get("pass") else 0.0)
        if not r.get("error"):
            q["seconds"].append(r["seconds"])
            q["tokens"].append(r["tokens"])
        q["cut"] += bool(r.get("cut_off"))
    for q in out.values():
        q["score"] = sum(q["passes"]) / len(q["passes"])
        q["n"] = len(q["passes"])
        q["seconds"] = statistics.mean(q["seconds"]) if q["seconds"] else None
        q["tokens"] = statistics.mean(q["tokens"]) if q["tokens"] else None
        del q["passes"]
    return out


def _by_cat(values: dict[str, float], cats: dict[str, str]) -> dict[str, list[float]]:
    g: dict[str, list[float]] = {}
    for qid, v in values.items():
        g.setdefault(cats[qid], []).append(v)
    return g


def macro(values: dict[str, float], cats: dict[str, str]) -> float | None:
    g = _by_cat(values, cats)
    return statistics.mean(statistics.mean(v) for v in g.values()) if g else None


def _boot(groups: dict[str, list[float]], seed: int) -> list[float]:
    """Resample questions from the whole pool (not inside each category: with 1-3 questions per category that would
    hide most of the uncertainty), then average per category and across categories, like the real score."""
    rng = random.Random(seed)
    pool = [(k, x) for k in sorted(groups) for x in groups[k]]
    n = len(pool)
    sims = []
    for _ in range(N_BOOT):
        acc: dict[str, list[float]] = {}
        for _ in range(n):
            k, x = pool[rng.randrange(n)]
            acc.setdefault(k, []).append(x)
        sims.append(sum(sum(v) / len(v) for v in acc.values()) / len(acc))
    sims.sort()
    return sims


def score_ci(qs: dict[str, dict], seed: int = 7) -> tuple[float, float]:
    vals = {k: q["score"] for k, q in qs.items()}
    g = _by_cat(vals, {k: q["category"] for k, q in qs.items()})
    if not g:
        return (0.0, 1.0)
    sims = _boot(g, seed)
    return (sims[int(0.025 * N_BOOT)], sims[int(0.975 * N_BOOT) - 1])


def paired(qa: dict[str, dict], qb: dict[str, dict], category: str | None = None, seed: int = 11) -> dict | None:
    """Difference A − B on the questions both answered (optionally one category). Returns the mean difference
    (macro over categories), its 95% interval, a two-sided bootstrap p-value and the number of questions."""
    shared = [k for k in qa if k in qb and (category is None or qa[k]["category"] == category)]
    if not shared:
        return None
    diff = {k: qa[k]["score"] - qb[k]["score"] for k in shared}
    cats = {k: qa[k]["category"] for k in shared}
    g = _by_cat(diff, cats)
    delta = statistics.mean(statistics.mean(v) for v in g.values())
    if all(x == 0 for v in g.values() for x in v):
        return {"delta": 0.0, "ci": [0.0, 0.0], "p": 1.0, "n": len(shared), "significant": False}
    sims = _boot(g, seed)
    lo, hi = sims[int(0.025 * N_BOOT)], sims[int(0.975 * N_BOOT) - 1]
    below = sum(s <= 0 for s in sims) / N_BOOT
    above = sum(s >= 0 for s in sims) / N_BOOT
    p = min(1.0, 2 * min(below, above))
    return {"delta": round(delta, 3), "ci": [round(lo, 3), round(hi, 3)], "p": round(p, 3), "n": len(shared),
            "significant": lo > 0 or hi < 0}
