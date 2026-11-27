"""Minimal GGUF metadata reader. Works on a local file or a remote URL (HTTP range requests), so Ignis can
check whether a model fits BEFORE downloading 20 GB. Big arrays (tokenizer vocab) are skipped, only their length kept."""

from __future__ import annotations

import struct
from pathlib import Path

from ignis.util import http_get

_SCALARS = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


class _Remote:
    def __init__(self, url: str):
        self.url, self.pos, self.buf, self.buf_start, self.chunk = url, 0, b"", 0, 1 << 20

    def read(self, n: int) -> bytes:
        end = self.pos + n
        if not (self.buf_start <= self.pos and end <= self.buf_start + len(self.buf)):
            size = max(n, self.chunk)
            self.chunk = min(self.chunk * 2, 16 << 20)
            data = http_get(self.url, headers={"Range": f"bytes={self.pos}-{self.pos + size - 1}"}, timeout=60)
            self.buf, self.buf_start = data, self.pos
            if len(data) < n:
                raise EOFError("short read")
        off = self.pos - self.buf_start
        self.pos = end
        return self.buf[off:off + n]


class _Local:
    def __init__(self, path: Path):
        self.f = open(path, "rb")

    def read(self, n: int) -> bytes:
        b = self.f.read(n)
        if len(b) < n:
            raise EOFError("short read")
        return b


def _u(r, fmt):
    return struct.unpack(fmt, r.read(struct.calcsize(fmt)))[0]


def _string(r) -> str:
    return r.read(_u(r, "<Q")).decode("utf-8", errors="replace")


def _value(r, t: int, keep_arrays: bool):
    if t in _SCALARS:
        return _u(r, _SCALARS[t])
    if t == 8:
        return _string(r)
    if t == 9:
        it, n = _u(r, "<I"), _u(r, "<Q")
        if it in _SCALARS and not keep_arrays and n > 4096:
            r.read(struct.calcsize(_SCALARS[it]) * n)
            return {"array_len": n}
        vals = [_value(r, it, keep_arrays) for _ in range(n)]
        if not keep_arrays and n > 4096:
            return {"array_len": n}
        return vals
    raise ValueError(f"unknown GGUF value type {t}")


def read_metadata(src: str | Path) -> dict:
    r = _Remote(str(src)) if str(src).startswith("http") else _Local(Path(src))
    if r.read(4) != b"GGUF":
        raise ValueError("not a GGUF file")
    version = _u(r, "<I")
    _tensors, n_kv = _u(r, "<Q"), _u(r, "<Q")
    md = {"gguf.version": version}
    for _ in range(n_kv):
        key = _string(r)
        t = _u(r, "<I")
        md[key] = _value(r, t, keep_arrays=False)
    if isinstance(r, _Local):
        r.f.close()
    return md


def model_facts(md: dict) -> dict:
    """The few numbers that decide memory use and speed."""
    a = md.get("general.architecture", "")

    def g(k, default=None):
        return md.get(f"{a}.{k}", default)

    n_layer = g("block_count") or 0
    heads = g("attention.head_count") or 0
    kv_heads = g("attention.head_count_kv", heads)
    emb = g("embedding_length") or 0
    head_dim = (emb // heads) if isinstance(heads, int) and heads else 128
    k_len, v_len = g("attention.key_length", head_dim), g("attention.value_length", head_dim)
    if isinstance(kv_heads, list):  # per-layer (hybrid models): 0 = layer without KV cache
        kv_per_layer = [h for h in kv_heads if isinstance(h, int)]
    else:
        kv_per_layer = [kv_heads or 0] * n_layer
        interval = g("full_attention_interval")
        if interval:  # hybrid linear-attention models: only 1 layer in `interval` keeps a KV cache
            kv_per_layer = [h if (i + 1) % interval == 0 else 0 for i, h in enumerate(kv_per_layer)]
    kv_bytes_per_token = sum(h * (k_len + v_len) * 2 for h in kv_per_layer)  # f16 cache
    experts, used = g("expert_count") or 0, g("expert_used_count") or 0
    return {
        "name": md.get("general.name"), "architecture": a, "size_label": md.get("general.size_label"),
        "layers": n_layer, "context_max": g("context_length"), "embedding": emb,
        "kv_bytes_per_token": kv_bytes_per_token,
        "moe": bool(experts), "experts": experts, "experts_used": used,
        "sliding_window": g("attention.sliding_window"),
        "split_count": md.get("split.count"),
        "file_type": md.get("general.file_type"),
    }
