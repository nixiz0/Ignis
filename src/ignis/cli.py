"""ignis — command line. Every command prints readable text, or JSON with --json (what agents should use)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from ignis.util import eprint, home, load_state, out, set_storage, storage, storages


SAMPLING_KEYS = ("temp", "top_p", "top_k", "min_p", "presence_penalty", "repeat_penalty")
SAMPLING_ALIASES = {"temperature": "temp", "repetition_penalty": "repeat_penalty", "top-p": "top_p",
                    "top-k": "top_k", "min-p": "min_p", "presence-penalty": "presence_penalty",
                    "repeat-penalty": "repeat_penalty"}


def _sampling(s: str | None) -> dict:
    """'temp=1.0,top_p=0.95,top_k=20' -> dict. Model-card spellings (temperature, repetition_penalty) are accepted;
    any other key is an error: a silently dropped setting would make the comparison unfair."""
    if not s:
        return {}
    d = {}
    for kv in re.split(r"[,;]", s):
        if not kv.strip():
            continue
        if "=" not in kv:
            raise SystemExit(f"--sampling: '{kv.strip()}' is not key=value (e.g. 'temp=0.7,top_p=0.8')")
        k, v = (x.strip() for x in kv.split("=", 1))
        k = SAMPLING_ALIASES.get(k.lower(), k.lower())
        if k not in SAMPLING_KEYS:
            raise SystemExit(f"--sampling: unknown key '{k}'. Accepted: {', '.join(SAMPLING_KEYS)} "
                             f"(temperature and repetition_penalty are translated)")
        try:
            d[k] = int(v) if k == "top_k" else float(v)
        except ValueError:
            raise SystemExit(f"--sampling: '{k}={v}' is not a number")
    return d


def _machine_key(p: dict) -> dict:
    """What matters for model choice, one field per fact (a driver update is not a new graphics card)."""
    gpus = p.get("gpus") or []
    return {"os": p["os"]["system"], "cpu": p["cpu"]["name"], "ram_gib": round(p["ram"]["total_gib"]),
            "gpu": [g.get("name") for g in gpus], "vram_gib": [g.get("vram_gib") for g in gpus],
            "gpu_driver": [g.get("driver") for g in gpus]}


def cmd_probe(a):
    """Probe, save, and compare with the previous probe. The last real change is kept (`last_change`) so a second
    probe does not hide it: earlier speed results may no longer hold after a new GPU, more RAM or a new driver."""
    import time
    from ignis.probe import probe, summary_text
    p = probe()
    p["probed_at"] = time.strftime("%Y-%m-%d %H:%M")
    f = home() / "probe.json"
    if f.exists():
        try:
            old = json.loads(f.read_text(encoding="utf-8"))
            before, now = _machine_key(old), _machine_key(p)
            last = old.get("probed_at") or time.strftime("%Y-%m-%d", time.localtime(f.stat().st_mtime))
            changed = {k: {"before": before[k], "now": now[k]} for k in now if before[k] != now[k]}
            p["since_last_probe"] = {"last": last, "changed": changed}
            p["last_change"] = ({"between": [last, p["probed_at"]], "changed": changed} if changed
                                else old.get("last_change"))
        except Exception:
            pass
    f.write_text(json.dumps(p, indent=2, ensure_ascii=False), encoding="utf-8")
    if a.json:
        return out(p, True)
    text = summary_text(p)
    if p.get("last_change"):
        lc = p["last_change"]
        text += f"\nChanged between {lc['between'][0]} and {lc['between'][1]}: " + ", ".join(lc["changed"])
    out(text, False)


def cmd_storage(a):
    if a.path or a.default:
        set_storage(None if a.default else a.path)
    import shutil
    d = shutil.disk_usage(storage())
    out({"data_folder": str(home()), "storage": str(storage()), "free_gib": round(d.free / 2**30, 1),
         "earlier_storages": [str(s) for s in storages() if s != storage()],
         "note": "Models, engines and downloads go to `storage`; everything else stays in `data_folder`. Files already "
                 "downloaded stay where they are and keep working."}, True)


def cmd_status(a):
    """Everything an agent needs to pick up where the last session stopped, in a few lines."""
    import shutil
    import time
    from ignis import bench
    h = home()
    rd = lambda f: json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    date = lambda f: time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime)) if f.exists() else None
    probe_d = rd(h / "probe.json")
    runs = bench.list_runs() if (h / "runs").exists() else []
    notes, journal, report = h / "notes.md", h / "journal.md", h / "report" / "index.html"
    last_session = None
    if journal.exists():
        heads = re.findall(r"^##\s+(\d{4}-\d{2}-\d{2}.*)$", journal.read_text(encoding="utf-8"), re.M)
        last_session = heads[-1].strip() if heads else None
    st = load_state()
    first = not any([probe_d, runs, notes.exists(), (h / "profile.json").exists(), st["models"]])
    models = [{"id": m["id"], "repo": m.get("repo"), "quant": m.get("quant"),
               "size_gib": round((m.get("size_bytes") or 0) / 2**30, 1), "file_exists": Path(m["path"]).exists(),
               "downloaded_by_ignis": m.get("downloaded_by_ignis", False)} for m in st["models"].values()]
    engines = [{"id": e["id"], "backend": e.get("backend"), "file_exists": Path(e.get("server") or "").exists(),
                "default": e["id"] == st.get("default_engine")} for e in st["engines"].values()]
    disk = shutil.disk_usage(storage())
    out({"first_time": first, "data_folder": str(h), "storage": str(storage()),
         "storage_free_gib": round(disk.free / 2**30, 1),
         "notes": str(notes) if notes.exists() else None,
         "journal": str(journal) if journal.exists() else None, "last_session": last_session,
         "profile": rd(h / "profile.json"),
         "machine": ({**_machine_key(probe_d), "probed_at": probe_d.get("probed_at") or date(h / "probe.json"),
                      "last_change": probe_d.get("last_change")} if probe_d else None),
         "runs": runs, "interrupted_runs": [r["run"] for r in runs if r.get("interrupted")],
         "report": str(report) if report.exists() else None, "report_built": date(report),
         "models": models, "engines": engines, "server": st.get("server")}, True)


def _probe_cached() -> dict:
    f = home() / "probe.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    from ignis.probe import probe
    p = probe()
    f.write_text(json.dumps(p, indent=2), encoding="utf-8")
    return p


def cmd_optimize(a):
    from ignis.optimize import findings
    fs = findings(_probe_cached())
    if a.json:
        out(fs, True)
    else:
        for f in fs:
            print(f"[{f['level']}] {f['title']}\n    why: {f['why']}\n    how: {f['how']}\n")


def cmd_hf(a):
    from ignis import hf
    if a.hf_cmd == "search":
        out(hf.search(a.query, a.limit, a.sort), True)
    elif a.hf_cmd == "files":
        out(hf.files(a.repo), True)
    elif a.hf_cmd == "card":
        text = hf.model_card(a.repo)
        hints = hf.sampling_hints(text)
        if a.json:
            out({"repo": a.repo, "chars_total": len(text), "truncated": len(text) > a.max_chars,
                 "sampling_lines": hints, "card": text[: a.max_chars]}, True)
        else:
            print(text[: a.max_chars])
            if len(text) > a.max_chars:
                print(f"\n[… card cut at {a.max_chars} of {len(text)} characters: --max-chars to read more]")
            print("\n--- sampling-related lines found anywhere in the card ---")
            print("\n".join(hints) or "(none: check the original model's card)")


def cmd_fit(a):
    from ignis import hf
    from ignis.fit import fit_source
    budget = _probe_cached()["budget"]
    if a.repo:
        rows = []
        for f in hf.files(a.repo):
            if f["kind"] != "model" or (a.file and a.file not in f["file"]):
                continue
            try:
                est = fit_source(hf.resolve_url(a.repo, f["parts"][0]), f["size_bytes"], budget, a.ctx, a.parallel)
                rows.append({"file": f["file"], "quant": f["quant"], "size_gib": f["size_gib"], **est})
            except Exception as e:
                rows.append({"file": f["file"], "error": repr(e)})
        out(rows, True)
    else:
        from ignis import models
        m = models.get(a.model)
        from ignis.fit import estimate
        out(estimate(m["size_bytes"], m["facts"], budget, a.ctx, a.parallel), True)


def cmd_engine(a):
    from ignis import engine
    if a.engine_cmd == "install":
        p = _probe_cached()
        backend = a.backend or p["backend"]["backend"]
        out(engine.install(backend, p["backend"].get("cuda_driver_max"), a.tag), True)
    elif a.engine_cmd == "register":
        out(engine.register(Path(a.path)), True)
    elif a.engine_cmd == "list":
        s = load_state()
        out({"default": s.get("default_engine"), "engines": s["engines"]}, True)
    elif a.engine_cmd == "help":
        print(engine.help_text(engine.get(a.engine)["server"]))


def cmd_models(a):
    from ignis import models
    if a.models_cmd == "pull":
        out(models.pull(a.repo, a.file), True)
    elif a.models_cmd == "register":
        out(models.register_local(a.path), True)
    elif a.models_cmd == "list":
        out(models.listing(), True)


def _config_from_args(a) -> dict:
    return {"model": a.model, "engine": getattr(a, "engine", None), "ctx": a.ctx, "parallel": a.parallel,
            "think": a.think, "reasoning_budget": a.reasoning_budget, "effort": a.effort,
            "sampling": _sampling(a.sampling), "extra": a.extra or [], "port": a.port}


def cmd_serve(a):
    from ignis import server
    if a.serve_cmd == "start":
        cfg = _config_from_args(a)
        server.start(cfg)
        out({"running": True, "url": f"http://127.0.0.1:{cfg['port']}", "model": a.model}, True)
    elif a.serve_cmd == "stop":
        server.stop()
        out({"running": False}, True)
    elif a.serve_cmd == "ollama":
        if not (a.model or a.from_model):
            raise SystemExit("give --model (a GGUF Ignis knows) or --from (an Ollama model)")
        import re
        cfg = _config_from_args(a)
        # hf.co/unsloth/Qwen3-8B-GGUF:Q4_K_M -> qwen3-8b-q4_k_m-ctx16384
        base = re.sub(r"-gguf", "", (a.model or a.from_model).split("/")[-1].lower())
        name = a.name or re.sub(r"[^a-z0-9._-]+", "-", base).strip("-") + f"-ctx{a.ctx}"
        p = server.ollama_modelfile(cfg, Path(a.output) if a.output else home() / f"Modelfile-{name}", a.from_model)
        out({"modelfile": str(p), "ollama_name": name, "next": f'ollama create {name} -f "{p}"'}, True)
    elif a.serve_cmd == "launcher":
        cfg = _config_from_args(a)
        p = server.launcher(cfg, Path(a.output) if a.output else home() / f"start-{a.model}")
        from ignis.util import state_tx
        with state_tx() as s:   # remembered so `uninstall` can rewrite it (moved files) or remove it
            s.setdefault("launchers", {})[str(p.resolve())] = cfg
        out({"launcher": str(p)}, True)
    elif a.serve_cmd == "status":
        out(load_state().get("server"), True)


def cmd_bench(a):
    from ignis import bench
    if a.bench_cmd == "run":
        cfg = _config_from_args(a)
        cfg["label"] = a.label
        res = bench.run(cfg, tier=a.tier, categories=a.categories, ids=a.ids, max_tokens=a.max_tokens,
                        base_url=a.base_url, api_model=a.api_model, run_name=a.name, repeat=a.repeat,
                        quant=a.quant, family=a.family)
        out(bench.short(res), True)
    elif a.bench_cmd == "list":
        out(bench.list_runs(), True)
    elif a.bench_cmd == "rescore":
        out(bench.rescore(a.run), True)
    elif a.bench_cmd == "speed":
        cfg = _config_from_args(a)
        out(bench.speed_only(cfg, base_url=a.base_url), True)


def cmd_judge(a):
    from ignis import judge
    if a.judge_cmd == "export":
        out(judge.export(), True)
    else:
        out(judge.import_scores(Path(a.file)), True)


def cmd_profile(a):
    f = home() / "profile.json"
    prof = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    if a.lang:
        prof["lang"] = a.lang
    if a.weights:
        from ignis.tasks import CATEGORIES
        w = {}
        for kv in re.split(r"[,;]", a.weights):
            if kv.strip():
                k, _, v = (x.strip() for x in kv.partition("="))
                try:
                    w[k] = float(v)
                except ValueError:
                    raise SystemExit(f"--weights: '{kv.strip()}' must be category=number (0-3)")
        bad = [k for k in w if k not in CATEGORIES]
        if bad:
            raise ValueError(f"unknown categories {bad}; valid: {', '.join(CATEGORIES)}")
        prof["weights"] = w
    if a.notes:
        prof["notes"] = a.notes
    if a.keep is not None:
        prof["keep"] = a.keep
    f.write_text(json.dumps(prof, indent=2, ensure_ascii=False), encoding="utf-8")
    out(prof, True)


def cmd_compare(a):
    from ignis import compare
    out(compare.analyse(a.tier), True)


def cmd_report(a):
    from ignis import report
    p = report.build(open_browser=not a.no_open, lang=a.lang)
    out({"report": str(p), "data": str(p.with_name("results.json"))}, True)


def cmd_cleanup(a):
    from ignis import models
    keep = [k for k in (a.keep or "").split(",") if k]
    res = models.cleanup(keep, apply=a.apply)
    if not a.apply:
        res["note"] = "dry run: nothing deleted. Re-run with --apply after the user confirmed."
    out(res, True)


def cmd_uninstall(a):
    from ignis import uninstall
    keep = [k.strip() for k in (a.keep or "").split(",") if k.strip()]
    out(uninstall.uninstall(keep, keep_data=a.keep_data, move_to=a.move_kept_to, apply=a.apply), True)


def cmd_selftest(a):
    from ignis.tasks import selftest
    r = selftest(a.only)
    if a.json:
        out(r, True)
    else:
        print(f"{r['ok']}/{r['total']} questions OK ({r['quick']} in the quick tier)")
        print("by category:", json.dumps(r["by_category"]))
        for f in r["failed"]:
            print(f"\nFAIL {f['id']} ({f['file']})")
            for e in f["errors"]:
                print("   -", e)
    return 1 if r["failed"] else 0


def cmd_tasks(a):
    from ignis.tasks import CATEGORIES, select
    ts = select(a.tier, a.categories)
    rows = [{"id": t["id"], "category": t["category"], "quick": bool(t.get("quick")), "lang": t.get("lang", "en"),
             "title": t["title"]} for t in ts]
    out(rows if a.json else "\n".join(f"{r['id']:<45} {'Q' if r['quick'] else ' '} {r['lang']}  {r['title']}"
                                      for r in rows) + f"\n\n{len(rows)} questions", a.json)
    if not a.json:
        print("categories:", ", ".join(CATEGORIES))


def _add_server_args(p, model_required=True):
    p.add_argument("--model", required=model_required, help="model id (see `ignis models list`)")
    p.add_argument("--engine", help="engine id (default: the last installed/registered)")
    p.add_argument("--ctx", type=int, default=16384, help="context per slot (default 16384)")
    p.add_argument("--parallel", type=int, default=1, help="parallel requests / server slots (default 1)")
    p.add_argument("--think", choices=["on", "off", "auto"], default="auto", help="reasoning mode")
    p.add_argument("--reasoning-budget", type=int, help="cap on thinking tokens (llama.cpp --reasoning-budget)")
    p.add_argument("--effort", help="reasoning effort for models that have levels (e.g. gpt-oss: low/medium/high)")
    p.add_argument("--sampling", help="model card settings, e.g. 'temp=1.0,top_p=0.95,top_k=20,presence_penalty=1.5'")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--extra", nargs=argparse.REMAINDER, help="extra llama-server args (last on the line)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ignis", description=__doc__)
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    sp = ap.add_subparsers(dest="cmd", required=True)

    sp.add_parser("probe", help="detect hardware").set_defaults(fn=cmd_probe)
    sp.add_parser("optimize", help="machine check-up: what could run faster").set_defaults(fn=cmd_optimize)

    p = sp.add_parser("hf", help="Hugging Face: search repos, list GGUF files, read a model card")
    hs = p.add_subparsers(dest="hf_cmd", required=True)
    x = hs.add_parser("search")
    x.add_argument("query")
    x.add_argument("--limit", type=int, default=20)
    x.add_argument("--sort", default="downloads", choices=["downloads", "likes", "lastModified", "trendingScore",
                                                            "createdAt"])
    x = hs.add_parser("files")
    x.add_argument("repo")
    x = hs.add_parser("card")
    x.add_argument("repo")
    x.add_argument("--max-chars", type=int, default=20000)
    p.set_defaults(fn=cmd_hf)

    p = sp.add_parser("fit", help="will it fit? (reads GGUF metadata remotely, no download)")
    p.add_argument("--repo")
    p.add_argument("--file", help="only files containing this text")
    p.add_argument("--model", help="an already registered model instead of --repo")
    p.add_argument("--ctx", type=int, default=16384)
    p.add_argument("--parallel", type=int, default=1)
    p.set_defaults(fn=cmd_fit)

    p = sp.add_parser("engine", help="llama.cpp: install / register / list")
    es = p.add_subparsers(dest="engine_cmd", required=True)
    x = es.add_parser("install")
    x.add_argument("--backend", choices=["cuda", "vulkan", "rocm", "cpu", "metal", "sycl"])
    x.add_argument("--tag", help="a specific llama.cpp release tag (default: latest with binaries)")
    x = es.add_parser("register")
    x.add_argument("path", help="llama-server executable or its folder")
    es.add_parser("list")
    x = es.add_parser("help")
    x.add_argument("--engine")
    p.set_defaults(fn=cmd_engine)

    p = sp.add_parser("models", help="pull / register / list models")
    ms = p.add_subparsers(dest="models_cmd", required=True)
    x = ms.add_parser("pull")
    x.add_argument("repo")
    x.add_argument("file", help="file name as shown by `hf files` (split models: the name without -0000N-of-)")
    x = ms.add_parser("register")
    x.add_argument("path")
    ms.add_parser("list")
    p.set_defaults(fn=cmd_models)

    p = sp.add_parser("serve", help="run a model (llama-server) or write a launcher script")
    ss = p.add_subparsers(dest="serve_cmd", required=True)
    _add_server_args(ss.add_parser("start"))
    x = ss.add_parser("launcher")
    _add_server_args(x)
    x.add_argument("--output")
    x = ss.add_parser("ollama", help="write an Ollama Modelfile (context length + card sampling)")
    _add_server_args(x, model_required=False)
    x.add_argument("--from", dest="from_model",
                   help="an Ollama model instead of --model (e.g. qwen3:8b or hf.co/<repo>:<quant>)")
    x.add_argument("--name", help="name for `ollama create` (default: derived from the model and context)")
    x.add_argument("--output")
    ss.add_parser("stop")
    ss.add_parser("status")
    p.set_defaults(fn=cmd_serve)

    p = sp.add_parser("bench", help="benchmark a model configuration")
    bs = p.add_subparsers(dest="bench_cmd", required=True)
    x = bs.add_parser("run")
    _add_server_args(x, model_required=False)
    x.add_argument("--tier", choices=["quick", "full"], default="quick")
    x.add_argument("--categories", nargs="*")
    x.add_argument("--ids", nargs="*")
    x.add_argument("--max-tokens", type=int, default=8192, help="output budget per answer, thinking included")
    x.add_argument("--label", help="human name shown in the report")
    x.add_argument("--name", help="run folder name (default: model+mode+tier)")
    x.add_argument("--base-url", help="benchmark an already running OpenAI-compatible server (Ollama, LM Studio…)")
    x.add_argument("--api-model", help="model name to send to that server")
    x.add_argument("--quant", help="with --base-url: the quantization served (e.g. Q4_K_M), for studies")
    x.add_argument("--family", help="with --base-url: the base model name (e.g. 'Qwen3 8B'), groups runs in studies")
    x.add_argument("--repeat", type=int, default=3,
                   help="answer each question N times and average (default 3: smooths sampling luck); "
                        "raising it on an existing run adds only the missing repeats")
    x = bs.add_parser("speed")
    _add_server_args(x, model_required=False)
    x.add_argument("--base-url")
    bs.add_parser("list")
    x = bs.add_parser("rescore", help="re-grade saved answers with the current grader (no model call)")
    x.add_argument("run", nargs="?", help="run name (default: every run)")
    p.set_defaults(fn=cmd_bench)

    p = sp.add_parser("judge", help="blind grading of writing answers by your agent")
    js = p.add_subparsers(dest="judge_cmd", required=True)
    js.add_parser("export")
    x = js.add_parser("import")
    x.add_argument("file")
    p.set_defaults(fn=cmd_judge)

    p = sp.add_parser("compare", help="what matters: quantization and reasoning effects per task (paired stats)")
    p.add_argument("--tier", choices=["quick", "full"])
    p.set_defaults(fn=cmd_compare)

    p = sp.add_parser("profile", help="the user's needs: language, category weights, notes")
    p.add_argument("--lang", choices=["en", "fr"], help="report language")
    p.add_argument("--weights", help="importance per category, e.g. 'code=3,tools=2,summary=1,knowledge=0'")
    p.add_argument("--notes", help="free text: what the user wants the model for")
    p.add_argument("--keep", type=int, help="how many models the user wants to keep at the end")
    p.set_defaults(fn=cmd_profile)

    p = sp.add_parser("report", help="build the HTML report from every run")
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--lang", choices=["en", "fr"])
    p.set_defaults(fn=cmd_report)

    p = sp.add_parser("cleanup", help="delete downloaded models except the kept ones (dry run by default)")
    p.add_argument("--keep", help="comma-separated model ids to keep")
    p.add_argument("--apply", action="store_true", help="really delete (only after the user confirmed)")
    p.set_defaults(fn=cmd_cleanup)

    p = sp.add_parser("uninstall", help="remove what Ignis installed, keep what you choose (dry run by default)")
    p.add_argument("--keep", help="comma-separated model and engine ids to keep (ids from `status`)")
    p.add_argument("--keep-data", action="store_true", help="keep notes, journal, results and report (my-data)")
    p.add_argument("--move-kept-to", help="a folder outside Ignis: kept files inside the Ignis folder move there "
                                          "(launchers follow), so the Ignis folder can be deleted")
    p.add_argument("--apply", action="store_true", help="really do it (only after the user confirmed)")
    p.set_defaults(fn=cmd_uninstall)

    p = sp.add_parser("selftest", help="check every question: reference answers pass, wrong answers fail")
    p.add_argument("--only", help="a task id fragment or a file name")
    p.set_defaults(fn=cmd_selftest)

    p = sp.add_parser("tasks", help="list the questions")
    p.add_argument("--tier", choices=["quick", "full"], default="full")
    p.add_argument("--categories", nargs="*")
    p.set_defaults(fn=cmd_tasks)

    p = sp.add_parser("status", help="where things stand: notes, machine, runs, report, installed models")
    p.set_defaults(fn=cmd_status)

    p = sp.add_parser("storage", help="where models and engines go (another disk); shown when called without a path")
    p.add_argument("path", nargs="?", help="a folder with room, e.g. D:\\ignis")
    p.add_argument("--default", action="store_true", help="back to my-data/ in this folder")
    p.set_defaults(fn=cmd_storage)

    a = ap.parse_args(argv)
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass
    try:
        return a.fn(a) or 0
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        eprint(f"error: {e}")
        if a.json:
            print(json.dumps({"error": str(e)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
