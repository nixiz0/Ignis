"""The report: one self-contained HTML page built deterministically from my-data/runs/*/ (same runs in, same
page out). No LLM writes any number here; the agent explains the page afterwards."""

from __future__ import annotations

import html
import json
import shutil
import math
import webbrowser
from datetime import datetime
from pathlib import Path

from ignis import __version__, compare, stats
from ignis.fit import max_context
from ignis.tasks import CATEGORIES, load_all
from ignis.util import home, load_state, sub

T = {
    "en": {
        "title": "Ignis — trial by fire", "machine": "Machine", "date": "Built",
        "recs": "Recommendations", "best": "Best overall", "yours": "Best for your use",
        "fast": "Fastest good model", "light": "Lightest good model", "board": "Leaderboard",
        "tier_full": "Full test", "tier_quick": "Quick test", "tier_custom": "Targeted tests (hand-picked questions, not comparable)", "model": "Model", "score": "Score",
        "ci": "95% range", "passed": "Passed", "speed": "Speed", "per_q": "Time / question", "vram": "VRAM peak",
        "size": "File size", "cut": "Cut off", "energy": "GPU energy", "think": "thinking",
        "cats": "By category", "matrix": "Question by question", "chart": "Quality vs speed",
        "chart_sub": "Each dot is a configuration. Highlighted: nothing else is both better and faster.",
        "writing": "Writing (graded blind by your agent, 1–5)", "method": "How to read this",
        "tied": "statistically tied with", "sig": "clearly ahead of", "incomplete": "incomplete run",
        "none": "No finished run yet.", "tok_s": "tok/s", "s": "s", "gib": "GiB", "wh": "Wh",
        "weights": "your priorities", "within": "not measurably worse than the best",
        "theme": "Theme", "table": "Show as table", "version": "questions version",
        "matters": "What actually matters on this machine", "matters_sub": "Same model, one setting changed at a "
        "time, compared on the same questions. Points = difference in pass rate; the range is the 95% interval.",
        "variant": "Variant", "vs_best": "vs best", "tok_q": "Tokens / question", "ax_quant": "Quantization",
        "ax_reason": "Reasoning", "measurable": "measurable difference", "not_measurable": "no measurable difference",
        "faster": "faster", "slower": "slower", "smaller": "smaller", "more_time": "more time per question",
        "more_tok": "more tokens", "hit": "Affected", "helps": "Helps", "hurts": "Hurts", "flat": "No measurable effect",
        "with_n": "questions", "routing": "Which configuration for which task",
        "routing_sub": "For each task: the fastest configuration that is not measurably worse than the best one.",
        "task": "Task", "pick": "Recommended", "best_cfg": "Best score", "same": "same", "pts": "pts",
        "unsure": "to confirm", "unsure_tip": "Lower score than the best, but too few questions to show the gap is "
        "real. Run the full tier or more runs (--repeat 5) to settle it.",
        "few": "Few questions: run the full tier and/or more runs (--repeat 5) to narrow the ranges.",
        "max_ctx": "Max context in GPU", "max_ctx_tip": "Largest context that keeps the whole model in GPU memory "
        "on this machine (an estimate from the file; 0 = the model alone already spills to RAM). Tests ran at 16k.",
        "runs": "Runs", "runs_avg": "average of {n} runs per question",
        "runs_mixed": "{lo}–{hi} runs per question depending on the model: compare with care",
        "runs_one": "1 run per question: a first look, luck can still decide a question",
        "method_body": [
            "<b>Score</b> = average of the category pass rates, so every skill counts the same. "
            "Each question is graded by a program (tests run, JSON compared, constraints checked): no model grades another.",
            "<b>Runs</b>: each question is answered several times (3 by default) and its score is the average "
            "(passed 2 times out of 3 = 0.67). Answers vary randomly from one run to the next: averaging smooths "
            "out luck. <b>Passed</b> adds up these averages; in the question grid, “2/3” means passed in 2 runs of 3.",
            "<b>95% range</b>: with few questions, luck matters. If two ranges overlap a lot, the models are probably "
            "just as good. The comparison between two models uses a paired test on the same questions (McNemar): "
            "“clearly ahead” means p &lt; 0.05.",
            "<b>Speed</b> is measured at rest, one request at a time. <b>Time / question</b> includes thinking: a slower "
            "model that thinks less can answer faster.",
            "<b>Cut off</b> = answers that hit the token budget before finishing (usually endless thinking); they count as wrong.",
            "All questions were written for Ignis and are not in any public dataset, so models cannot have memorized them.",
        ],
    },
    "fr": {
        "title": "Ignis — l'épreuve du feu", "machine": "Machine", "date": "Généré le",
        "recs": "Recommandations", "best": "Meilleur au global", "yours": "Meilleur pour ton usage",
        "fast": "Le plus rapide parmi les bons", "light": "Le plus léger parmi les bons", "board": "Classement",
        "tier_full": "Test complet", "tier_quick": "Test rapide", "tier_custom": "Tests ciblés (questions choisies, non comparables)", "model": "Modèle", "score": "Score",
        "ci": "Fourchette 95 %", "passed": "Réussies", "speed": "Vitesse", "per_q": "Temps / question",
        "vram": "VRAM max", "size": "Taille", "cut": "Coupées", "energy": "Énergie GPU", "think": "réflexion",
        "cats": "Par catégorie", "matrix": "Question par question", "chart": "Qualité vs vitesse",
        "chart_sub": "Chaque point est une configuration. En couleur : aucune autre n'est à la fois meilleure et plus rapide.",
        "writing": "Rédaction (notée à l'aveugle par ton agent, 1–5)", "method": "Comment lire ce rapport",
        "tied": "à égalité statistique avec", "sig": "nettement devant", "incomplete": "série incomplète",
        "none": "Aucune série terminée pour l'instant.", "tok_s": "tok/s", "s": "s", "gib": "Go", "wh": "Wh",
        "weights": "tes priorités", "within": "pas mesurablement moins bon que le meilleur",
        "theme": "Thème", "table": "Voir en tableau", "version": "version des questions",
        "matters": "Ce qui compte vraiment sur cette machine", "matters_sub": "Même modèle, un seul réglage changé "
        "à la fois, comparé sur les mêmes questions. Points = écart de taux de réussite ; la fourchette est "
        "l'intervalle à 95 %.",
        "variant": "Variante", "vs_best": "vs meilleure", "tok_q": "Tokens / question", "ax_quant": "Quantisation",
        "ax_reason": "Réflexion", "measurable": "différence mesurable", "not_measurable": "pas de différence mesurable",
        "faster": "plus rapide", "slower": "plus lent", "smaller": "plus petit", "more_time": "de temps "
        "par question", "more_tok": "de tokens", "hit": "Touché", "helps": "Aide", "hurts": "Dégrade",
        "flat": "Sans effet mesurable", "with_n": "questions", "routing": "Quelle configuration pour quelle tâche",
        "routing_sub": "Pour chaque tâche : la configuration la plus rapide qui n'est pas mesurablement moins bonne "
        "que la meilleure.",
        "task": "Tâche", "pick": "Recommandée", "best_cfg": "Meilleur score", "same": "idem", "pts": "pts",
        "unsure": "à confirmer", "unsure_tip": "Score plus bas que le meilleur, mais trop peu de questions pour "
        "prouver que l'écart est réel. Lance le test complet ou plus de passages (--repeat 5) pour trancher.",
        "few": "Peu de questions : lance le test complet et/ou plus de passages (--repeat 5) pour resserrer les "
        "fourchettes.",
        "max_ctx": "Contexte max dans la carte", "max_ctx_tip": "Plus grand contexte qui garde tout le modèle dans "
        "la mémoire de la carte graphique sur cette machine (estimation à partir du fichier ; 0 = le modèle seul "
        "déborde déjà en RAM). Les tests ont tourné à 16k.",
        "runs": "Passages", "runs_avg": "moyenne de {n} passages par question",
        "runs_mixed": "{lo} à {hi} passages par question selon le modèle : comparer avec prudence",
        "runs_one": "1 seul passage par question : un premier aperçu, le hasard peut encore décider d'une question",
        "method_body": [
            "<b>Score</b> = moyenne des taux de réussite par catégorie : chaque compétence compte autant. "
            "Chaque question est corrigée par un programme (tests exécutés, JSON comparé, contraintes vérifiées) : "
            "aucun modèle n'en note un autre.",
            "<b>Passages</b> : chaque question est posée plusieurs fois (3 par défaut) et son score est la moyenne "
            "(réussie 2 fois sur 3 = 0,67). Les réponses varient au hasard d'un passage à l'autre : la moyenne lisse "
            "la chance. <b>Réussies</b> additionne ces moyennes ; dans la grille des questions, « 2/3 » veut dire "
            "réussie à 2 passages sur 3.",
            "<b>Fourchette 95 %</b> : avec peu de questions, la chance compte. Si deux fourchettes se chevauchent "
            "beaucoup, les modèles se valent probablement. La comparaison entre deux modèles utilise un test apparié "
            "sur les mêmes questions (McNemar) : « nettement devant » veut dire p &lt; 0,05.",
            "<b>Vitesse</b> mesurée au calme, une requête à la fois. <b>Temps / question</b> inclut la réflexion : un "
            "modèle plus lent qui réfléchit moins peut répondre plus vite.",
            "<b>Coupées</b> = réponses arrêtées par le budget de tokens avant la fin (souvent une réflexion sans fin) : "
            "comptées fausses.",
            "Toutes les questions ont été écrites pour Ignis et ne sont dans aucun jeu de données public : "
            "les modèles n'ont pas pu les apprendre par cœur.",
        ],
    },
}
CAT_FR = {"code": "Code", "data": "Données & SQL", "tools": "Outils & agents", "instructions": "Consignes",
          "extraction": "Extraction", "summary": "Résumés", "reasoning": "Raisonnement", "knowledge": "Connaissances",
          "long_context": "Longs documents", "multilingual": "Langues", "writing": "Rédaction"}
