"""Models: download from Hugging Face or register files already on disk. Every model Ignis downloads is recorded,
so cleanup can delete exactly those files and never anything else."""

from __future__ import annotations

import re
from pathlib import Path

from ignis import hf
from ignis.gguf import model_facts, read_metadata
from ignis.util import download, load_state, state_tx, storages, sub


def model_id(file: str) -> str:
    name = Path(file).name
    name = re.sub(r"-\d{5}-of-\d{5}", "", name)
    return re.sub(r"\.gguf$", "", name, flags=re.I).lower()


def pull(repo: str, file: str) -> dict:
    """`file` = a model entry from `hf files` (split models: give the name without -0000N-of-0000M)."""
    entries = [f for f in hf.files(repo) if f["file"] == file or f["file"].endswith("/" + file)]
    if not entries:
        raise RuntimeError(f"{file} not found in {repo}; list the real files with `ignis hf files {repo}`")
    e = entries[0]
    dest_dir = sub("models") / repo.replace("/", "__")
    paths = []
    for part in e["parts"]:
        dest = dest_dir / Path(part).name
        if not dest.exists():
            download(hf.resolve_url(repo, part), dest)
        paths.append(str(dest))
    return _register(paths, repo=repo, quant=e["quant"], downloaded=True)


def register_local(path: str) -> dict:
    p = Path(path)
    parts = sorted(p.parent.glob(re.sub(r"-00001-of-(\d{5})", r"-*-of-\1", p.name))) if "-00001-of-" in p.name \
        else [p]
    if not parts or not parts[0].exists():
        raise FileNotFoundError(path)
    m = hf.QUANT_RE.search(p.name)
    return _register([str(x) for x in parts], repo=None, quant=m.group(1).upper() if m else None, downloaded=False)


def _inside_ignis_models(path: str) -> bool:
    """True if the file is inside a models folder of Ignis (the current storage or an earlier one)."""
    f = Path(path).resolve()
    for root in [sub("models"), *(s / "models" for s in storages())]:
        try:
            f.relative_to(root.resolve())
            return True
        except ValueError:
            pass
    return False


def _register(paths: list[str], repo: str | None, quant: str | None, downloaded: bool) -> dict:
    """Ownership is decided by the path: only a file Ignis downloaded into its own models folder can ever be
    deleted. Two different files with the same name get two ids (never one entry pointing at the wrong file)."""
    facts = model_facts(read_metadata(paths[0]))
    same = lambda m: m and Path(m["path"]).resolve() == Path(paths[0]).resolve()
    with state_tx() as s:
        base = mid = model_id(paths[0])
        n = 2
        while s["models"].get(mid) and not same(s["models"][mid]):
            mid, n = f"{base}-{n}", n + 1
        old = s["models"].get(mid)
        owned = downloaded or bool(old and old.get("downloaded_by_ignis"))
        entry = {"id": mid, "path": paths[0], "parts": paths, "repo": repo or (old or {}).get("repo"), "quant": quant,
                 "size_bytes": sum(Path(x).stat().st_size for x in paths),
                 "downloaded_by_ignis": owned and all(_inside_ignis_models(x) for x in paths), "facts": facts}
        s["models"][mid] = entry
    return entry


def get(mid: str) -> dict:
    models = load_state()["models"]
    if mid in models:
        return models[mid]
    hits = [m for k, m in models.items() if mid.lower() in k]
    if len(hits) == 1:
        return hits[0]
    raise KeyError(f"model '{mid}' not found (or ambiguous). Known: {', '.join(models) or 'none'}")


def listing() -> list[dict]:
    return [{"id": m["id"], "quant": m["quant"], "size_gib": round(m["size_bytes"] / 2**30, 2),
             "repo": m["repo"], "downloaded_by_ignis": m.get("downloaded_by_ignis", False),
             "moe": m["facts"].get("moe"), "path": m["path"]} for m in load_state()["models"].values()]


def cleanup(keep: list[str], apply: bool = False) -> dict:
    """Delete models Ignis downloaded that are not in `keep`. Dry run unless apply=True.
    Files the user registered themselves are never deleted, only forgotten if asked."""
    s = load_state()
    keep_ids = {get(k)["id"] for k in keep}
    delete, kept, untouched = [], [], []
    for mid, m in s["models"].items():
        if mid in keep_ids:
            kept.append(mid)
        elif m.get("downloaded_by_ignis") and all(_inside_ignis_models(p) for p in m["parts"]):
            delete.append(m)
        else:
            untouched.append(mid)
    freed = sum(m["size_bytes"] for m in delete)
    if apply:
        for m in delete:
            for p in m["parts"]:
                Path(p).unlink(missing_ok=True)
            try:
                Path(m["path"]).parent.rmdir()  # only if empty
            except OSError:
                pass
        with state_tx() as st:
            for m in delete:
                st["models"].pop(m["id"], None)
    return {"applied": apply, "delete": [m["id"] for m in delete],
            "files_deleted" if apply else "files_to_delete": [p for m in delete for p in m["parts"]], "keep": kept,
            "not_downloaded_by_ignis_left_alone": untouched, "freed_gib": round(freed / 2**30, 2)}
