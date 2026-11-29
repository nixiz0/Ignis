"""Uninstall: remove what Ignis put on this machine and keep what the user chooses. Dry run unless apply=True.

Ignis deletes only what it owns: models it downloaded into its own folders, engines it installed, its downloads, its
data folder and the launchers it wrote. Files the user registered are never touched. Kept models and engines inside
the Ignis folder can be moved out (`move_to`) so they survive the folder's deletion; launchers are rewritten to match.

What Ignis cannot remove while it runs (the project's .venv, uv's Python and cache, uv itself, this folder) is listed
under `after`, with the command to run once Ignis has exited. Ollama / LM Studio entries are not Ignis files: the
agent removes them from the list in notes.md (Setup)."""

from __future__ import annotations

import os
import platform
import shutil
import sys
from pathlib import Path

from ignis import models
from ignis.util import BIG, REPO_DIR, gib, home, load_state, run, save_state, storages

ALWAYS_KEPT = {"README.md", ".gitkeep"}   # tracked by git: the folder stays a valid, empty my-data/


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    total = 0
    for root, _, files in os.walk(p):
        for f in files:
            try:
                total += (Path(root) / f).stat().st_size
            except OSError:
                pass
    return total


def _inside(p, root) -> bool:
    try:
        Path(p).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def _engine_root(e: dict, roots: list[Path]) -> Path | None:
    """The folder Ignis extracted a managed engine into (<storage>/engines/<id>), or None if it is not Ignis's."""
    if not e.get("managed_by_ignis") or not e.get("server"):
        return None
    srv = Path(e["server"]).resolve()
    for r in roots:
        base = (r / "engines").resolve()
        try:
            rel = srv.relative_to(base)
        except ValueError:
            continue
        if len(rel.parts) > 1:
            return base / rel.parts[0]
    return None


def _resolve_keep(keep: list[str], s: dict) -> tuple[set, set]:
    kmodels, kengines = set(), set()
    for k in keep:
        if k in s["engines"]:
            kengines.add(k)
            continue
        try:
            kmodels.add(models.get(k)["id"])
        except KeyError:
            raise SystemExit(f"--keep: '{k}' is neither a model nor an engine. Models: {', '.join(s['models']) or 'none'}"
                             f"; engines: {', '.join(s['engines']) or 'none'}")
    return kmodels, kengines


def _after() -> list[dict]:
    """What only the agent (or the user) can remove, after this command has exited, with how."""
    win = sys.platform == "win32"
    rm = (lambda p: f'Remove-Item -Recurse -Force "{p}"') if win else (lambda p: f'rm -rf "{p}"')
    items = []
    venv = REPO_DIR / ".venv"
    if venv.exists():
        items.append({"what": "venv", "path": str(venv), "gib": gib(_size(venv)), "command": rm(venv),
                      "note": "this project's Python environment (recreated by the next `uv run`)"})
    py_dir = run(["uv", "python", "dir"]).strip()
    base = Path(sys.base_prefix)
    if py_dir and _inside(base, py_dir):
        ver = platform.python_version()
        items.append({"what": "python", "path": str(base), "version": ver, "gib": gib(_size(base)),
                      "command": f"uv python uninstall {ver}",
                      "note": "the Python uv downloaded; other projects that use uv may share it"})
    else:
        items.append({"what": "python", "path": str(base), "managed_by_uv": False, "command": None,
                      "note": "a Python that was on this machine before Ignis: leave it"})
    cache = run(["uv", "cache", "dir"]).strip()
    if cache and Path(cache).exists():
        items.append({"what": "uv_cache", "path": cache, "gib": gib(_size(Path(cache))), "command": "uv cache clean",
                      "note": "packages uv keeps for every project on this machine"})
    uv = shutil.which("uv")
    if uv:
        uvp = Path(uv)
        standalone = uvp.parent.resolve() == (Path.home() / ".local" / "bin").resolve()
        tools = run(["uv", "tool", "dir"]).strip()
        exe = ".exe" if win else ""
        items.append({"what": "uv", "path": str(uvp),
                      "command": "; ".join(rm(uvp.parent / f"{n}{exe}") for n in ("uv", "uvx", "uvw")
                                           if (uvp.parent / f"{n}{exe}").exists()) if standalone else None,
                      "note": ("installed by uv's own installer: remove the binaries after `uv python uninstall` and "
                               "`uv cache clean`" + (f"; `{tools}` holds programs installed with `uv tool`, "
                                                     "check it is empty first" if tools and Path(tools).exists() and
                                                     any(Path(tools).iterdir()) else ""))
                              if standalone else
                              "installed another way: uninstall it the same way (winget uninstall astral-sh.uv, brew "
                              "uninstall uv, pip uninstall uv…)"})
    items.append({"what": "ignis_folder", "path": str(REPO_DIR), "gib": gib(_size(REPO_DIR)), "command": rm(REPO_DIR),
                  "note": "this folder (code, .venv, my-data): last, from outside it, once terminals and editors "
                          "opened in it are closed"})
    return items


