"""Benchmark one model configuration: start the server, measure speed at rest, run the questions, grade them,
log GPU power / VRAM, save everything in my-data/runs/<name>/. Interrupted runs resume where they stopped."""

from __future__ import annotations

import hashlib
import json
import os
import re
import statistics
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from ignis import __version__, scoring, server, stats, tasks
from ignis.client import Client
from ignis.util import eprint, home, load_state, sub

SPEED_PROMPT = ("Explain in detail how a refrigerator works: the refrigerant cycle, the compressor, the condenser, "
                "the expansion valve and the evaporator, and why the back of the fridge is warm.")


# ---------------------------------------------------------------- monitor ----

class Monitor(threading.Thread):
    """GPU power/VRAM every 2 s (NVIDIA), and a RAM guard: stops the run if physical RAM runs out (the PC would
    start swapping and freeze)."""

    def __init__(self, path: Path, on_low_ram):
        super().__init__(daemon=True)
        self.path, self.stop_evt, self.rows, self.on_low_ram = path, threading.Event(), [], on_low_ram
        self.min_ram_free = 1e9

    def run(self):
        from ignis.probe import _ram
        low_count = 0
        with self.path.open("w") as f:
            f.write("t,power_w,vram_mib,util,ram_free_gib\n")
            while not self.stop_evt.is_set():
                p = m = u = None
                try:
                    if os.environ.get("IGNIS_NO_GPU_MONITOR"):  # remote server, tests, demo data
                        raise RuntimeError("GPU monitoring disabled")
                    o = subprocess.run(["nvidia-smi", "--query-gpu=power.draw,memory.used,utilization.gpu",
                                        "--format=csv,noheader,nounits"], capture_output=True, text=True,
                                       timeout=10).stdout
                    p, m, u = [float(x) for x in o.strip().splitlines()[0].split(",")]
                except Exception:
                    pass
                free = _ram()["free_gib"]
                self.min_ram_free = min(self.min_ram_free, free)
                self.rows.append((time.time(), p, m, u))
                f.write(f"{time.time():.1f},{p},{m},{u},{free}\n")
                f.flush()
                low_count = low_count + 1 if free < 0.8 else 0
                if low_count >= 3:
                    self.on_low_ram(free)
                    return
                self.stop_evt.wait(2)

    def energy_wh(self) -> float | None:
        r = [x for x in self.rows if x[1] is not None]
        if len(r) < 2:
            return None
        return round(sum((r[i + 1][0] - r[i][0]) * r[i][1] for i in range(len(r) - 1)) / 3600, 1)

    def vram_peak_mib(self):
        v = [x[2] for x in self.rows if x[2] is not None]
        return max(v) if v else None


# ------------------------------------------------------------------ speed ----

def speed_test(client: Client, runs: int = 3, no_think: dict | None = None) -> dict:
    """Speed at rest, one request at a time: the number people compare between machines."""
    no_think = no_think if no_think is not None else think_params("llama.cpp", {"think": "off"}, remote=False)
    gen, pp, ttft = [], [], []
    long_prompt = (SPEED_PROMPT + " ") * 50  # ~2,000 tokens to measure prompt reading speed
    client.chat([{"role": "user", "content": "Hi"}], max_tokens=8, temperature=0, **no_think)  # load the model first
    for i in range(runs):
        r = client.chat([{"role": "user", "content": SPEED_PROMPT}], max_tokens=256, temperature=0, **no_think)
        if r.get("error"):
            return {"error": r["error"]}
        gen.append(r.get("gen_tok_s") or (r["completion_tokens"] / r["seconds"] if r["seconds"] else 0))
        # a different start each time, or servers that cache prompts (Ollama) would skip the reading
        r2 = client.chat([{"role": "user", "content": f"Run {i}. {long_prompt}"}], max_tokens=1, temperature=0)
        if not r2.get("error"):
            pp.append(r2.get("prompt_tok_s") or (r2["prompt_tokens"] / r2["seconds"] if r2["seconds"] else 0))
            ttft.append(r2["seconds"])
    return {"gen_tok_s": round(statistics.median(gen), 1),
            "prompt_tok_s": round(statistics.median(pp), 1) if pp else None,
            "time_to_first_token_2k_prompt_s": round(statistics.median(ttft), 2) if ttft else None,
            "runs_gen_tok_s": [round(x, 1) for x in gen]}


