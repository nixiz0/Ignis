"""What actually matters on this machine: quantization and reasoning effects, measured on the same questions.

Runs of the same base model are grouped into a family. Two runs that differ on ONE axis only (the quantization, or
the reasoning setting: thinking on/off, effort, budget) are compared question by question (paired), overall and per
category, with speed, time and size ratios. A routing table then gives, for each category, the fastest configuration
that is not measurably worse than the best one. Deterministic: same runs in, same conclusions out."""

from __future__ import annotations

import json

from ignis import stats
from ignis.util import home

QUANT_BITS = [("F32", 32), ("BF16", 16), ("F16", 16), ("Q8", 8.5), ("Q6", 6.6), ("Q5", 5.5), ("MXFP4", 4.25),
              ("IQ4", 4.3), ("Q4", 4.5), ("IQ3", 3.4), ("Q3", 3.5), ("IQ2", 2.5), ("Q2", 2.6), ("IQ1", 1.8),
              ("TQ", 1.7)]


def quant_bits(q: str | None) -> float | None:
    if not q:
        return None
    u = q.upper().replace("UD-", "")
    for prefix, bits in QUANT_BITS:
        if u.startswith(prefix):
            return bits
    return None


def load(tier: str | None = None) -> list[dict]:
    runs = []
    for f in sorted((home() / "runs").glob("*/summary.json")):
        s = json.loads(f.read_text(encoding="utf-8"))
        if s.get("tier") == "custom" or (tier and s.get("tier") != tier) or s.get("score") is None:
            continue
        recs = {}
        af = f.with_name("answers.jsonl")
        for line in af.read_text(encoding="utf-8").splitlines() if af.exists() else []:
            if line.strip():
                r = json.loads(line)
                recs[(r["id"], r.get("rep", 0))] = r
        s["qs"] = stats.question_scores(list(recs.values()))
        runs.append(s)
    return runs


def family(run: dict) -> str:
    f = (run.get("model") or {}).get("facts") or {}
    if f.get("name"):
        return f"{f['name']}" + (f" ({f['size_label']})" if f.get("size_label") and f["size_label"] not in f["name"]
                                 else "")
    return (run.get("model") or {}).get("id") or run["name"]


def reasoning(run: dict) -> str:
    c = run.get("config") or {}
    parts = [f"think {c.get('think', 'auto')}"]
    if c.get("effort"):
        parts.append(f"effort {c['effort']}")
    if c.get("reasoning_budget") is not None:
        parts.append(f"budget {c['reasoning_budget']}")
    return ", ".join(parts)


def variant(run: dict) -> dict:
    m = run.get("model") or {}
    return {"quant": m.get("quant"), "bits": quant_bits(m.get("quant")), "reasoning": reasoning(run),
            "size_gib": round(m["size_bytes"] / 2**30, 2) if m.get("size_bytes") else None}


def _speed(run):
    return (run.get("speed") or {}).get("gen_tok_s")


def _ratio(a, b):
    return round(a / b, 2) if a and b else None


def compare_pair(a: dict, b: dict) -> dict:
    """A vs B on shared questions: overall and per category, plus cost ratios."""
    overall = stats.paired(a["qs"], b["qs"])
    cats = sorted({q["category"] for q in a["qs"].values()} & {q["category"] for q in b["qs"].values()})
    per_cat = {c: stats.paired(a["qs"], b["qs"], category=c) for c in cats}
    return {
        "a": a["name"], "b": b["name"], "overall": overall, "categories": per_cat,
        "speed_ratio": _ratio(_speed(a), _speed(b)),
        "time_ratio": _ratio(a.get("median_s_per_question"), b.get("median_s_per_question")),
        "tokens_ratio": _ratio(a.get("mean_tokens_per_question"), b.get("mean_tokens_per_question")),
        "size_ratio": _ratio((a.get("model") or {}).get("size_bytes"), (b.get("model") or {}).get("size_bytes")),
        "cut_off": [a.get("cut_off"), b.get("cut_off")],
    }