CAT_EN = {"code": "Code", "data": "Data & SQL", "tools": "Tools & agents", "instructions": "Instructions",
          "extraction": "Extraction", "summary": "Summaries", "reasoning": "Reasoning", "knowledge": "Knowledge",
          "long_context": "Long documents", "multilingual": "Languages", "writing": "Writing"}


def e(x) -> str:
    return html.escape(str(x), quote=True)


def profile() -> dict:
    f = home() / "profile.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def load_runs() -> list[dict]:
    runs = []
    for f in sorted((home() / "runs").glob("*/summary.json")):
        s = json.loads(f.read_text(encoding="utf-8"))
        last = {}
        af = f.with_name("answers.jsonl")
        if af.exists():
            for line in af.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    last[(r["id"], r.get("rep", 0))] = r
        recs = list(last.values())
        s["qs"] = stats.question_scores(recs)
        s["answers"] = {}
        for r in recs:  # per question: pass fraction over repeats, last grader detail
            q = s["qs"].get(r["id"])
            if q:
                s["answers"][r["id"]] = {"pass": q["score"], "n": q["n"], "detail": r["score"].get("detail"),
                                         "s": round(q["seconds"] or 0, 1), "tok": round(q["tokens"] or 0),
                                         "cut": q["cut"]}
        jf = f.with_name("judge.json")
        s["judge"] = json.loads(jf.read_text(encoding="utf-8")) if jf.exists() else {}
        runs.append(s)
    return runs


def not_worse(r: dict, best: dict) -> bool:
    """True when r is not measurably worse than best (paired test on the same questions)."""
    if r is best:
        return True
    d = stats.paired(r["qs"], best["qs"])
    return bool(d) and not (d["significant"] and d["delta"] < 0)