# ------------------------------------------------------------ server apps ----

def _get_json(url: str, timeout: float = 5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


def detect_app(base_url: str) -> dict:
    """Which app serves this URL. It decides how thinking is switched off, and is recorded with the run."""
    root = base_url.rstrip("/").removesuffix("/v1")
    try:
        v = _get_json(root + "/api/version")
        if isinstance(v, dict) and v.get("version"):
            return {"app": "ollama", "version": v["version"]}
    except Exception:
        pass
    try:
        v = _get_json(root + "/api/v0/models")
        if isinstance(v, dict) and isinstance(v.get("data"), list):
            return {"app": "lmstudio"}
    except Exception:
        pass
    return {"app": "openai-compatible"}


def think_params(app: str, cfg: dict, remote: bool) -> dict:
    """Request fields that apply the reasoning setting. Measured on Ollama 0.40 and LM Studio 0.4: only
    reasoning_effort="none" turns thinking off there (chat_template_kwargs and think=false are ignored)."""
    think, effort = cfg.get("think"), cfg.get("effort")
    if app in ("ollama", "lmstudio"):
        if think == "off":
            return {"reasoning_effort": "none"}
        return {"reasoning_effort": effort} if effort else {}
    p = {}
    if think == "off":
        p["chat_template_kwargs"] = {"enable_thinking": False}
    if effort and remote:  # Ignis's own llama-server gets it as a command-line flag instead
        p["reasoning_effort"] = effort
    return p


def app_loaded(app: str, base_url: str, model: str) -> dict | None:
    """What the app actually loaded for this model (once loaded): context length, and the GPU share (Ollama) or
    the quantization (LM Studio). None when the app does not say."""
    root = base_url.rstrip("/").removesuffix("/v1")
    if app == "lmstudio":
        try:
            ms = _get_json(root + "/api/v0/models").get("data", [])
        except Exception:
            return None
        m = next((x for x in ms if x.get("id") == model), None)
        if not m:
            return None
        return {"context_length": m.get("loaded_context_length"), "quant": m.get("quantization")}
    if app != "ollama":
        return None
    try:
        ps = _get_json(root + "/api/ps").get("models", [])
    except Exception:
        return None
    names = {model, f"{model}:latest"}
    m = next((x for x in ps if x.get("name") in names or x.get("model") in names), None)
    if not m:
        return None
    size, vram = m.get("size") or 0, m.get("size_vram") or 0
    return {"context_length": m.get("context_length"), "share_on_gpu": round(vram / size, 2) if size else None,
            "weights_gpu_mib": round(vram / 2**20), "weights_ram_mib": round((size - vram) / 2**20)}


# -------------------------------------------------------------- answering ----

def _tool_result(check: dict, name: str, args: dict) -> str:
    for r in check.get("results", []):
        if r["name"] == name and (not r.get("when") or not scoring.match_value(args, r["when"])):
            return r["result"]
    return json.dumps({"error": "no result available"})


def _parse_args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {"_value": v}
    except Exception:
        return {"_raw": str(raw)}


def _strict_tools(tools: list[dict]) -> list[dict]:
    """Same tools, with `properties` always present: LM Studio rejects a parameter-less tool without it (HTTP
    400), llama.cpp and Ollama accept both. Done at send time so the questions (and their fingerprint) stay as is."""
    out = []
    for t in tools:
        f = t.get("function", {})
        params = f.get("parameters") or {"type": "object"}
        if "properties" not in params:
            t = {**t, "function": {**f, "parameters": {**params, "properties": {}}}}
        out.append(t)
    return out


def answer(task: dict, client: Client, max_tokens: int, extra: dict) -> dict:
    msgs = tasks.messages(task)
    rec = {"id": task["id"], "category": task["category"], "tokens": 0, "seconds": 0.0, "finish": None,
           "error": None, "reasoning_tokens_est": 0}
    if task["check"]["type"] == "tools":
        episode = []
        for _ in range(int(task["check"].get("max_steps", 6))):
            r = client.chat(msgs, max_tokens, tools=_strict_tools(task["tools"]), **extra)
            rec["tokens"] += r.get("completion_tokens", 0)
            rec["seconds"] += r.get("seconds", 0)
            if r.get("error"):
                rec["error"] = r["error"]
                break
            rec["finish"] = r["finish_reason"]
            rec["reasoning_tokens_est"] += len(r.get("reasoning", "")) // 4
            calls = [{"id": tc.get("id") or f"call_{i}", "name": tc["function"]["name"],
                      "args": _parse_args(tc["function"].get("arguments"))}
                     for i, tc in enumerate(r["tool_calls"])]
            episode.append({"tool_calls": [{"name": c["name"], "args": c["args"]} for c in calls],
                            "content": r["content"]})
            if not calls:
                break
            msgs.append({"role": "assistant", "content": r["content"] or "",
                         "tool_calls": [{"id": c["id"], "type": "function",
                                         "function": {"name": c["name"], "arguments": json.dumps(c["args"])}}
                                        for c in calls]})
            for c in calls:
                msgs.append({"role": "tool", "tool_call_id": c["id"], "name": c["name"],
                             "content": _tool_result(task["check"], c["name"], c["args"])})
        rec["response"] = episode
        rec["score"] = scoring.score(task, episode) if episode else scoring.result(False, rec["error"] or "no answer")
    else:
        r = client.chat(msgs, max_tokens, **extra)
        rec["tokens"], rec["seconds"] = r.get("completion_tokens", 0), r.get("seconds", 0)
        if r.get("error"):
            rec["error"], rec["response"] = r["error"], ""
            rec["score"] = scoring.result(False, f"request failed: {r['error']}")
        else:
            rec["finish"] = r["finish_reason"]
            rec["response"] = r["content"]
            rec["reasoning_tokens_est"] = len(r.get("reasoning", "")) // 4
            rec["score"] = scoring.score(task, r["content"])
    rec["cut_off"] = rec["finish"] == "length"
    rec["seconds"] = round(rec["seconds"], 2)
    return rec


# -------------------------------------------------------------------- run ----

def _slug(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", s).strip("-").lower()


def tasks_fingerprint(ts: list[dict]) -> str:
    h = hashlib.sha256()
    for t in sorted(ts, key=lambda t: t["id"]):
        h.update(json.dumps({k: v for k, v in t.items() if k != "_file"}, sort_keys=True, default=str).encode())
    return h.hexdigest()[:12]


def summarize(cfg: dict, recs: list[dict], ts: list[dict], extra: dict) -> dict:
    qs = stats.question_scores(recs)
    by_cat: dict[str, dict] = {}
    for r in recs:
        if r["score"].get("needs_judge"):
            by_cat.setdefault(r["category"], {"passed": 0, "total": 0, "judged": 0})["judged"] += 1
    for qid, q in qs.items():
        c = by_cat.setdefault(q["category"], {"passed": 0, "total": 0, "judged": 0})
        c["total"] += 1
        c["passed"] += q["score"]
    for k, c in by_cat.items():
        c["passed"] = round(c["passed"], 2)
        c["rate"] = round(c["passed"] / c["total"], 3) if c["total"] else None
        sec = [q["seconds"] for q in qs.values() if q["category"] == k and q["seconds"] is not None]
        tok = [q["tokens"] for q in qs.values() if q["category"] == k and q["tokens"] is not None]
        c["median_s"] = round(statistics.median(sec), 1) if sec else None
        c["mean_tokens"] = round(statistics.mean(tok)) if tok else None
    verified = {k: v for k, v in by_cat.items() if v["total"]}
    passed = round(sum(q["score"] for q in qs.values()), 2)
    total = len(qs)
    lo, hi = stats.score_ci(qs)
    times = [r["seconds"] for r in recs if not r["error"]]
    toks = [r["tokens"] for r in recs if not r["error"]]
    return {
        "categories": by_cat,
        "passed": passed, "total": total,
        "repeats": max((q["n"] for q in qs.values()), default=0),
        "score": round(statistics.mean(v["rate"] for v in verified.values()), 3) if verified else None,
        "raw_rate": round(passed / total, 3) if total else None,
        "ci95": [round(lo, 3), round(hi, 3)],
        "median_s_per_question": round(statistics.median(times), 1) if times else None,
        "total_answer_time_s": round(sum(times)),
        "mean_tokens_per_question": round(statistics.mean(toks)) if toks else None,
        "cut_off": sum(bool(r["cut_off"]) for r in recs),
        "errors": sum(bool(r["error"]) for r in recs),
        **extra,
    }


def default_name(cfg: dict, tier: str, api_model: str | None) -> str:
    base = cfg.get("model") or api_model or "remote"
    think = cfg.get("think", "auto")
    if cfg.get("effort"):
        think += f"-{cfg['effort']}"
    if cfg.get("reasoning_budget") is not None:
        think += f"-b{cfg['reasoning_budget']}"
    return _slug(f"{base}__think-{think}__{tier}")


def run(cfg: dict, tier: str = "quick", categories=None, ids=None, max_tokens: int = 8192,
        base_url: str | None = None, api_model: str | None = None, run_name: str | None = None,
        repeat: int = 1, quant: str | None = None, family: str | None = None) -> dict:
    ts = tasks.select(tier, categories, ids)
    if not ts:
        raise RuntimeError("no questions selected")
    name = run_name or default_name(cfg, tier if not (ids or categories) else
                                    "custom-" + tasks_fingerprint(ts)[:6], api_model)
    rdir = sub("runs") / name
    rdir.mkdir(parents=True, exist_ok=True)
    answers_f = rdir / "answers.jsonl"
    done = {}
    if answers_f.exists():
        for line in answers_f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if not r.get("error"):
                    done[(r["id"], r.get("rep", 0))] = r
    todo = [(t, k) for k in range(repeat) for t in ts if (t["id"], k) not in done]
    n_all = len(ts) * repeat
    eprint(f"[{name}] {len(ts)} questions x {repeat} ({n_all - len(todo)} already answered, {len(todo)} to go)")

    if not base_url and cfg.get("model"):
        from ignis import models
        cfg["model"] = models.get(cfg["model"])["id"]  # the full id, so a short alias resumes the same run
    settings = {"model": cfg.get("model"), "api_model": api_model, "think": cfg.get("think"),
                "effort": cfg.get("effort"), "reasoning_budget": cfg.get("reasoning_budget"),
                "sampling": cfg.get("sampling") or {}, "max_tokens": max_tokens, "ctx": cfg.get("ctx"),
                # resuming on another machine, engine or question bank would mix incomparable answers
                "questions": tasks_fingerprint(ts), "gpus": _gpu_names()}
    if not base_url:
        from ignis import engine as _engine
        try:
            settings["engine"] = _engine.get(cfg.get("engine"))["id"]
        except Exception:
            pass
    sf = rdir / "settings.json"
    started = datetime.now().isoformat(timespec="seconds")
    if done and sf.exists():
        old_set = json.loads(sf.read_text(encoding="utf-8"))
        diff = {k: (old_set.get(k), v) for k, v in settings.items() if k in old_set and old_set.get(k) != v}
        started = old_set.get("started") or started
        if diff:
            raise RuntimeError(
                f"run '{name}' already has answers made with other settings "
                f"({', '.join(f'{k}: {a} -> {b}' for k, (a, b) in diff.items())}). Resuming would mix them: "
                f"give this configuration its own --name (a new machine, engine or question bank = a new run)")
    import sys
    sf.write_text(json.dumps({**settings, "command": ["ignis"] + sys.argv[1:], "tier": tier, "base_url": base_url,
                              "questions_total": n_all,
                              "started": started}, indent=2), encoding="utf-8")

    prev = {}
    if done and (rdir / "summary.json").exists():  # resumed run: earlier segments count too
        old = json.loads((rdir / "summary.json").read_text(encoding="utf-8"))
        prev = {"wall_s": old.get("wall_s") or 0, "gpu_energy_wh": old.get("gpu_energy_wh") or 0,
                "segments": old.get("segments", 1)}
    proc = None
    aborted = {"why": None}
    model_entry = None
    if not base_url:
        from ignis import models
        model_entry = models.get(cfg["model"])
        cfg["model"] = model_entry["id"]
        eprint(f"[{name}] starting llama-server…")
        proc = server.start(cfg, log_path=rdir / "server.log")
        base_url = f"http://127.0.0.1:{cfg.get('port', 8080)}"
    client = Client(base_url, model=api_model or cfg.get("model") or "local")
    app = detect_app(base_url) if proc is None else {"app": "llama.cpp (ignis)"}
    if proc is None:
        eprint(f"[{name}] server: {app['app']} {app.get('version', '')}".rstrip())
        if cfg.get("reasoning_budget") is not None:
            raise RuntimeError("--reasoning-budget only works with Ignis's own llama.cpp server (no --base-url)")
    extra = {}
    s = cfg.get("sampling") or {}
    for k_src, k_dst in (("temp", "temperature"), ("top_p", "top_p"), ("top_k", "top_k"), ("min_p", "min_p"),
                         ("presence_penalty", "presence_penalty"), ("repeat_penalty", "repeat_penalty")):
        if k_src in s:
            extra[k_dst] = s[k_src]
    no_think = think_params(app["app"], {"think": "off"}, proc is None)
    extra.update(think_params(app["app"], cfg, proc is None))

    def low_ram(free):
        aborted["why"] = f"physical RAM almost exhausted ({free} GiB free): run stopped to protect the PC"
        eprint(f"[{name}] {aborted['why']}")
        server.stop()

    loaded = None
    mon = Monitor(rdir / "gpu.csv", low_ram)
    mon.start()
    t0 = time.time()
    try:
        speed = json.loads((rdir / "speed.json").read_text()) if (rdir / "speed.json").exists() else None
        if not speed:
            eprint(f"[{name}] speed test (at rest)…")
            speed = speed_test(client, no_think=no_think)
            (rdir / "speed.json").write_text(json.dumps(speed, indent=2))
            eprint(f"[{name}] {speed.get('gen_tok_s')} tok/s writing, {speed.get('prompt_tok_s')} tok/s reading")
        loaded = app_loaded(app["app"], base_url, client.model) if proc is None else None
        need = cfg.get("ctx") or 16384
        if loaded and (loaded.get("context_length") or 0) < need:
            fix = (f"make a variant: `ignis serve ollama --from {client.model} --ctx {need} --sampling ...`, then "
                   f"`ollama create <name> -f <Modelfile>`" if app["app"] == "ollama" else
                   f"reload it: `lms load <model> -c {need} --identifier <name>`")
            raise RuntimeError(
                f"{app['app']} loaded '{client.model}' with a {loaded.get('context_length')}-token context: long "
                f"questions would be cut without any error. Give it {need} tokens: {fix}")
        if loaded and not quant:
            quant = loaded.get("quant")
        lock = threading.Lock()
        n_done = n_all - len(todo)
        with ThreadPoolExecutor(max_workers=max(1, cfg.get("parallel", 1))) as pool:
            futs = {pool.submit(answer, t, client, max_tokens, extra): k for t, k in todo}
            for fut in as_completed(futs):
                rec = fut.result()
                rec["rep"] = futs[fut]
                with lock:
                    done[(rec["id"], rec["rep"])] = rec
                    with answers_f.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    n_done += 1
                    mark = "✓" if rec["score"].get("pass") else "·" if rec["score"].get("needs_judge") else "✗"
                    eprint(f"[{name}] {n_done}/{n_all} {mark} {rec['id']} ({rec['seconds']:.0f}s, "
                           f"{rec['tokens']} tok{', CUT OFF' if rec['cut_off'] else ''}"
                           f"{', ERROR' if rec['error'] else ''})")
                if aborted["why"]:
                    break
    finally:
        mon.stop_evt.set()
        mon.join(5)
        if proc is not None:
            server.stop()

    wall = time.time() - t0 + prev.get("wall_s", 0)
    energy = mon.energy_wh()
    if prev and energy is not None:
        energy = round(energy + prev["gpu_energy_wh"], 1)
    recs = [done[(t["id"], k)] for k in range(repeat) for t in ts if (t["id"], k) in done]
    probe_f = home() / "probe.json"
    extra_info = {
        "name": name, "label": cfg.get("label") or name, "date": datetime.now().isoformat(timespec="seconds"),
        # hand-picked questions are not comparable with a tier: kept apart in the report
        "ignis": __version__, "tier": "custom" if (ids or categories) else tier,
        "questions_fingerprint": tasks_fingerprint(ts),
        "config": {k: v for k, v in cfg.items() if k != "extra"} | {"extra": cfg.get("extra", []),
                                                                     "max_tokens": max_tokens,
                                                                     "base_url": None if proc else base_url},
        "model": ({k: model_entry[k] for k in ("id", "repo", "quant", "size_bytes", "facts")}
                  | ({"facts": {**model_entry["facts"], "name": family}} if family else {})) if model_entry else
        {"id": api_model or "remote", "quant": quant, "facts": {"name": family} if family else {}},
        "speed": speed, "wall_s": round(wall), "complete": len(recs) == n_all and not aborted["why"],
        "aborted": aborted["why"], "gpu_energy_wh": energy, "segments": prev.get("segments", 0) + 1, "vram_peak_mib": mon.vram_peak_mib(),
        "ram_min_free_gib": None if mon.min_ram_free > 1e8 else mon.min_ram_free,
        "placement": server.placement(rdir / "server.log") if proc else loaded,
        "server_app": app,
        "hardware": json.loads(probe_f.read_text(encoding="utf-8")) if probe_f.exists() else None,
    }
    summ = summarize(cfg, recs, ts, extra_info)
    thought = sum(1 for r in recs if r.get("reasoning_tokens_est"))
    if cfg.get("think") == "off" and thought:
        summ["warnings"] = [f"thinking was asked off, but the model still thought on {thought}/{len(recs)} answers: "
                            f"this server ignored the switch, so this is not a real 'thinking off' run"]
    (rdir / "summary.json").write_text(json.dumps(summ, indent=2, ensure_ascii=False), encoding="utf-8")
    return summ


def rescore(run_name: str | None = None) -> list[dict]:
    """Re-grade saved answers with the current grader (after a grader or question fix). No model call."""
    by_id = {t["id"]: t for t in tasks.load_all()}
    out = []
    for sf in sorted((home() / "runs").glob(f"{run_name or '*'}/summary.json")):
        af = sf.with_name("answers.jsonl")
        old = json.loads(sf.read_text(encoding="utf-8"))
        last = {}
        for l in af.read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                last[(r["id"], r.get("rep", 0))] = r
        recs = [r for r in last.values() if r["id"] in by_id]
        for r in recs:
            if not r.get("error") and r.get("response") not in (None, "", []):
                r["score"] = scoring.score(by_id[r["id"]], r["response"])
        af.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
        keep = {k: v for k, v in old.items() if k not in ("categories", "passed", "total", "score", "raw_rate", "ci95",
                                                         "median_s_per_question", "total_answer_time_s",
                                                         "mean_tokens_per_question", "cut_off", "errors",
                                                         "repeats")}
        ts = [by_id[i] for i in dict.fromkeys(r["id"] for r in recs)]
        keep["questions_fingerprint"] = tasks_fingerprint(ts)
        new = summarize(old.get("config", {}), recs, ts, keep)
        sf.write_text(json.dumps(new, indent=2, ensure_ascii=False), encoding="utf-8")
        out.append({"run": new["name"], "before": f"{old['passed']}/{old['total']}",
                    "after": f"{new['passed']}/{new['total']}", "score": new["score"]})
    return out


def speed_only(cfg: dict, base_url: str | None = None) -> dict:
    proc = None
    if not base_url:
        proc = server.start(cfg)
        base_url = f"http://127.0.0.1:{cfg.get('port', 8080)}"
    try:
        if proc is None:
            app = detect_app(base_url)["app"]
            return speed_test(Client(base_url, model=cfg.get("model") or "local"),
                              no_think=think_params(app, {"think": "off"}, True))
        return speed_test(Client(base_url))
    finally:
        if proc is not None:
            server.stop()


def short(s: dict) -> dict:
    return {"run": s["name"], "complete": s["complete"], "aborted": s["aborted"],
            "score": s["score"], "passed": f"{s['passed']}/{s['total']}", "repeats": s.get("repeats"),
            "ci95": s["ci95"],
            "by_category": {k: f"{v['passed']}/{v['total']}" for k, v in s["categories"].items() if v["total"]},
            "speed_tok_s": (s.get("speed") or {}).get("gen_tok_s"), "median_s_per_question": s["median_s_per_question"],
            "cut_off": s["cut_off"], "errors": s["errors"], "wall_min": round(s["wall_s"] / 60, 1),
            "vram_peak_mib": s["vram_peak_mib"], "server_app": (s.get("server_app") or {}).get("app"),
            **({"warnings": s["warnings"]} if s.get("warnings") else {})}


def _gpu_names() -> list[str]:
    if os.environ.get("IGNIS_NO_GPU_MONITOR"):
        return []
    try:
        from ignis.probe import _gpus
        return sorted(g.get("name") or "?" for g in _gpus())
    except Exception:
        return []


def resume_command(command: list[str] | None) -> str | None:
    """The saved command, ready to paste (`uv run ignis …`)."""
    if not command:
        return None
    import subprocess
    return "uv run " + subprocess.list2cmdline(command)


def list_runs() -> list[dict]:
    """Every run, including interrupted ones (no summary yet): those show how far they got and the command that
    resumes them (same command, same --name)."""
    out = []
    for d in sorted(p for p in (home() / "runs").glob("*") if p.is_dir()):
        f = d / "summary.json"
        try:
            if f.exists():
                out.append(short(json.loads(f.read_text(encoding="utf-8"))))
            elif (d / "answers.jsonl").exists():
                st = json.loads((d / "settings.json").read_text(encoding="utf-8")) if (d / "settings.json").exists() else {}
                n = sum(1 for l in (d / "answers.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
                total = st.get("questions_total")
                out.append({"run": d.name, "complete": False, "interrupted": True, "answers_saved": n,
                            "questions": total, "tier": st.get("tier"), "started": st.get("started"),
                            "gpus": st.get("gpus"), "resume": resume_command(st.get("command"))})
        except Exception as e:
            out.append({"run": d.name, "error": repr(e)})
    return out
