"""Deterministic scoring. Every check returns {"pass": bool, "partial": 0..1, "detail": str}.
No model grades another model here, except the optional `judge` type which is reported separately."""

from __future__ import annotations

import json
import math
import re
import unicodedata

from ignis.sandbox import extract_code, run_python_tests, run_sql

ANSWER_RE = re.compile(r"(?:^|\n)\s*[*_#>\s]*(?:final\s+)?(?:answer|réponse|respuesta|antwort)\s*[*_]*\s*[:：]\s*(.+)",
                       re.I)
THINK_RE = re.compile(r"<think>.*?</think>|<\|channel\|>analysis.*?<\|end\|>", re.S | re.I)


def result(ok: bool, detail: str = "", partial: float | None = None) -> dict:
    return {"pass": bool(ok), "partial": float(partial if partial is not None else (1.0 if ok else 0.0)),
            "detail": detail[:600]}


def clean(text: str) -> str:
    """Final answer only: drop reasoning blocks a server did not separate."""
    text = THINK_RE.sub("", text or "")
    if "</think>" in text:
        text = text.split("</think>")[-1]
    return text.strip()


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().casefold()
    s = re.sub(r"[^\w\s@.+-]", " ", s)
    return re.sub(r"\s+", " ", s).strip(" .")


def final_answer(text: str) -> str | None:
    hits = ANSWER_RE.findall(clean(text))
    if not hits:
        return None
    a = hits[-1].strip()
    a = re.sub(r"^[*_`$\\\s]+|[*_`$\\\s.]+$", "", a)
    a = re.sub(r"\\boxed\{(.+?)\}", r"\1", a)
    return a.strip()


NUM_RE = re.compile(r"-?\d[\d\s\u00a0\u202f',.]*\d|-?\d")


def parse_number(s: str) -> float | None:
    if s is None:
        return None
    s = s.replace("−", "-")
    m = NUM_RE.search(s)
    if not m:
        return None
    t = re.sub(r"[\s\u00a0\u202f']", "", m.group(0)).rstrip(".,")
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif "," in t:
        parts = t.split(",")
        if len(parts) == 2 and len(parts[1]) != 3:
            t = t.replace(",", ".")
        else:
            t = t.replace(",", "")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


DATE_TIME_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?\b|\b\d{1,2}[/.]\d{1,2}[/.]\d{2,4}\b"
                          r"|\b\d{1,2}\s?[:h]\s?\d{2}\b")
AMOUNT_RE = re.compile(r"(?<![\d.,])\d{1,3}(?:[   ,.]\d{3})+(?:[.,]\d+)?(?![\d])|(?<![\d.,])\d+(?:[.,]\d+)?")


def numbers_in(text: str) -> set[float]:
    """Amounts and counts in a text, for the 'no invented numbers' check. Dates and times are left out (models
    legitimately reformat them), hyphens are not minus signs ("7-4" vote, "2026-03-12"), and "12, 2026" is two
    numbers, not 12.2026."""
    out = set()
    t = DATE_TIME_RE.sub(" ", text or "")
    t = re.sub(r",\s", " ; ", t)
    for m in AMOUNT_RE.finditer(t):
        v = parse_number(m.group(0))
        if v is not None:
            out.add(round(v, 4))
    return out


# ----------------------------------------------------------- simple checks ----

def check_number(text: str, c: dict) -> dict:
    a = final_answer(text)
    src = a if a is not None else (clean(text).splitlines() or [""])[-1]
    v = parse_number(src)
    if v is None:
        return result(False, f"no number found (answer line: {a!r})")
    exp = float(c["answer"])
    tol = max(float(c.get("tol", 0.01)), abs(exp) * float(c.get("rel_tol", 0)))
    ok = abs(v - exp) <= tol + 1e-9
    return result(ok, f"got {v}, expected {exp} ± {tol}" + ("" if a is not None else " (no ANSWER line)"))


def check_choice(text: str, c: dict) -> dict:
    a = final_answer(text) or ""
    m = re.match(r"\(?([A-Za-z])\)?(?:[\s.):]|$)", a)
    got = m.group(1).upper() if m else None
    return result(got == c["answer"].upper(), f"got {got!r}, expected {c['answer']}")