def weighted(run: dict, weights: dict) -> float | None:
    num = den = 0.0
    for c, v in run["categories"].items():
        if v.get("total") and weights.get(c, 1) > 0:
            w = float(weights.get(c, 1))
            num += w * v["rate"]
            den += w
    return round(num / den, 3) if den else None


def label(run: dict, t: dict) -> str:
    if run.get("label") and run["label"] != run["name"]:
        return run["label"]
    m = run.get("model", {})
    think = run.get("config", {}).get("think", "auto")
    q = m.get("quant") or ""
    return f"{m.get('id', run['name'])}{' · ' + q if q and q.lower() not in m.get('id', '').lower() else ''}" + \
        (f" · {t['think']} {think}" if think != "auto" else "")


# ------------------------------------------------------------------ build ----

def recommendations(runs: list[dict], t: dict, prof: dict) -> list[dict]:
    done = [r for r in runs if r["complete"] and r["score"] is not None]
    if not done:
        return []
    out = []
    best = max(done, key=lambda r: (r["score"], (r.get("speed") or {}).get("gen_tok_s") or 0))
    others = sorted((r for r in done if r is not best), key=lambda r: -r["score"])
    rel = []
    for o in others[:3]:
        d = stats.paired(best["qs"], o["qs"])
        if d:
            rel.append(f"{t['sig'] if d['significant'] else t['tied']} {e(label(o, t))} "
                       f"({d['delta'] * 100:+.0f} pts, {t['ci']} {d['ci'][0] * 100:+.0f}/{d['ci'][1] * 100:+.0f})")
    out.append({"title": t["best"], "run": best, "why": f"{best['score']:.0%}" + (" · " + "; ".join(rel) if rel else "")})
    yours = max(done, key=lambda r: weighted(r, prof["weights"]) or 0) if prof.get("weights") else None
    if yours is not None and yours is not best:
        w = ", ".join(f"{(CAT_FR if t is T['fr'] else CAT_EN).get(k, k)}×{v}" for k, v in prof["weights"].items())
        out.append({"title": t["yours"], "run": yours,
                    "why": f"{weighted(yours, prof['weights']):.0%} ({t['weights']}: {e(w)})"})
    good = [r for r in done if not_worse(r, best)]
    fast = max(good, key=lambda r: (r.get("speed") or {}).get("gen_tok_s") or 0)
    if fast is not best:
        out.append({"title": t["fast"], "run": fast,
                    "why": f"{(fast.get('speed') or {}).get('gen_tok_s')} {t['tok_s']} · {fast['score']:.0%} "
                           f"({t['within']})"})
    light = min(good, key=lambda r: (r.get("model") or {}).get("size_bytes") or 1e18)
    if light is not best and light is not fast and (light.get("model") or {}).get("size_bytes"):
        out.append({"title": t["light"], "run": light,
                    "why": f"{light['model']['size_bytes'] / 2**30:.1f} {t['gib']} · {light['score']:.0%} ({t['within']})"})
    return out


def scatter_svg(runs: list[dict], t: dict) -> str:
    pts = [(r, (r.get("speed") or {}).get("gen_tok_s"), r["score"]) for r in runs
           if r["score"] is not None and (r.get("speed") or {}).get("gen_tok_s")]
    if len(pts) < 2:
        return ""
    W, H, L, R, TOP, B = 720, 340, 52, 20, 16, 40
    xmax = max(p[1] for p in pts) * 1.1
    ymin = max(0.0, math.floor(min(p[2] for p in pts) * 10) / 10 - 0.1)
    ymax = min(1.0, math.ceil(max(p[2] for p in pts) * 10) / 10 + 0.05)

    def X(v):
        return L + (W - L - R) * v / xmax

    def Y(v):
        return TOP + (H - TOP - B) * (1 - (v - ymin) / (ymax - ymin))

    front = [p for p in pts if not any(q[1] >= p[1] and q[2] >= p[2] and (q[1] > p[1] or q[2] > p[2]) for q in pts)]
    g = []
    step = 0.1
    v = ymin
    while v <= ymax + 1e-9:
        g.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="grid"/>'
                 f'<text x="{L - 8}" y="{Y(v) + 4:.1f}" class="tick" text-anchor="end">{v:.0%}</text>')
        v += step
    xs = 10 if xmax > 40 else 5
    xv = 0
    while xv <= xmax:
        g.append(f'<text x="{X(xv):.1f}" y="{H - B + 18}" class="tick" text-anchor="middle">{xv:g}</text>')
        xv += xs
    g.append(f'<text x="{(L + W - R) / 2}" y="{H - 4}" class="tick" text-anchor="middle">{t["speed"]} ({t["tok_s"]})</text>')
    fs = sorted(front, key=lambda p: p[1])
    if len(fs) > 1:
        d = " ".join(f"{'M' if i == 0 else 'L'}{X(p[1]):.1f},{Y(p[2]):.1f}" for i, p in enumerate(fs))
        g.append(f'<path d="{d}" class="front"/>')
    for r, sp, sc in sorted(pts, key=lambda p: p in front):
        on = (r, sp, sc) in front
        tip = f"{label(r, t)} — {sc:.0%}, {sp} {t['tok_s']}, {r.get('median_s_per_question')} {t['s']}/question"
        g.append(f'<g class="pt{" on" if on else ""}"><title>{e(tip)}</title>'
                 f'<circle cx="{X(sp):.1f}" cy="{Y(sc):.1f}" r="12" class="hit"/>'
                 f'<circle cx="{X(sp):.1f}" cy="{Y(sc):.1f}" r="5" class="dot"/></g>')
        if on:
            anchor = "end" if X(sp) > W - 160 else "start"
            dx = -10 if anchor == "end" else 10
            ly = Y(sc) - 9 if Y(sc) - 9 > TOP + 12 else Y(sc) + 18
            g.append(f'<text x="{X(sp) + dx:.1f}" y="{ly:.1f}" class="lbl" text-anchor="{anchor}">'
                     f'{e(label(r, t)[:42])}</text>')
    return (f'<div class="chart-wrap"><div class="in"><svg viewBox="0 0 {W} {H}" class="chart" role="img" '
            f'aria-label="{e(t["chart"])}">{"".join(g)}</svg></div></div>')


