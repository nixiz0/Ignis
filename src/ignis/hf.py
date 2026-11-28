"""Hugging Face: find GGUF repos, list real files and sizes, download. The agent finds model NAMES on the web; this
module confirms the files actually exist (no invented file names)."""

from __future__ import annotations

import re
import urllib.parse

from ignis.util import http_json

API = "https://huggingface.co/api"
QUANT_RE = re.compile(r"((?:UD-)?(?:IQ\d_[A-Z]+|Q\d_K(?:_[A-Z]+)?|Q\d_\d|Q\d_K|BF16|F16|F32|MXFP4(?:_MOE)?|TQ\d_\d))",
                      re.I)
# Quantizers known to publish reliable GGUFs with the right chat templates.
TRUSTED = ("unsloth", "bartowski", "ggml-org", "lmstudio-community", "Qwen", "google", "mistralai", "microsoft",
           "openai", "nvidia", "ibm-granite", "deepseek-ai", "allenai", "HuggingFaceTB")


def search(query: str, limit: int = 20, sort: str = "downloads") -> list[dict]:
    q = urllib.parse.urlencode({"search": query, "filter": "gguf", "sort": sort, "direction": -1,
                                "limit": limit, "full": "false"})
    rows = http_json(f"{API}/models?{q}")
    return [{"repo": r["id"], "downloads": r.get("downloads"), "likes": r.get("likes"),
             "updated": r.get("lastModified") or r.get("createdAt"),
             "trusted_publisher": r["id"].split("/")[0] in TRUSTED} for r in rows]


def files(repo: str) -> list[dict]:
    """GGUF files of a repo, grouped: a split model (-00001-of-00003) counts as ONE entry with its total size."""
    rows = http_json(f"{API}/models/{repo}/tree/main?recursive=true")
    groups: dict[str, dict] = {}
    for r in rows:
        p = r.get("path", "")
        if r.get("type") != "file" or not p.lower().endswith(".gguf"):
            continue
        size = (r.get("lfs") or {}).get("size") or r.get("size") or 0
        key = re.sub(r"-\d{5}-of-\d{5}\.gguf$", ".gguf", p)
        g = groups.setdefault(key, {"file": key, "parts": [], "size_bytes": 0})
        g["parts"].append(p)
        g["size_bytes"] += size
    out = []
    for g in groups.values():
        g["parts"].sort()
        name = g["file"].rsplit("/", 1)[-1]
        m = QUANT_RE.search(name)
        g["quant"] = m.group(1).upper() if m else None
        g["size_gib"] = round(g["size_bytes"] / 2**30, 2)
        g["kind"] = file_kind(g["file"])
        out.append(g)
    return sorted(out, key=lambda g: g["size_bytes"])


HELPER_RE = re.compile(r"(^|/)(mtp|MTP)[-/_]|dspark|dflash|imatrix|(^|[-_/])draft[-_.]", re.I)


def file_kind(path: str) -> str:
    """model / projector (vision add-on) / helper (speculative-decoding heads, imatrix data…: not a model to run)."""
    low = path.lower()
    if "mmproj" in low:
        return "projector"
    if HELPER_RE.search(path):
        return "helper"
    return "model"


SAMPLING_WORDS = re.compile(r"temperature|\btemp\b|top[_-]?p\b|top[_-]?k\b|min[_-]?p\b|presence[_-]?penalty|"
                            r"repetition[_-]?penalty|repeat[_-]?penalty", re.I)


def sampling_hints(card: str, limit: int = 40) -> list[str]:
    """Every line of the whole card that mentions a sampling setting (cards often put them far down)."""
    out = []
    for line in card.splitlines():
        line = line.strip()
        if SAMPLING_WORDS.search(line) and line[:300] not in out:
            out.append(line[:300])
        if len(out) >= limit:
            break
    return out


def resolve_url(repo: str, path: str) -> str:
    return f"https://huggingface.co/{repo}/resolve/main/{urllib.parse.quote(path)}"


def model_card(repo: str) -> str:
    """README of a repo (model cards hold the recommended sampling settings and thinking-mode switches)."""
    from ignis.util import http_get
    try:
        return http_get(resolve_url(repo, "README.md")).decode("utf-8", errors="replace")
    except Exception as e:
        return f"(no README: {e})"