def families(runs: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for r in runs:
        groups.setdefault(family(r), []).append(r)
    out = []
    for fam, rs in sorted(groups.items()):
        if len(rs) < 2:
            continue
        rs = sorted(rs, key=lambda r: -r["score"])
        best = rs[0]
        rows = []
        for r in rs:
            v = variant(r)
            rows.append({"run": r["name"], "label": r.get("label") or r["name"], **v, "score": r["score"],
                         "ci95": r["ci95"], "speed": _speed(r), "median_s": r.get("median_s_per_question"),
                         "tokens": r.get("mean_tokens_per_question"), "cut_off": r.get("cut_off"),
                         "vs_best": None if r is best else stats.paired(r["qs"], best["qs"]),
                         "categories": {k: c.get("rate") for k, c in r["categories"].items() if c.get("total")}})
        findings = []
        for i, a in enumerate(rs):
            for b in rs[i + 1:]:
                va, vb = variant(a), variant(b)
                same_q, same_r = va["quant"] == vb["quant"], va["reasoning"] == vb["reasoning"]
                if same_q == same_r:  # identical, or two axes changed at once: not a clean comparison
                    continue
                axis = "reasoning" if same_q else "quant"
                # orient: quant -> bigger quant first; reasoning -> more reasoning first (slower per question)
                if axis == "quant":
                    # bigger file first; runs served by Ollama / LM Studio have no size: use the quant's bits
                    key = lambda v: (v["size_gib"] or 0, v["bits"] or 0)
                    hi, lo = (a, b) if key(va) >= key(vb) else (b, a)
                else:
                    hi, lo = (a, b) if (a.get("median_s_per_question") or 0) >= (b.get("median_s_per_question")
                                                                                  or 0) else (b, a)
                findings.append({"axis": axis, "more": hi["name"], "less": lo["name"],
                                 "more_variant": variant(hi), "less_variant": variant(lo),
                                 **compare_pair(hi, lo)})
        out.append({"family": fam, "best": best["name"], "rows": rows, "findings": findings})
    return out


def routing(runs: list[dict]) -> dict[str, dict]:
    """Per category: the best configuration, and the fastest one that is not measurably worse than it."""
    cats = sorted({c for r in runs for c, v in r["categories"].items() if v.get("total")})
    out = {}
    for c in cats:
        cand = [r for r in runs if (r["categories"].get(c) or {}).get("total")]
        if len(cand) < 2:
            continue
        best = max(cand, key=lambda r: (r["categories"][c]["rate"], -(r["categories"][c].get("median_s") or 1e9)))
        ok = []
        for r in cand:
            if r is best:
                ok.append(r)
                continue
            d = stats.paired(r["qs"], best["qs"], category=c)
            if d and not (d["significant"] and d["delta"] < 0):
                ok.append(r)
        fastest = min(ok, key=lambda r: r["categories"][c].get("median_s") or 1e9)
        n = best["categories"][c]["total"]
        out[c] = {"best": best["name"], "best_rate": best["categories"][c]["rate"],
                  "best_median_s": best["categories"][c].get("median_s"),
                  "pick": fastest["name"], "pick_rate": fastest["categories"][c]["rate"],
                  "pick_median_s": fastest["categories"][c].get("median_s"), "questions": n,
                  "equivalent": [r["name"] for r in ok]}
    return out


def analyse(tier: str | None = None) -> dict:
    runs = load(tier)
    if tier is None:  # same choice as the report: full when 2+ complete full runs exist, else quick
        done = lambda t: sum(r["tier"] == t and r.get("complete") for r in runs)
        tier = "full" if done("full") >= 2 else "quick" if any(r["tier"] == "quick" for r in runs) else \
            next((r["tier"] for r in runs), None)
        runs = [r for r in runs if r["tier"] == tier]
    return {"tier": tier, "runs": len(runs), "families": families(runs), "routing": routing(runs),
            "note": "delta = A minus B in pass rate (0.10 = 10 points), paired on the same questions; "
                    "significant = the 95% interval excludes 0. Few questions per category = wide intervals: "
                    "'not measurable' means no difference could be shown, not that there is none."}