def heat_cell(rate) -> str:
    if rate is None:
        return '<td class="na">—</td>'
    # surface_hi -> a deep cyan: the cyan structures the data without shouting (Blueprint Tech Noir)
    a, b = (0x14, 0x20, 0x32), (0x00, 0x8C, 0x9A)
    k = 0.08 + 0.92 * max(0.0, min(1.0, rate)) ** 1.3
    c = "#%02x%02x%02x" % tuple(round(x + (y - x) * k) for x, y in zip(a, b))
    ink = "#F3F6FA"
    return f'<td class="heat" style="background:{c};color:{ink}">{rate:.0%}</td>'


def gpu_max_ctx(run: dict) -> int | None:
    """Largest context that keeps this run's model entirely in GPU memory on the machine it ran on (estimate)."""
    m = run.get("model") or {}
    budget = (run.get("hardware") or {}).get("budget") or {}
    facts = m.get("facts") or {}
    if not (m.get("size_bytes") and facts.get("kv_bytes_per_token") and budget.get("gpu_memory_gib")):
        return None
    return max_context(m["size_bytes"], facts, budget, run.get("config", {}).get("parallel") or 1)["fits_gpu"]


def board(runs: list[dict], t: dict, cats: list[str], catname: dict) -> str:
    rows = []
    for i, r in enumerate(sorted(runs, key=lambda r: -(r["score"] or 0)), 1):
        lo, hi = r["ci95"]
        sp = (r.get("speed") or {}).get("gen_tok_s")
        size = (r.get("model") or {}).get("size_bytes")
        ci = (f'<div class="ci" title="{lo:.0%} – {hi:.0%}"><span class="rng" style="left:{lo * 100:.0f}%;'
              f'width:{(hi - lo) * 100:.0f}%"></span><span class="pt" style="left:{r["score"] * 100:.0f}%">'
              f'</span></div>') if r.get("score") is not None else ""
        warn = "" if r["complete"] else f' <span class="tag">{t["incomplete"]}</span>'
        vram = r.get("vram_peak_mib")
        energy = r.get("gpu_energy_wh")
        mq = r.get("median_s_per_question")
        mc = gpu_max_ctx(r)

        def num(v, shown):
            return f'<td class="num" data-v="{v or 0}">{shown if v else "—"}</td>'

        rows.append(
            f'<tr><td class="num">{i}</td><td class="model">{e(label(r, t))}{warn}</td>'
            f'<td class="num strong" data-v="{r["score"] or 0}">{(r["score"] or 0):.0%}</td><td>{ci}</td>'
            f'<td class="num">{r["passed"]:g}/{r["total"]}</td>'
            f'<td class="num" data-v="{r.get("repeats") or 0}">×{r.get("repeats") or "?"}</td>'
            + num(sp, sp) + num(mq, mq)
            + num(vram, f"{(vram or 0) / 1024:.1f}") + num(size, f"{(size or 0) / 2**30:.1f}")
            + (f'<td class="num" data-v="{mc}">{mc // 1024}k</td>' if mc is not None else '<td class="na">—</td>')
            + f'<td class="num">{r["cut_off"]}</td>' + num(energy, energy) + "</tr>")
    head = (f'<tr><th>#</th><th>{t["model"]}</th><th class="sort">{t["score"]}</th><th>{t["ci"]}</th>'
            f'<th>{t["passed"]}</th><th class="sort">{t["runs"]}</th>'
            f'<th class="sort">{t["speed"]}<small>{t["tok_s"]}</small></th>'
            f'<th class="sort">{t["per_q"]}<small>{t["s"]}</small></th><th class="sort">{t["vram"]}<small>{t["gib"]}</small></th>'
            f'<th class="sort">{t["size"]}<small>{t["gib"]}</small></th>'
            f'<th class="sort" title="{e(t["max_ctx_tip"])}">{t["max_ctx"]}<small>tokens</small></th><th>{t["cut"]}</th>'
            f'<th>{t["energy"]}<small>{t["wh"]}</small></th></tr>')
    table = f'<div class="scroll"><table class="board">{head}{"".join(rows)}</table></div>'
    # category heatmap
    hrows = []
    for r in sorted(runs, key=lambda r: -(r["score"] or 0)):
        cells = "".join(heat_cell((r["categories"].get(c) or {}).get("rate")) for c in cats)
        hrows.append(f'<tr><td class="model">{e(label(r, t))}</td>{cells}</tr>')
    hh = "".join(f'<th title="{e(CATEGORIES.get(c, ""))}">{e(catname.get(c, c))}</th>' for c in cats)
    heat = (f'<h3>{t["cats"]}</h3><div class="scroll"><table class="heatmap"><tr><th></th>{hh}</tr>'
            f'{"".join(hrows)}</table></div>')
    return table + heat


def matrix(runs: list[dict], t: dict, tasks_by_id: dict) -> str:
    ids = sorted({k for r in runs for k in r["answers"]}, key=lambda k: (tasks_by_id.get(k, {}).get("category", ""), k))
    ids = [k for k in ids if tasks_by_id.get(k, {}).get("check", {}).get("type") != "judge"]
    rs = sorted(runs, key=lambda r: -(r["score"] or 0))
    head = "".join(f'<th class="rot"><div>{e(label(r, t)[:28])}</div></th>' for r in rs)
    rows = []
    for k in ids:
        tk = tasks_by_id.get(k, {})
        cells = []
        for r in rs:
            a = r["answers"].get(k)
            if not a:
                cells.append('<td class="na">·</td>')
            else:
                if a["pass"] >= 1:
                    cls, mark = "ok", "✓"
                elif a["pass"] <= 0:
                    cls, mark = "ko", "✗"
                else:
                    cls, mark = "mid", f"{round(a['pass'] * a['n'])}/{a['n']}"
                tip = f"{a['detail'] or ''} — {a['s']}s, {a['tok']} tok" + (" — CUT OFF" if a.get("cut") else "")
                cells.append(f'<td class="{cls}" title="{e(tip)}">{mark}</td>')
        rows.append(f'<tr><td class="qid" title="{e(tk.get("title", ""))}">{e(k)}</td>{"".join(cells)}</tr>')
    return (f'<details><summary>{t["matrix"]} ({len(ids)})</summary><div class="scroll">'
            f'<table class="matrix"><tr><th></th>{head}</tr>{"".join(rows)}</table></div></details>')