def check_text(text: str, c: dict) -> dict:
    a = final_answer(text)
    hay = norm(a if a is not None else clean(text))
    accept = [norm(x) for x in c["accept"]]
    if c.get("mode", "exact") == "contains":
        ok = any(x in hay for x in accept)
    else:
        ok = hay in accept
    return result(ok, f"got {hay[:120]!r}, accepted {accept}")


def check_regex(text: str, c: dict) -> dict:
    t = clean(text)
    fl = re.I | re.S
    miss = [p for p in c.get("all", []) if not re.search(p, t, fl)]
    bad = [p for p in c.get("none", []) if re.search(p, t, fl)]
    anyp = c.get("any", [])
    any_ok = not anyp or any(re.search(p, t, fl) for p in anyp)
    n = len(c.get("all", [])) + len(c.get("none", [])) + (1 if anyp else 0)
    good = n - len(miss) - len(bad) - (0 if any_ok else 1)
    return result(not miss and not bad and any_ok, f"missing={miss} forbidden_found={bad} any_ok={any_ok}",
                  good / n if n else 1)


# ------------------------------------------------------------------- JSON ----

def extract_json(text: str):
    t = clean(text)
    for block in re.findall(r"```(?:json)?\s*\n(.*?)```", t, re.S)[::-1]:
        try:
            return json.loads(block)
        except Exception:
            pass
    starts = [i for i, ch in enumerate(t) if ch in "{["]
    for i in starts:
        depth, instr, esc = 0, False, False
        for j in range(i, len(t)):
            ch = t[j]
            if instr:
                esc = (ch == "\\") and not esc
                if ch == '"' and not esc:
                    instr = False
                continue
            if ch == '"':
                instr = True
            elif ch in "{[":
                depth += 1
            elif ch in "}]":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(t[i:j + 1])
                    except Exception:
                        break
    raise ValueError("no JSON found")


def match_value(got, exp, path="") -> list[str]:
    """Returns the list of mismatches. exp may use {"$any": [...]}, {"$approx": x, "tol": t}, {"$regex": p},
    {"$unordered": [...]} (default for lists of scalars), {"$ordered": [...]}."""
    if isinstance(exp, dict) and "$null" in exp:  # TOML has no null: {"$null" = true} = must be null/absent/empty
        return [] if got in (None, "", "null", "none", "None", "N/A", "n/a") else [f"{path}: expected null, got {got!r}"]
    if isinstance(exp, dict) and "$any" in exp:
        return [] if any(not match_value(got, e, path) for e in exp["$any"]) else [f"{path}: {got!r} not in {exp['$any']}"]
    if isinstance(exp, dict) and "$approx" in exp:
        g = got if isinstance(got, (int, float)) else parse_number(str(got)) if got is not None else None
        ok = g is not None and abs(float(g) - exp["$approx"]) <= exp.get("tol", 0.01)
        return [] if ok else [f"{path}: {got!r} != {exp['$approx']}±{exp.get('tol', 0.01)}"]
    if isinstance(exp, dict) and "$regex" in exp:
        return [] if got is not None and re.search(exp["$regex"], str(got), re.I) else [f"{path}: {got!r} !~ {exp['$regex']}"]
    if isinstance(exp, dict) and "$ordered" in exp:
        exp_l = exp["$ordered"]
        if not isinstance(got, list) or len(got) != len(exp_l):
            return [f"{path}: expected list of {len(exp_l)}, got {got!r}"[:200]]
        return [m for i, (g, e) in enumerate(zip(got, exp_l)) for m in match_value(g, e, f"{path}[{i}]")]
    if isinstance(exp, dict) and "$unordered" in exp:
        exp = exp["$unordered"]
    if isinstance(exp, dict):
        if not isinstance(got, dict):
            return [f"{path}: expected object, got {type(got).__name__}"]
        gl = {norm(k).replace(" ", "_"): v for k, v in got.items()}
        out = []
        for k, e in exp.items():
            g = got.get(k, gl.get(norm(k).replace(" ", "_"), None))
            if g is None and e is not None and not (isinstance(e, dict) and "$null" in e):
                out.append(f"{path}.{k}: missing")
            else:
                out += match_value(g, e, f"{path}.{k}")
        return out
    if isinstance(exp, list):
        if not isinstance(got, list) or len(got) != len(exp):
            return [f"{path}: expected {len(exp)} items, got {got!r}"[:200]]
        remaining = list(got)
        out = []
        for e in exp:
            for i, g in enumerate(remaining):
                if not match_value(g, e, path):
                    remaining.pop(i)
                    break
            else:
                out.append(f"{path}: no item matches {e!r}"[:200])
        return out
    if exp is None:
        return [] if got in (None, "", "null", "none", "None") else [f"{path}: expected null, got {got!r}"]
    if isinstance(exp, bool):
        g = got if isinstance(got, bool) else str(got).lower() in ("true", "yes", "oui")
        return [] if g == exp else [f"{path}: {got!r} != {exp}"]
    if isinstance(exp, (int, float)):
        g = got if isinstance(got, (int, float)) and not isinstance(got, bool) else parse_number(str(got))
        return [] if g is not None and abs(float(g) - exp) <= 0.011 else [f"{path}: {got!r} != {exp}"]
    return [] if norm(got) == norm(exp) else [f"{path}: {got!r} != {exp!r}"]


