"""Shared helpers: data and storage paths, the state file (what Ignis installed), HTTP, output."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ignis import __version__

PACKAGE_DIR = Path(__file__).parent
REPO_DIR = PACKAGE_DIR.parent.parent
USER_AGENT = f"ignis/{__version__}"


DATA_DIR = "my-data"   # this user's folder in the repository: git ignores everything in it but its README
BIG = ("models", "engines", "downloads")   # the folders that may live on another disk (`ignis storage`)
CONFIG_FILE = "config.json"


def home() -> Path:
    """This user's data: profile, machine, runs, report, the agent's notes. `my-data/` in the repository (IGNIS_HOME
    replaces it: tests, CI). The big files may live elsewhere: see storage()."""
    env = os.environ.get("IGNIS_HOME")
    p = Path(env).expanduser() if env else REPO_DIR / DATA_DIR
    legacy = REPO_DIR / "workspace"  # the folder's name before 0.2: keep using it rather than lose a user's history
    if not env and legacy.is_dir() and not any((p / x).exists() for x in ("state.json", "profile.json", "runs", "notes.md")):
        p = legacy
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_config() -> dict:
    f = home() / CONFIG_FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save_config(cfg: dict) -> None:
    (home() / CONFIG_FILE).write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def storage() -> Path:
    """Where models, engines and downloads go: home() unless `ignis storage <folder>` chose another disk."""
    s = load_config().get("storage")
    p = Path(s).expanduser() if s else home()
    p.mkdir(parents=True, exist_ok=True)
    return p


def storages() -> list[Path]:
    """Every storage folder used so far (models downloaded before a move stay where they are and are still Ignis's)."""
    cfg = load_config()
    seen = []
    for x in [str(home()), *cfg.get("storage_history", []), cfg.get("storage")]:
        if x and Path(x).expanduser() not in seen:
            seen.append(Path(x).expanduser())
    return seen


def set_storage(path: str | None) -> dict:
    cfg = load_config()
    if path:
        p = Path(path).expanduser()
        if not p.is_absolute():
            raise SystemExit(f"storage: give a full path (e.g. D:\\ignis), not '{path}'")
        p.mkdir(parents=True, exist_ok=True)
        cfg["storage"] = str(p.resolve())
    else:
        cfg.pop("storage", None)
    hist = cfg.setdefault("storage_history", [])
    cur = str(storage_path(cfg))
    if cur not in hist:
        hist.append(cur)
    save_config(cfg)
    return cfg


def storage_path(cfg: dict) -> Path:
    return Path(cfg["storage"]).expanduser() if cfg.get("storage") else home()


def sub(name: str) -> Path:
    p = (storage() if name in BIG else home()) / name
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------- state ----

STATE_FILE = "state.json"


def load_state() -> dict:
    f = home() / STATE_FILE
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    return {"engines": {}, "models": {}, "server": None}


def save_state(state: dict) -> None:
    f = home() / STATE_FILE
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


@contextmanager
def state_tx():
    s = load_state()
    yield s
    save_state(s)


# ----------------------------------------------------------------- http ----

def http_get(url: str, headers: dict | None = None, timeout: float = 60) -> bytes:
    h = {"User-Agent": USER_AGENT}
    if "huggingface.co" in url and os.environ.get("HF_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['HF_TOKEN']}"
    if "api.github.com" in url and os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def http_json(url: str, payload: Any = None, timeout: float = 60, headers: dict | None = None) -> Any:
    h = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
    h.update(headers or {})
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:2000]
        raise RuntimeError(f"HTTP {e.code} from {url}: {body}") from None


def download(url: str, dest: Path, label: str = "") -> Path:
    """Resumable download (keeps a .part file), progress on stderr."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    done = part.stat().st_size if part.exists() else 0
    h = {"User-Agent": USER_AGENT}
    if "huggingface.co" in url and os.environ.get("HF_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['HF_TOKEN']}"
    if done:
        h["Range"] = f"bytes={done}-"
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=120) as r:
        if done and r.status != 206:  # server ignored the range: start over
            done = 0
            part.unlink(missing_ok=True)
        total = int(r.headers.get("Content-Length", 0)) + done
        t0, last, start = time.time(), 0.0, done
        with part.open("ab") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if time.time() - last > 2:
                    last = time.time()
                    speed = (done - start) / max(time.time() - t0, 1e-6)
                    pct = f"{100 * done / total:5.1f}%" if total else ""
                    eprint(f"  {label or dest.name}: {done / 2**30:6.2f} / {total / 2**30:.2f} GiB {pct} "
                           f"{speed / 2**20:6.1f} MiB/s")
    part.replace(dest)
    return dest


# --------------------------------------------------------------- output ----

def eprint(*a) -> None:
    print(*a, file=sys.stderr, flush=True)


def out(obj: Any, as_json: bool) -> None:
    """Every command can print JSON (for agents) or readable text (for humans)."""
    if as_json:
        print(json.dumps(obj, indent=2, ensure_ascii=False))
    elif isinstance(obj, str):
        print(obj)
    else:
        print(json.dumps(obj, indent=2, ensure_ascii=False))


def run(cmd: list[str], timeout: float = 20) -> str:
    """Run a probe command, return stdout ('' if missing or failing)."""
    if not shutil.which(cmd[0]):
        return ""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""


def gib(n: float) -> float:
    return round(n / 2**30, 2)