def uninstall(keep: list[str] | None = None, keep_data: bool = False, move_to: str | None = None,
              apply: bool = False, after: bool = True) -> dict:
    s = load_state()
    kmodels, kengines = _resolve_keep(keep or [], s)
    roots = storages()
    h = home()
    dest = Path(move_to).expanduser() if move_to else None
    if dest and (not dest.is_absolute() or _inside(dest, REPO_DIR)):
        raise SystemExit(f"--move-kept-to: give a full path outside the Ignis folder (e.g. a Documents folder), "
                         f"not '{move_to}'")
    remove, keep_out, left, warnings, moves = [], [], [], [], []

    def add(kind, path, ident=None, size=None):
        p = Path(path)
        if p.exists():
            remove.append({"kind": kind, "id": ident, "path": str(p), "bytes": _size(p) if size is None else size})

    for mid, m in s["models"].items():
        owned = m.get("downloaded_by_ignis") and all(models._inside_ignis_models(p) for p in m["parts"])
        if mid in kmodels:
            keep_out.append({"kind": "model", "id": mid, "path": m["path"], "ignis_owned": bool(owned),
                             "inside_ignis_folder": _inside(m["path"], REPO_DIR)})
        elif owned:
            remove.append({"kind": "model", "id": mid, "path": m["path"], "parts": m["parts"],
                           "bytes": sum(Path(p).stat().st_size for p in m["parts"] if Path(p).exists())})
        else:
            left.append({"kind": "model", "id": mid, "path": m["path"], "why": "your own file (registered)"})
    for eid, e in s["engines"].items():
        root = _engine_root(e, roots)
        if eid in kengines:
            keep_out.append({"kind": "engine", "id": eid, "path": str(root or e.get("server")),
                             "ignis_owned": root is not None, "inside_ignis_folder": _inside(root or e["server"], REPO_DIR)})
        elif root:
            add("engine", root, eid)
        else:
            left.append({"kind": "engine", "id": eid, "path": e.get("server"), "why": "your own build (registered)"})
    for r in roots:
        add("downloads", r / "downloads")

    kept_ok = lambda mid: mid in kmodels or not (s["models"].get(mid) or {}).get("downloaded_by_ignis")
    eng_ok = lambda eid: eid in kengines or (eid in s["engines"] and not s["engines"][eid].get("managed_by_ignis"))
    kept_launchers = {}
    for path, cfg in (s.get("launchers") or {}).items():
        if not Path(path).exists() or (not keep_data and _inside(path, h)):
            continue
        try:
            mid = models.get(cfg["model"])["id"]
        except KeyError:
            mid = None
        eid = cfg.get("engine") or s.get("default_engine")
        if mid and kept_ok(mid) and eid and eng_ok(eid):
            kept_launchers[path] = cfg
        else:
            add("launcher", path)

    anything_kept = bool(kmodels or kengines)
    if not keep_data:
        # never delete, with the data, a user's file or a kept file that happens to sit in my-data/
        protected = [x["path"] for x in left] + [k["path"] for k in keep_out if not (dest and k["ignis_owned"])]
        for child in h.iterdir():
            if child.name in ALWAYS_KEPT or (child.name in BIG and h in roots):
                continue
            if anything_kept and child.name in ("state.json", "config.json"):
                continue   # pruned to the kept models / engines below
            hold = [p for p in protected if p and _inside(p, child)]
            if hold:
                warnings.append(f"{child} holds {', '.join(hold)}: left in place")
                continue
            add("data", child)

    for k in keep_out:
        if k["inside_ignis_folder"] and k["ignis_owned"]:
            if dest:
                moves.append({"kind": k["kind"], "id": k["id"], "from": k["path"]})
            else:
                warnings.append(f"{k['kind']} {k['id']} is inside the Ignis folder: deleting that folder deletes it "
                                f"too. Keep the folder, or add --move-kept-to <folder> to move it out first.")
    if kmodels and not (kengines or any(eng_ok(e) for e in s["engines"])):
        warnings.append("models kept without a llama.cpp engine: fine for Ollama / LM Studio (import them there), "
                        "but no launcher can start them")
    if s.get("server"):
        warnings.append("an Ignis llama-server is running: it is stopped first")

    res = {"applied": apply, "remove": [{k: v for k, v in x.items() if k != "parts"} | {"gib": gib(x["bytes"])}
                                        for x in remove],
           "freed_gib": gib(sum(x["bytes"] for x in remove)), "keep": keep_out, "move_to": str(dest) if dest else None,
           "move": moves, "launchers_kept": list(kept_launchers), "left_alone": left, "warnings": warnings,
           "keep_data": keep_data}
    if apply:
        _apply(s, remove, moves, dest, kmodels, kengines, kept_launchers, roots, keep_data or anything_kept)
    if after:
        res["after"] = _after()
    res["note"] = ("dry run: nothing deleted. Show `remove`, `keep`, `move` and `after` to the user; re-run with "
                   "--apply after their yes." if not apply else
                   "done. `after` lists what remains outside Ignis's reach: run those commands only with the user's "
                   "yes, the Ignis folder last.")
    for x in res["remove"]:
        x.pop("bytes", None)
    return res