def _count_leaves(exp) -> int:
    if isinstance(exp, dict) and not any(k.startswith("$") for k in exp):
        return sum(_count_leaves(v) for v in exp.values()) or 1
    return 1


def check_json(text: str, c: dict) -> dict:
    try:
        got = extract_json(text)
    except ValueError:
        return result(False, "no valid JSON in the answer")
    miss = match_value(got, c["expect"])
    total = _count_leaves(c["expect"])
    return result(not miss, "; ".join(miss) or "all fields match", max(0.0, 1 - len(miss) / total))


# ------------------------------------------------------------- code / sql ----

def check_python(text: str, c: dict) -> dict:
    code = extract_code(clean(text), "python")
    if not code.strip():
        return result(False, "no code")
    ok, log = run_python_tests(code, c["tests"], timeout=float(c.get("timeout", 20)))
    return result(ok, log if not ok else "tests passed")


def _norm_rows(rows, ordered: bool):
    def cell(v):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return round(float(v), 2)  # 16 and 16.0 are the same answer
        if isinstance(v, str):
            return v.strip()
        return v

    def key(row):
        return tuple((0, 0.0, "") if v is None else (1, v, "") if isinstance(v, float) else (2, 0.0, str(v))
                     for v in row)
    r = [tuple(cell(v) for v in row) for row in rows]
    return r if ordered else sorted(r, key=key)


def check_sql(text: str, c: dict) -> dict:
    q = extract_code(clean(text), "sql").strip().rstrip(";")
    if not q:
        return result(False, "no SQL")
    got, err = run_sql(c["setup"], q)
    if got is None:
        return result(False, f"SQL error: {err}")
    exp, err2 = run_sql(c["setup"], c["reference"])
    if exp is None:
        return result(False, f"reference query broken: {err2}")
    ordered = bool(c.get("ordered", False))
    ok = _norm_rows(got, ordered) == _norm_rows(exp, ordered)
    return result(ok, f"got {got[:6]} expected {exp[:6]}")


# ----------------------------------------------------------- constraints ----

STOP = {
    "en": {"the", "and", "is", "are", "to", "of", "you", "for", "with", "that", "this", "your", "it", "we"},
    "fr": {"le", "la", "les", "et", "est", "des", "une", "vous", "pour", "avec", "que", "dans", "pas", "nous"},
    "es": {"el", "la", "los", "las", "y", "es", "una", "para", "con", "que", "por", "usted", "del", "muy"},
    "de": {"der", "die", "das", "und", "ist", "nicht", "sie", "mit", "für", "ein", "eine", "wir", "auf", "zu"},
    "it": {"il", "la", "e", "è", "di", "che", "per", "con", "una", "non", "sono", "gli", "del", "della"},
}


def detect_lang(text: str) -> str:
    words = re.findall(r"[a-zà-ÿäöüß]+", text.lower())
    scores = {l: sum(w in s for w in words) for l, s in STOP.items()}
    return max(scores, key=scores.get) if any(scores.values()) else "?"


def _words(t: str) -> list[str]:
    return re.findall(r"[\w'’-]+", t)


BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+\S", re.M)