def writing(runs: list[dict], t: dict) -> str:
    graded = [r for r in runs if r.get("judge")]
    if not graded:
        return ""
    rows = "".join(f'<tr><td class="model">{e(label(r, t))}</td><td class="num">'
                   f'{sum(v["score"] for v in r["judge"].values()) / len(r["judge"]):.1f} / 5</td>'
                   f'<td class="num">{len(r["judge"])}</td></tr>' for r in graded)
    return f'<section><h2>{t["writing"]}</h2><table class="board">{rows}</table></section>'


def _pts(d: dict | None, t: dict) -> str:
    if not d:
        return "—"
    def pt(x):  # + 0.0 turns -0.0 into 0.0 (no "-0 pts")
        return f"{round(x * 100) + 0.0:+.0f}"
    return (f"{pt(d['delta'])} {t['pts']} <span class=\"rng\">[{pt(d['ci'][0])} ; "
            f"{pt(d['ci'][1])}]</span>")


def _times(x: float | None) -> str:
    return f"{x:.1f}×" if x else "?"


def _flip(d: dict) -> dict:
    return dict(d, delta=-d["delta"], ci=[-d["ci"][1], -d["ci"][0]])


def finding_html(f: dict, t: dict, catname: dict) -> str:
    """One measured comparison in plain words. Quantization: effect of going to the SMALLER quant.
    Reasoning: effect of reasoning MORE."""
    o = f["overall"]
    if not o:
        return ""
    quant = f["axis"] == "quant"
    delta = _flip(o) if quant else o
    verdict = t["measurable"] if o["significant"] else t["not_measurable"]
    cost = []
    if quant:
        head = (f"<b>{e(t['ax_quant'])}</b> : {e(f['more_variant']['quant'])} → {e(f['less_variant']['quant'])} "
                f"<small>({e(f['more_variant']['reasoning'])})</small>")
        if f["speed_ratio"]:
            cost.append(f"{_times(1 / f['speed_ratio'])} {t['faster'] if f['speed_ratio'] < 1 else t['slower']}")
        if f["size_ratio"]:
            cost.append(f"{(1 - 1 / f['size_ratio']) * 100:.0f} % {t['smaller']}")
    else:
        head = (f"<b>{e(t['ax_reason'])}</b> : {e(f['more_variant']['reasoning'])} vs "
                f"{e(f['less_variant']['reasoning'])} <small>({e(f['more_variant']['quant'] or '')})</small>")
        if f["time_ratio"]:
            cost.append(f"{_times(f['time_ratio'])} {t['more_time']}")
        if f["tokens_ratio"]:
            cost.append(f"{_times(f['tokens_ratio'])} {t['more_tok']}")
    groups = {"helps": [], "hurts": [], "flat": []}
    for c, d in f["categories"].items():
        if not d:
            continue
        dd = _flip(d) if quant else d
        key = "flat" if not dd["significant"] else "helps" if dd["delta"] > 0 else "hurts"
        groups[key].append(f"<i>{e(catname.get(c, c))} {_pts(dd, t)}</i>")
    rows = "".join(f"<div class=\"cats {k}\"><span>{t['hit'] if quant and k == 'hurts' else t[k]}</span> "
                   f"{''.join(v)}</div>" for k, v in groups.items() if v)
    return (f"<div class=\"finding {'sig' if o['significant'] else 'flat'}\"><div class=\"in\"><div class=\"fh\">{head}</div>"
            f"<div class=\"fv\">{_pts(delta, t)} → <b>{verdict}</b> <small>({o['n']} {t['with_n']})</small>"
            f"{' · ' + ' · '.join(cost) if cost else ''}</div>{rows}</div></div>")


