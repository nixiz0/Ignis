"""Start / stop llama-server with Ignis's defaults. Flags are checked against the build's own --help, because
llama.cpp renames options between releases."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from ignis import engine, models
from ignis.util import http_json, load_state, state_tx, sub

DEFAULT_PORT = 8080
_help_cache: dict[str, str] = {}


def _has(server: str, flag: str) -> bool:
    if server not in _help_cache:
        _help_cache[server] = engine.help_text(server)
    return flag in _help_cache[server]


def build_cmd(cfg: dict) -> list[str]:
    """cfg: model, engine?, ctx, parallel, think (on/off/auto), reasoning_budget?, sampling{}, extra[], port."""
    eng = engine.get(cfg.get("engine"))
    m = models.get(cfg["model"])
    srv = eng["server"]
    cmd = [srv, "-m", m["path"], "--port", str(cfg.get("port", DEFAULT_PORT)), "--host", "127.0.0.1",
           "-c", str(cfg.get("ctx", 16384) * cfg.get("parallel", 1)), "-np", str(cfg.get("parallel", 1)),
           "--jinja", "--metrics"]
    if _has(srv, "--flash-attn"):
        cmd += ["-fa", "on"]
    if _has(srv, "--cache-ram"):
        cmd += ["--cache-ram", "0"]  # no RAM prompt cache: saves up to 8 GiB, answers unchanged
    if _has(srv, "--fit"):
        cmd += ["--fit", "on"]  # automatic GPU/RAM placement (MoE experts go to RAM first)
    think = cfg.get("think", "auto")
    if think in ("on", "off") and _has(srv, "--reasoning "):
        cmd += ["--reasoning", think]
    elif think == "off" and _has(srv, "--reasoning-budget"):
        cmd += ["--reasoning-budget", "0"]
    if cfg.get("reasoning_budget") is not None and think != "off" and _has(srv, "--reasoning-budget"):
        cmd += ["--reasoning-budget", str(cfg["reasoning_budget"])]
    if cfg.get("effort") and _has(srv, "--reasoning-effort"):
        cmd += ["--reasoning-effort", cfg["effort"]]
    flag = {"temp": "--temp", "top_p": "--top-p", "top_k": "--top-k", "min_p": "--min-p",
            "presence_penalty": "--presence-penalty", "repeat_penalty": "--repeat-penalty"}
    for k, v in (cfg.get("sampling") or {}).items():
        if k in flag:
            cmd += [flag[k], str(v)]
    if cfg.get("timeout_s") and _has(srv, "--timeout"):
        cmd += ["--timeout", str(cfg["timeout_s"])]
    cmd += [str(x) for x in cfg.get("extra", [])]
    return cmd


def port_free(port: int) -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def start(cfg: dict, log_path: Path | None = None, wait_s: int = 900) -> subprocess.Popen:
    stop()
    # Never talk to someone else's server: if the port is taken (the user's own llama-server, Ollama…), move on to
    # the next free port, otherwise the health check would pass on the wrong server and test the wrong model.
    port = cfg.get("port", DEFAULT_PORT)
    while not port_free(port):
        port += 1
    cfg["port"] = port
    cmd = build_cmd(cfg)
    log_path = log_path or sub("logs") / "server.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logf = open(log_path, "w", encoding="utf-8", errors="replace")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    proc = subprocess.Popen(cmd, cwd=Path(cmd[0]).parent, stdout=logf, stderr=subprocess.STDOUT,
                            creationflags=flags, start_new_session=sys.platform != "win32")
    with state_tx() as s:
        s["server"] = {"pid": proc.pid, "port": port, "cmd": cmd, "model": cfg["model"], "log": str(log_path)}
    t0 = time.time()
    while time.time() - t0 < wait_s:
        if proc.poll() is not None:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-3000:]
            raise RuntimeError(f"llama-server exited with code {proc.returncode}. Log tail:\n{tail}")
        try:
            if http_json(f"http://127.0.0.1:{port}/health", timeout=3).get("status") == "ok":
                return proc
        except Exception:
            pass
        time.sleep(2)
    stop()
    raise RuntimeError(f"llama-server not ready after {wait_s}s (see {log_path})")


def _is_llama_server(pid: int) -> bool:
    """The saved PID may belong to another program after a reboot: only a llama-server process is ever stopped."""
    try:
        if sys.platform == "win32":
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                                 capture_output=True, text=True, timeout=10).stdout
        else:
            out = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True,
                                 timeout=10).stdout
    except Exception:
        return False
    return "llama-server" in out.lower()


def stop() -> None:
    s = load_state()
    srv = s.get("server")
    if srv and srv.get("pid") and _is_llama_server(srv["pid"]):
        pid = srv["pid"]
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
            else:
                os.killpg(pid, signal.SIGTERM)
        except Exception:
            pass
        time.sleep(2)
    with state_tx() as st:
        st["server"] = None


def placement(log_path: Path) -> dict:
    """What llama.cpp decided: how much went to the GPU vs RAM (parsed from its log)."""
    import re
    txt = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    gpu = sum(float(x) for x in re.findall(r"(?:CUDA\d|Vulkan\d|ROCm\d|Metal)\S* model buffer size\s*=\s*([\d.]+) MiB", txt))
    cpu = sum(float(x) for x in re.findall(r"CPU(?:_Mapped|_REPACK)? model buffer size\s*=\s*([\d.]+) MiB", txt))
    kv = sum(float(x) for x in re.findall(r"KV buffer size\s*=\s*([\d.]+) MiB", txt))
    return {"weights_gpu_mib": round(gpu), "weights_ram_mib": round(cpu), "kv_mib": round(kv),
            "share_on_gpu": round(gpu / (gpu + cpu), 2) if gpu + cpu else None}


def launcher(cfg: dict, path: Path) -> Path:
    """Write a double-clickable script that starts the kept model (for the user, after Ignis is done)."""
    cmd = build_cmd(cfg)
    if sys.platform == "win32":
        path = path if path.suffix.lower() == ".bat" else path.with_name(path.name + ".bat")
        line = subprocess.list2cmdline(cmd)
        path.write_text(f"@echo off\r\necho Model: {cfg['model']}  -  open http://127.0.0.1:{cfg.get('port', DEFAULT_PORT)}"
                        f"\r\n{line}\r\npause\r\n", encoding="utf-8")
    else:
        import shlex
        path = path if path.suffix.lower() == ".sh" else path.with_name(path.name + ".sh")
        path.write_text(f"#!/bin/sh\necho 'Model: {cfg['model']} - open http://127.0.0.1:"
                        f"{cfg.get('port', DEFAULT_PORT)}'\nexec {shlex.join(cmd)}\n")
        path.chmod(0o755)
    return path


def ollama_modelfile(cfg: dict, path: Path, base: str | None = None) -> Path:
    """Modelfile for Ollama: `ollama create <name> -f <path>`. From a GGUF Ignis knows (Ollama copies it and reads
    the chat template from it), or from an Ollama model (`base`: qwen3:8b, hf.co/<repo>:<quant>…), which only adds
    the context length and the card's sampling on top (no copy). Without num_ctx Ollama may load a 4096 context."""
    names = {"temp": "temperature", "top_p": "top_p", "top_k": "top_k", "min_p": "min_p",
             "presence_penalty": "presence_penalty", "repeat_penalty": "repeat_penalty"}
    lines = [f"FROM {base or models.get(cfg['model'])['path']}", f"PARAMETER num_ctx {cfg.get('ctx', 16384)}"]
    lines += [f"PARAMETER {names[k]} {v}" for k, v in (cfg.get("sampling") or {}).items() if k in names]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def describe() -> str:
    return json.dumps(load_state().get("server"), indent=2)