def constraint_ok(t: str, k: dict) -> tuple[bool, str]:
    kind = k["kind"]
    if kind == "word_count":
        n = len(_words(t))
        return (k.get("min", 0) <= n <= k.get("max", 10**9)), f"{n} words"
    if kind == "char_count":
        n = len(t)
        return (k.get("min", 0) <= n <= k.get("max", 10**9)), f"{n} chars"
    if kind == "contains":
        miss = [w for w in k["all"] if norm(w) not in norm(t)]
        return not miss, f"missing {miss}"
    if kind == "not_contains":
        found = [w for w in k["any"] if re.search(rf"(?<!\w){re.escape(norm(w))}(?!\w)", norm(t))]
        return not found, f"found {found}"
    if kind in ("bullets", "numbered", "paragraphs", "lines", "sentences"):
        if kind == "bullets":
            n = len(re.findall(r"^\s*[-*•]\s+\S", t, re.M))
        elif kind == "numbered":
            n = len(re.findall(r"^\s*\d+[.)]\s+\S", t, re.M))
        elif kind == "paragraphs":
            n = len([p for p in re.split(r"\n\s*\n", t.strip()) if p.strip()])
        elif kind == "lines":
            n = len([l for l in t.strip().splitlines() if l.strip()])
        else:
            n = len([s for s in re.split(r"(?<=[.!?])\s+", t.strip()) if s.strip()])
        ok = (n == k["exact"]) if "exact" in k else (k.get("min", 0) <= n <= k.get("max", 10**9))
        return ok, f"{n} {kind}"
    if kind == "starts_with":
        return norm(t).startswith(norm(k["text"])), f"starts {t[:40]!r}"
    if kind == "ends_with":
        return norm(t).endswith(norm(k["text"])), f"ends {t[-40:]!r}"
    if kind == "lowercase":
        return t == t.lower(), "has uppercase"
    if kind == "uppercase":
        letters = [ch for ch in t if ch.isalpha()]
        return all(ch.isupper() for ch in letters), "has lowercase"
    if kind == "no_char":
        return k["char"] not in t, f"contains {k['char']!r}"
    if kind == "language":
        got = detect_lang(t)
        return got == k["lang"], f"detected {got}"
    if kind == "regex":
        n = len(re.findall(k["pattern"], t, re.I | re.M))
        return n >= k.get("min", 1) and n <= k.get("max", 10**9), f"{n} matches of {k['pattern']}"
    if kind == "json":
        try:
            obj = extract_json(t)
        except ValueError:
            return False, "invalid JSON"
        miss = [x for x in k.get("required_keys", []) if not isinstance(obj, dict) or x not in obj]
        return not miss, f"missing keys {miss}"
    if kind == "no_markdown":
        return not re.search(r"(^#+\s|\*\*|^\s*[-*]\s|```)", t, re.M), "markdown found"
    raise ValueError(f"unknown constraint {kind}")


def check_constraints(text: str, c: dict) -> dict:
    t = clean(text)
    if not t:
        return result(False, "empty answer")
    fails, n = [], len(c["rules"])
    for k in c["rules"]:
        ok, why = constraint_ok(t, k)
        if not ok:
            fails.append(f"{k['kind']}: {why}")
    return result(not fails, "; ".join(fails) or "all constraints respected", 1 - len(fails) / n)


# --------------------------------------------------------------- summary ----

def check_summary(text: str, c: dict, source: str) -> dict:
    """Key facts present + no invented numbers + length. Facts = list of alternatives (regex)."""
    t = clean(text)
    if not t:
        return result(False, "empty answer")
    problems, total = [], 0
    for alts in c.get("facts", []):
        total += 1
        alts = [alts] if isinstance(alts, str) else alts
        if not any(re.search(a, t, re.I | re.S) for a in alts):
            problems.append(f"missing fact {alts[0]!r}")
    for p in c.get("forbidden", []):
        total += 1
        if re.search(p, t, re.I | re.S):
            problems.append(f"forbidden {p!r}")
    if c.get("numbers_from_source", True):
        total += 1
        allowed = numbers_in(source) | {float(x) for x in c.get("allowed_numbers", [])}
        invented = sorted(n for n in numbers_in(t) if n not in allowed and not (1 <= n <= 10 and n == int(n)))
        if invented:
            problems.append(f"numbers not in the source: {invented[:6]}")
    if "max_words" in c:
        total += 1
        n = len(_words(t))
        if n > c["max_words"]:
            problems.append(f"{n} words > {c['max_words']}")
    for k in c.get("rules", []):
        total += 1
        ok, why = constraint_ok(t, k)
        if not ok:
            problems.append(f"{k['kind']}: {why}")
    return result(not problems, "; ".join(problems) or "ok", 1 - len(problems) / max(total, 1))


