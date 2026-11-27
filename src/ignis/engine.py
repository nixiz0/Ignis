"""llama.cpp engine: download the right official build for this machine, or register one already installed.
Ollama / LM Studio / any OpenAI-compatible server can be benchmarked too (bench --base-url), just not installed here."""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

from ignis.util import download, eprint, http_json, state_tx, sub

RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10"
EXE = "llama-server.exe" if sys.platform == "win32" else "llama-server"


def _os_tag() -> str:
    return "win" if sys.platform == "win32" else "macos" if sys.platform == "darwin" else "ubuntu"


def _arch() -> str:
    m = platform.machine().lower()
    return "arm64" if m in ("arm64", "aarch64") else "x64"


def _ver(s: str) -> tuple:
    return tuple(int(x) for x in s.split("."))


def pick_assets(assets: list[str], backend: str, cuda_max: str | None = None) -> list[str]:
    """Choose the build (and CUDA runtime on Windows) matching OS, CPU arch and backend. Pure function: tested."""
    os_tag, arch = _os_tag(), _arch()
    cands = [a for a in assets if a.startswith("llama-") and f"-bin-{os_tag}-" in a and arch in a]
    if os_tag == "macos":
        cands = [a for a in cands if re.search(rf"-bin-macos-{arch}\.", a)]
        return cands[:1]

    def is_plain(a):
        return re.search(rf"-bin-{os_tag}-(?:cpu-)?{arch}\.", a) is not None

    if backend == "cpu":
        return [a for a in cands if is_plain(a)][:1]
    if backend == "cuda":
        cuda = []
        for a in cands:
            m = re.search(r"-cuda-([\d.]+)-", a)
            if m and (not cuda_max or _ver(m.group(1))[:2] <= _ver(cuda_max)[:2]):
                cuda.append((_ver(m.group(1)), a))
        if not cuda:
            return pick_assets(assets, "vulkan")
        best_v, best = max(cuda)
        out = [best]
        if os_tag == "win":  # Windows CUDA builds need the CUDA runtime DLLs shipped as a separate zip
            v = ".".join(str(x) for x in best_v)
            out += [a for a in assets if a.startswith("cudart-") and f"cuda-{v}-{arch}" in a and "-win-" in a]
        return out
    key = {"vulkan": "-vulkan-", "rocm": "-rocm-", "hip": "-rocm-", "sycl": "-sycl-"}.get(backend, f"-{backend}-")
    hit = [a for a in cands if key in a]
    return hit[:1] or pick_assets(assets, "vulkan" if backend != "vulkan" else "cpu")


def latest_release() -> dict:
    for rel in http_json(RELEASES):
        if len(rel.get("assets", [])) > 10:
            return rel
    raise RuntimeError("no llama.cpp release with binaries found")


def _extract(archive: Path, dest: Path) -> None:
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
    else:
        with tarfile.open(archive) as t:
            t.extractall(dest, filter="data")


def install(backend: str, cuda_max: str | None = None, tag: str | None = None) -> dict:
    rel = latest_release() if not tag else http_json(
        f"https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{tag}")
    names = {a["name"]: a["browser_download_url"] for a in rel["assets"]}
    chosen = pick_assets(list(names), backend, cuda_max)
    if not chosen:
        raise RuntimeError(f"no {backend} build for this OS/arch in {rel['tag_name']}")
    dest = sub("engines") / f"llama.cpp-{rel['tag_name']}-{backend}"
    dl = sub("downloads")
    for name in chosen:
        eprint(f"downloading {name}")
        _extract(download(names[name], dl / name), dest)
        (dl / name).unlink(missing_ok=True)
    servers = list(dest.rglob(EXE))
    if not servers:
        raise RuntimeError(f"{EXE} not found after extracting {chosen}")
    server = servers[0]
    if sys.platform == "win32":  # cudart DLLs must sit next to the executable
        for dll in dest.glob("*.dll"):
            if dll.parent != server.parent:
                shutil.move(str(dll), server.parent / dll.name)
    else:
        for f in server.parent.iterdir():
            if f.is_file() and f.name.startswith("llama-"):
                f.chmod(0o755)
    return register(server, managed=True, backend=backend, tag=rel["tag_name"], assets=chosen)


def version_of(server: Path) -> str:
    try:
        r = subprocess.run([str(server), "--version"], capture_output=True, text=True, timeout=30,
                           cwd=server.parent, errors="replace")
        txt = r.stdout + r.stderr
        m = re.search(r"version:.*", txt)
        return m.group(0) if m else txt.strip().splitlines()[-1] if txt.strip() else "?"
    except Exception as e:
        return f"error: {e}"


def register(server: Path, managed: bool = False, backend: str | None = None, tag: str | None = None,
             assets: list | None = None) -> dict:
    server = Path(server)
    if server.is_dir():
        server = server / EXE
    if not server.exists():
        raise FileNotFoundError(server)
    ver = version_of(server)
    if backend is None:
        names = " ".join(p.name.lower() for p in server.parent.iterdir())
        backend = "cuda" if "cuda" in names else "vulkan" if "vulkan" in names else \
            "rocm" if ("hip" in names or "rocm" in names) else "metal" if sys.platform == "darwin" else "cpu"
    eid = f"llama.cpp-{tag or re.sub(r'[^0-9]', '', ver.split('build')[-1].split(',')[0]) or 'local'}-{backend}"
    entry = {"id": eid, "server": str(server), "backend": backend, "version": ver, "tag": tag,
             "managed_by_ignis": managed, "assets": assets or []}
    with state_tx() as s:
        s["engines"][eid] = entry
        s["default_engine"] = eid
    return entry


def get(engine_id: str | None = None) -> dict:
    from ignis.util import load_state
    s = load_state()
    eid = engine_id or s.get("default_engine")
    if not eid or eid not in s["engines"]:
        raise RuntimeError("no llama.cpp engine: run `ignis engine install` or `ignis engine register PATH`")
    return s["engines"][eid]


def help_text(server: str) -> str:
    """`llama-server --help`: flags change between builds, the agent checks here before using one."""
    r = subprocess.run([server, "--help"], capture_output=True, text=True, timeout=30, errors="replace",
                       cwd=Path(server).parent)
    return r.stdout + r.stderr