def _apply(s, remove, moves, dest, kmodels, kengines, kept_launchers, roots, keep_state):
    from ignis import server
    if s.get("server"):
        server.stop()
        s = load_state()
    for mv in moves:   # kept files leave the Ignis folder: they become the user's own (cleanup never touches them)
        if mv["kind"] == "model":
            m = s["models"][mv["id"]]
            new = []
            for p in m["parts"]:
                to = dest / "models" / Path(p).parent.name / Path(p).name
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(p, to)
                new.append(str(to))
            m.update(path=new[0], parts=new, downloaded_by_ignis=False)
            mv["to"] = new[0]
        else:
            e = s["engines"][mv["id"]]
            root = Path(mv["from"])
            to = dest / "engines" / root.name
            to.parent.mkdir(parents=True, exist_ok=True)
            srv_rel = Path(e["server"]).resolve().relative_to(root.resolve())
            shutil.move(str(root), to)
            e.update(server=str(to / srv_rel), managed_by_ignis=False)
            mv["to"] = str(to)
    removed_models = {x["id"] for x in remove if x["kind"] == "model"}
    removed_engines = {x["id"] for x in remove if x["kind"] == "engine"}
    for mid in removed_models:
        s["models"].pop(mid, None)
    for eid in removed_engines:
        s["engines"].pop(eid, None)
    if s.get("default_engine") not in s["engines"]:
        s["default_engine"] = next(iter(kengines & set(s["engines"])), None) or next(iter(s["engines"]), None)
    s["launchers"] = kept_launchers
    s["server"] = None
    save_state(s)
    for path, cfg in kept_launchers.items():   # the paths inside may have moved
        server.launcher(cfg, Path(path))
    for x in remove:
        if x["kind"] == "model":
            for p in x["parts"]:
                Path(p).unlink(missing_ok=True)
            continue
        p = Path(x["path"])
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)
    if not keep_state:
        (home() / "state.json").unlink(missing_ok=True)
    for r in roots:   # empty folders Ignis made (never a folder that still holds anything)
        for b in BIG:
            d = r / b
            if d.is_dir():
                for sub_d in sorted((x for x in d.rglob("*") if x.is_dir()), key=lambda x: len(x.parts), reverse=True):
                    try:
                        sub_d.rmdir()
                    except OSError:
                        pass
                try:
                    d.rmdir()
                except OSError:
                    pass
        if r.resolve() != home().resolve():
            try:
                r.rmdir()
            except OSError:
                pass
