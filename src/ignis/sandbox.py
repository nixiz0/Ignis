"""Run model-written code against tests. Isolation: a fresh temp folder, `python -I` (no user site, no env vars),
a hard timeout, no network needed by any task. This is NOT a security sandbox against hostile code: tasks only ask
for small standard-library functions, and the user is told so in the README."""

from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

FENCE = re.compile(r"```[ \t]*([\w+-]*)[^\n]*\n(.*?)```", re.S)


def extract_code(text: str, lang: str = "python") -> str:
    """Last fenced block in the wanted language, else last fenced block, else the raw text."""
    blocks = FENCE.findall(text or "")
    if not blocks:
        # an unterminated fence (cut-off answer) still counts if the code is complete
        m = re.search(r"```[ \t]*[\w+-]*[^\n]*\n(.*)$", text or "", re.S)
        return m.group(1) if m else (text or "")
    same = [b for l, b in blocks if l.lower() in (lang, {"python": "py", "sql": "sqlite"}.get(lang, lang))]
    pool = same or [b for _, b in blocks]
    if lang == "python":  # prefer the block that defines things over a usage example
        defs = [b for b in pool if re.search(r"^\s*(def|class|import|from)\s", b, re.M)]
        pool = defs or pool
        return max(pool, key=len) if len(pool) > 1 and not same else pool[-1]
    return pool[-1]


def run_python_tests(code: str, tests: str, timeout: float = 20) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="ignis-") as d:
        # one file: solution first, then the tests (python -I does not put the script folder on sys.path)
        src = code + "\n\n# ---------------- tests ----------------\n" + tests + "\nprint('ALL TESTS PASSED')\n"
        Path(d, "main.py").write_text(src, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "PATH", "TEMP", "TMP", "HOME")}
        env["PYTHONHASHSEED"] = "0"
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            r = subprocess.run([sys.executable, "-I", "main.py"], cwd=d, capture_output=True, stdin=subprocess.DEVNULL,
                               text=True, timeout=timeout, env=env, errors="replace")
        except subprocess.TimeoutExpired:
            return False, f"timeout after {timeout}s"
        ok = r.returncode == 0 and "ALL TESTS PASSED" in r.stdout
        return ok, (r.stdout + r.stderr)[-1500:]


def run_sql(setup: str, query: str, timeout: float = 10) -> tuple[list | None, str]:
    con = sqlite3.connect(":memory:")
    timer = threading.Timer(timeout, con.interrupt)
    timer.start()
    try:
        con.executescript(setup)
        rows = con.execute(query).fetchall()
        return rows, ""
    except Exception as e:
        return None, repr(e)
    finally:
        timer.cancel()
        con.close()