def matters(analysis: dict, runs_by_name: dict, t: dict, catname: dict) -> str:
    fams = analysis["families"]
    if not fams and not analysis["routing"]:
        return ""
    labels = {n: label(r, t) for n, r in runs_by_name.items()}
    order = list(CATEGORIES)
    parts = [f'<section><h2>{t["matters"]}</h2><p class="sub">{t["matters_sub"]}</p>']
    for fam in fams:
        cats = sorted({c for r in fam["rows"] for c in r["categories"]}, key=lambda c: order.index(c))
        head = (f'<tr><th>{t["variant"]}</th><th>{t["size"]}<small>{t["gib"]}</small></th>'
                f'<th>{t["speed"]}<small>{t["tok_s"]}</small></th><th>{t["per_q"]}<small>{t["s"]}</small></th>'
                f'<th>{t["tok_q"]}</th><th>{t["score"]}</th><th>{t["vs_best"]}</th>'
                + "".join(f"<th>{e(catname.get(c, c))}</th>" for c in cats) + "</tr>")
        body = ""
        for r in fam["rows"]:
            v = f"{e(r['quant'] or '')} · {e(r['reasoning'])}"
            body += (f'<tr><td class="model">{v}</td><td class="num">{r["size_gib"] or "—"}</td>'
                     f'<td class="num">{r["speed"] or "—"}</td><td class="num">{r["median_s"] or "—"}</td>'
                     f'<td class="num">{r["tokens"] or "—"}</td><td class="num strong">{r["score"]:.0%}</td>'
                     f'<td class="num">{_pts(r["vs_best"], t) if r["vs_best"] else STAR}</td>'
                     + "".join(heat_cell(r["categories"].get(c)) for c in cats) + "</tr>")
        parts.append(f'<h3>{e(fam["family"])}</h3><div class="scroll"><table class="board heatmap">{head}{body}'
                     f'</table></div>')
        parts.append("".join(finding_html(f, t, catname) for f in fam["findings"]))
    if analysis["routing"]:
        rows = ""
        for c, r in analysis["routing"].items():
            same = r["pick"] == r["best"]
            unsure = not same and r["pick_rate"] < r["best_rate"]
            flag = f' <span class="tag" title="{e(t["unsure_tip"])}">{t["unsure"]}</span>' if unsure else ""
            rows += (f'<tr><td>{e(catname.get(c, c))} <small>({r["questions"]} {t["with_n"]})</small></td>'
                     f'<td class="model"><b>{e(labels.get(r["pick"], r["pick"]))}</b>{flag}</td>'
                     f'<td class="num">{r["pick_rate"]:.0%}</td>'
                     f'<td class="num">{r["pick_median_s"] or "—"} {t["s"]}</td>'
                     f'<td class="model">{t["same"] if same else e(labels.get(r["best"], r["best"]))}</td>'
                     f'<td class="num">{"" if same else format(r["best_rate"], ".0%")}</td>'
                     f'<td class="num">{"" if same else (str(r["best_median_s"]) + " " + t["s"])}</td></tr>')
        parts.append(f'<h3>{t["routing"]}</h3><p class="sub">{t["routing_sub"]}</p><div class="scroll">'
                     f'<table class="board"><tr><th>{t["task"]}</th><th>{t["pick"]}</th><th>{t["score"]}</th>'
                     f'<th>{t["per_q"]}</th><th>{t["best_cfg"]}</th><th>{t["score"]}</th><th>{t["per_q"]}</th></tr>'
                     f'{rows}</table></div>')
    if analysis.get("tier") == "quick":
        parts.append(f'<p class="sub">⚠ {t["few"]}</p>')
    return "".join(parts) + "</section>"


STAR = '<span class="star">✦</span>'  # the emblem's four-pointed star marks the best