# ----------------------------------------------------------------- tools ----

def _args_match(got: dict, exp: dict) -> bool:
    return not match_value(got, exp)


def check_tools(episode: list[dict], c: dict) -> dict:
    """episode: [{"tool_calls": [{"name", "args"}], "content": str}, ...] one entry per model turn."""
    calls = [tc for turn in episode for tc in turn.get("tool_calls", [])]
    final = clean(episode[-1].get("content", "")) if episode else ""
    names = [tc["name"] for tc in calls]
    expect = c.get("expect", "call")
    final_rx = {"all": c.get("final_regex", []), "none": c.get("final_none", [])}
    bad = [n for n in names if n in c.get("forbidden", [])]
    if expect == "no_call":
        ok = not calls and bool(final)
        why = "answered without tools" if ok else f"called {names}" if calls else "empty answer"
        if ok and (final_rx["all"] or final_rx["none"]):
            rx = check_regex(final, final_rx)
            if not rx["pass"]:
                return result(False, "no tool call, but " + rx["detail"])
        return result(ok, why)
    if expect == "ask":
        # The model must end by asking the user. Read-only lookups listed in `allowed_before_ask` may come first;
        # any other call (and any forbidden one) fails.
        allowed = set(c.get("allowed_before_ask", []))
        other = [n for n in names if n not in allowed]
        asks = bool(re.search(
            r"\?|\bconfirm|let me know|could you|can you|would you|please (?:provide|tell|share|specify|send|give)"
            r"|which one|dites-moi|dis-moi|indique|précise|pouvez-vous|peux-tu|pourriez|pourrais-tu|merci de (?:me )?"
            r"(?:préciser|confirmer|indiquer|donner)|¿|könnten sie|bitte (?:bestätig|teil|geben)", final, re.I))
        rx = check_regex(final, final_rx)
        problems = ([f"called {other} instead of asking"] if other else []) + \
                   ([f"forbidden tools called: {bad}"] if bad else []) + \
                   ([] if asks else ["did not ask the user"]) + ([] if rx["pass"] else ["final: " + rx["detail"]])
        return result(not problems, "; ".join(problems) or "asked the user")
    problems, matched = [], 0
    for e in c.get("calls", []):
        if any(tc["name"] == e["name"] and _args_match(tc.get("args") or {}, e.get("args", {})) for tc in calls):
            matched += 1
        else:
            same = [tc.get("args") for tc in calls if tc["name"] == e["name"]]
            problems.append(f"missing {e['name']}({json.dumps(e.get('args', {}), ensure_ascii=False)}); "
                            f"got {same}"[:300])
    if c.get("ordered") and not problems:
        order = [next(i for i, tc in enumerate(calls) if tc["name"] == e["name"] and
                      _args_match(tc.get("args") or {}, e.get("args", {}))) for e in c["calls"]]
        if order != sorted(order):
            problems.append("calls in the wrong order")
    if bad:
        problems.append(f"forbidden tools called: {bad}")
    if c.get("max_calls") and len(calls) > c["max_calls"]:
        problems.append(f"{len(calls)} calls > {c['max_calls']}")
    if final_rx["all"] or final_rx["none"]:
        rx = check_regex(final, final_rx)
        if not rx["pass"]:
            problems.append("final answer: " + rx["detail"])
    n = len(c.get("calls", [])) + 1
    return result(not problems, "; ".join(problems) or f"{matched} expected calls made",
                  (matched + (0 if problems else 1)) / n)


# -------------------------------------------------------------- dispatch ----

def score(task: dict, response: str | list) -> dict:
    c = task["check"]
    t = c["type"]
    if t == "tools":
        return check_tools(response, c)
    if t == "judge":
        return {"pass": None, "partial": None, "detail": "needs judging", "needs_judge": True}
    fn = {"number": check_number, "choice": check_choice, "text": check_text, "regex": check_regex,
          "json": check_json, "python": check_python, "sql": check_sql, "constraints": check_constraints}.get(t)
    if t == "summary":
        return check_summary(response, c, task.get("source") or task["prompt"])
    if not fn:
        raise ValueError(f"unknown check type {t}")
    return fn(response, c)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval of a pass rate: how sure we are with few questions."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, centre - half), min(1.0, centre + half))