CSS = """
@font-face{font-family:"Barlow Condensed";font-weight:700;src:url(fonts/BarlowCondensed-Bold.ttf) format("truetype")}
@font-face{font-family:"Barlow Condensed";font-weight:600;src:url(fonts/BarlowCondensed-SemiBold.ttf) format("truetype")}
@font-face{font-family:"IBM Plex Mono";font-weight:500;src:url(fonts/IBMPlexMono-Medium.ttf) format("truetype")}
:root{color-scheme:dark;--abyss:#0B111B;--surface:#0E1622;--hi:#142032;--grid:#18263A;--stroke:#2A4058;--edge:#3B5878;
--cyan:#00D6E8;--ice:#F3F6FA;--muted:#8A99AB;--gold:#F5B544;--cut:14px;
--display:"Barlow Condensed","Arial Narrow","Roboto Condensed",sans-serif;
--mono:"IBM Plex Mono",ui-monospace,Consolas,monospace;--body:Inter,"Segoe UI",system-ui,-apple-system,Roboto,sans-serif}
*{box-sizing:border-box}
body{margin:0;color:var(--ice);font:15px/1.55 var(--body);background-color:var(--abyss);
background-image:linear-gradient(rgba(0,214,232,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(0,214,232,.05) 1px,transparent 1px),
linear-gradient(rgba(24,38,58,.55) 1px,transparent 1px),linear-gradient(90deg,rgba(24,38,58,.55) 1px,transparent 1px);
background-size:288px 288px,288px 288px,72px 72px,72px 72px;background-attachment:fixed}
main{max-width:1200px;margin:0 auto;padding:48px 32px 72px}
/* header */
header{display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap;padding-bottom:20px;
margin-bottom:8px;border-bottom:1px solid var(--stroke);position:relative}
header::after{content:"";position:absolute;left:0;bottom:-1px;width:120px;height:2px;background:var(--cyan);
box-shadow:0 0 10px rgba(0,214,232,.55)}
.hud{font:500 11.5px/1 var(--mono);letter-spacing:.14em;text-transform:uppercase;color:var(--cyan);margin-bottom:12px}
.hud b{color:var(--gold);font-weight:500}
h1{font:700 52px/0.95 var(--display);text-transform:uppercase;letter-spacing:.01em;margin:0}
h1 span{color:var(--gold);text-shadow:0 0 18px rgba(245,181,68,.25)}
.meta{font:500 11.5px/1.6 var(--mono);color:var(--muted);text-align:right;letter-spacing:.06em}
.machine{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}
.chip{font:500 12px/1 var(--mono);color:var(--ice);background:var(--surface);border:1px solid var(--stroke);padding:7px 10px;
clip-path:polygon(6px 0,100% 0,100% calc(100% - 6px),calc(100% - 6px) 100%,0 100%,0 6px)}
/* headings: a short cyan rule above, like the channel's module titles */
h2{font:700 27px/1.1 var(--display);text-transform:uppercase;letter-spacing:.02em;margin:56px 0 14px;position:relative;
padding-top:14px}
h2::before{content:"";position:absolute;left:0;top:0;width:36px;height:2px;background:var(--cyan);
box-shadow:0 0 8px rgba(0,214,232,.5)}
h3{font:600 18px/1.2 var(--display);text-transform:uppercase;letter-spacing:.04em;color:var(--muted);margin:30px 0 10px}
.sub{color:var(--muted);font-size:13.5px;margin:-4px 0 14px;max-width:820px}
/* cut-corner panels: steel outline, light only on the top-left cut and the tab */
.card,.finding,.scroll,.chart-wrap{position:relative;padding:1px;
background:linear-gradient(135deg,var(--cyan) 0,var(--cyan) calc(var(--cut) + 1px),var(--stroke) calc(var(--cut) + 14px));
clip-path:polygon(var(--cut) 0,100% 0,100% calc(100% - var(--cut)),calc(100% - var(--cut)) 100%,0 100%,0 var(--cut))}
.card>.in,.finding>.in,.chart-wrap>.in{background:linear-gradient(var(--hi),var(--surface) 72px);height:100%;
clip-path:polygon(var(--cut) 0,100% 0,100% calc(100% - var(--cut)),calc(100% - var(--cut)) 100%,0 100%,0 var(--cut))}
.card::after,.finding::after{content:"";position:absolute;top:0;left:calc(var(--cut) + 10px);width:44px;height:3px;
background:var(--cyan);box-shadow:0 0 10px rgba(0,214,232,.6)}
.scroll{overflow-x:auto;margin-bottom:6px}
.scroll>table{clip-path:polygon(var(--cut) 0,100% 0,100% calc(100% - var(--cut)),calc(100% - var(--cut)) 100%,0 100%,0 var(--cut))}
/* recommendations */
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}
.card>.in{padding:20px 22px 22px}
.card .k{font:500 11.5px/1 var(--mono);letter-spacing:.12em;text-transform:uppercase;color:var(--cyan)}
.card .v{font:700 25px/1.1 var(--display);text-transform:uppercase;letter-spacing:.01em;margin:12px 0 8px}
.card .w{font-size:13.5px;color:var(--muted)}
.card.first{background:linear-gradient(135deg,var(--gold) 0,var(--gold) calc(var(--cut) + 1px),var(--stroke) calc(var(--cut) + 14px))}
.card.first::after{background:var(--gold);box-shadow:0 0 10px rgba(245,181,68,.55)}
.card.first .k{color:var(--gold)}
/* tables */
table{border-collapse:collapse;width:100%;background:var(--surface)}
th,td{padding:9px 12px;border-bottom:1px solid var(--grid);text-align:left;font-size:13.5px;white-space:nowrap}
th{font:500 11px/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--muted);background:var(--hi)}
th small{display:block;letter-spacing:.04em;text-transform:none;opacity:.8}
th.sort{cursor:pointer}th.sort:hover{color:var(--cyan)}
tr:last-child td{border-bottom:0}tr:hover td{background:rgba(0,214,232,.035)}
td.num{text-align:right;font-variant-numeric:tabular-nums}td.strong{font-weight:650}
td.model{max-width:380px;overflow:hidden;text-overflow:ellipsis}
.tag{font:500 10.5px/1 var(--mono);letter-spacing:.06em;text-transform:uppercase;color:var(--muted);
border:1px solid var(--edge);padding:3px 6px;margin-left:6px;vertical-align:2px}
.star{color:var(--gold);text-shadow:0 0 8px rgba(245,181,68,.5)}
/* confidence range */
.ci{position:relative;width:130px;height:14px}
.ci::before{content:"";position:absolute;left:0;right:0;top:6px;height:1px;background:var(--stroke)}
.ci .rng{position:absolute;top:4px;height:6px;background:var(--cyan);opacity:.28}
.ci .pt{position:absolute;top:2px;width:10px;height:10px;margin-left:-5px;background:var(--cyan);transform:rotate(45deg);
box-shadow:0 0 6px rgba(0,214,232,.7)}
/* heat map + question matrix */
.heatmap td.heat{text-align:center;font-variant-numeric:tabular-nums;border:2px solid var(--surface);font-weight:600}
td.na{color:var(--edge);text-align:center}
.matrix td{text-align:center;padding:4px 7px;font-family:var(--mono);font-size:12px}
.matrix td.ok{color:var(--cyan);background:rgba(0,214,232,.10)}
.matrix td.ko{color:var(--muted);background:rgba(138,153,171,.06)}
.matrix td.mid{color:var(--ice);background:rgba(0,214,232,.04)}
.matrix td.qid{text-align:left;color:var(--muted)}
th.rot{height:160px;vertical-align:bottom}th.rot div{writing-mode:vertical-rl;transform:rotate(180deg);font-size:11px}
details summary{cursor:pointer;font:600 17px/1.2 var(--display);text-transform:uppercase;letter-spacing:.04em;
color:var(--muted);margin:26px 0 10px}details summary:hover{color:var(--cyan)}
/* chart */
.chart-wrap{max-width:860px}.chart-wrap>.in{padding:6px}
.chart{width:100%;display:block}
.chart .grid{stroke:var(--grid);stroke-width:1}.chart .tick{fill:var(--muted);font:500 11px var(--mono)}
.chart .front{fill:none;stroke:var(--cyan);stroke-width:1.5;opacity:.55;stroke-linejoin:round;stroke-dasharray:5 4}
.chart .dot{fill:var(--edge);stroke:var(--surface);stroke-width:2}
.chart .on .dot{fill:var(--cyan);filter:drop-shadow(0 0 4px rgba(0,214,232,.7))}
.chart .hit{fill:transparent}.chart .pt:hover .dot{r:7}.chart .lbl{fill:var(--ice);font-size:11.5px}
/* findings */
.finding{margin:12px 0}.finding>.in{padding:16px 20px}
.finding.flat{background:var(--stroke)}.finding.flat::after{background:var(--edge);box-shadow:none}
.finding .fh{margin-bottom:6px}.finding .fh b{font:700 18px/1 var(--display);text-transform:uppercase;letter-spacing:.03em}
.finding .fv{font-size:14.5px}
.finding .cats{display:flex;flex-wrap:wrap;gap:6px;align-items:baseline;font-size:13px;margin-top:8px}
.finding .cats span{min-width:170px;font:500 11px/1.8 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.finding .cats.helps span,.finding .cats.hurts span{color:var(--cyan)}
.finding .cats i{font-style:normal;background:var(--abyss);border:1px solid var(--stroke);padding:2px 9px}
.finding .cats.hurts i,.finding .cats.helps i{border-color:var(--edge);color:var(--ice)}
.rng{color:var(--muted);font-size:12px}small{color:var(--muted)}
.method li{margin:8px 0;color:var(--muted);max-width:900px}.method b{color:var(--ice)}
footer{margin-top:56px;padding-top:16px;border-top:1px solid var(--stroke);font:500 11px/1.6 var(--mono);
letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}footer .star{margin-right:8px}
@media (max-width:640px){main{padding:28px 16px 48px}h1{font-size:38px}h2{font-size:23px}}
"""

JS = """
document.querySelectorAll('table.board').forEach(tb=>{tb.querySelectorAll('th.sort').forEach(th=>{th.onclick=()=>{
const i=[...th.parentNode.children].indexOf(th);const rows=[...tb.querySelectorAll('tr')].slice(1);const asc=th.dataset.asc!=='1';
th.dataset.asc=asc?'1':'0';rows.sort((a,b)=>{const x=+(a.children[i].dataset.v||0),y=+(b.children[i].dataset.v||0);return asc?x-y:y-x});
rows.forEach(r=>tb.appendChild(r))}})});
"""


def build(open_browser: bool = True, lang: str | None = None) -> Path:
    prof = profile()
    lang = lang or prof.get("lang", "en")
    t = T.get(lang, T["en"])
    catname = CAT_FR if lang == "fr" else CAT_EN
    runs = load_runs()
    tasks_by_id = {x["id"]: x for x in load_all()}
    probe_f = home() / "probe.json"
    hw = json.loads(probe_f.read_text(encoding="utf-8")) if probe_f.exists() else {}
    chips = []
    if hw:
        for g in hw.get("gpus", []):
            chips.append(f"{g['name']} · {g.get('vram_gib') or '?'} {t['gib']}")
        chips += [f"RAM {hw['ram']['total_gib']:.0f} {t['gib']}", hw["cpu"]["name"], hw["os"]["system"],
                  f"llama.cpp {hw['backend']['backend']}"]
    parts = [f'<header><div><div class="hud"><b>✦</b> Ignis aurum probat</div>'
             f'<h1><span>Ignis</span> — {e(t["title"].split("—")[-1].strip())}</h1>'
             f'<div class="machine">{"".join(f"<span class=chip>{e(c)}</span>" for c in chips)}</div></div>'
             f'<div class="meta">{t["date"]} {datetime.now():%Y-%m-%d %H:%M}<br>v{__version__}</div></header>']
    if not runs:
        parts.append(f"<p>{t['none']}</p>")
    main_tiers = [("full", t["tier_full"]), ("quick", t["tier_quick"])]
    main_tier = next((k for k, _ in main_tiers if sum(r["tier"] == k and r["complete"] for r in runs) >= 2),
                     next((k for k, _ in main_tiers if any(r["tier"] == k for r in runs)), None))
    tiers = main_tiers + [("custom", t["tier_custom"])]  # hand-picked questions: shown, never recommended
    if main_tier:
        recs = recommendations([r for r in runs if r["tier"] == main_tier], t, prof)
        if recs:
            parts.append(f'<section><h2>{t["recs"]}</h2><div class="cards">' + "".join(
                f'<div class="card{" first" if i == 0 else ""}"><div class="in"><div class="k">{e(c["title"])}</div>'
                f'<div class="v">{e(label(c["run"], t))}</div><div class="w">{c["why"]}</div></div></div>'
                for i, c in enumerate(recs)) + "</div></section>")
    analysis = compare.analyse(main_tier) if main_tier else {"families": [], "routing": {}}
    parts.append(matters(analysis, {r["name"]: r for r in runs}, t, catname))
    for tier, tname in tiers:
        tr = [r for r in runs if r["tier"] == tier]
        if not tr:
            continue
        cats = [c for c in CATEGORIES if c != "writing" and any((r["categories"].get(c) or {}).get("total") for r in tr)]
        fps = sorted({r.get("questions_fingerprint") for r in tr})
        note = f' <span class="tag">{t["version"]}: {", ".join(map(str, fps))}</span>' if len(fps) > 1 else ""
        reps = sorted({r.get("repeats") or 1 for r in tr})
        runs_note = (t["runs_mixed"].format(lo=reps[0], hi=reps[-1]) if len(reps) > 1 else
                     t["runs_one"] if reps == [1] else t["runs_avg"].format(n=reps[0]))
        parts.append(f'<section><h2>{t["board"]} — {tname}{note}</h2><p class="sub">{e(runs_note)}</p>'
                     f'{board(tr, t, cats, catname)}')
        svg = scatter_svg([r for r in tr if r["complete"]], t)
        if svg:
            parts.append(f'<h3>{t["chart"]}</h3><p class="sub">{t["chart_sub"]}</p>{svg}')
        parts.append(matrix(tr, t, tasks_by_id) + "</section>")
    parts.append(writing(runs, t))
    parts.append(f'<section class="method"><h2>{t["method"]}</h2><ul>'
                 + "".join(f"<li>{x}</li>" for x in t["method_body"]) + "</ul></section>")
    parts.append(f'<footer><span class="star">✦</span>Ignis v{__version__} · results.json · {len(runs)} runs</footer>')
    page = (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(t["title"])}</title>'
            f'<style>{CSS}</style></head><body><main>{"".join(parts)}</main><script>{JS}</script></body></html>')
    d = sub("report")
    fonts = d / "fonts"
    fonts.mkdir(exist_ok=True)
    for f in (Path(__file__).parent / "assets" / "fonts").iterdir():
        if not (fonts / f.name).exists():
            shutil.copyfile(f, fonts / f.name)
    p = d / "index.html"
    p.write_text(page, encoding="utf-8")
    data = [{k: v for k, v in r.items() if k not in ("hardware", "qs")} for r in runs]
    (d / "results.json").write_text(json.dumps({"generated": datetime.now().isoformat(timespec="seconds"),
                                                "hardware": hw, "profile": prof, "analysis": analysis, "runs": data},
                                               indent=2, ensure_ascii=False), encoding="utf-8")
    if open_browser:
        webbrowser.open(p.as_uri())
    return p
