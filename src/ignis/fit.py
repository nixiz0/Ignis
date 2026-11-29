"""Will this model run well here? An estimate from the GGUF metadata and the probe; the benchmark gives the truth."""

from __future__ import annotations

from ignis.gguf import model_facts, read_metadata

COMPUTE_OVERHEAD_GIB = 0.8  # llama.cpp compute buffers + CUDA/Vulkan context, typical
GPU_HEADROOM = 0.92  # keep ~8% of VRAM free (display, driver)
RAM_RESERVE_GIB = 4  # keep ~4 GiB of RAM for the OS and apps
CTX_STEP = 1024  # contexts are reported in multiples of this
CTX_CAP = 1_048_576  # when the model does not say its trained context


def kv_gib(facts: dict, ctx: int, parallel: int = 1) -> float:
    """Context memory (KV cache) for `ctx` tokens per slot."""
    kv = facts["kv_bytes_per_token"] * ctx * parallel / 2**30
    window = facts.get("sliding_window")
    if window and window < ctx:
        kv *= 0.5  # sliding-window models (e.g. Gemma): roughly half their layers only keep `window` tokens
    return kv


def max_context(file_bytes: int, facts: dict, budget: dict, parallel: int = 1) -> dict:
    """The largest context (per slot, multiple of CTX_STEP, at most the model's trained context) that keeps the whole
    model in GPU memory (fast), and the largest that still fits in GPU + RAM (slower once weights spill to RAM).
    0 = not even CTX_STEP tokens fit; None for the GPU without a GPU."""
    weights = file_bytes / 2**30
    vram = (budget.get("gpu_memory_gib") or 0) * GPU_HEADROOM
    total = vram + max(0.0, (budget.get("ram_gib") or 0) - RAM_RESERVE_GIB)
    model_max = facts.get("context_max")
    cap = min(model_max or CTX_CAP, CTX_CAP)

    def largest(limit: float) -> int:
        if weights + COMPUTE_OVERHEAD_GIB + kv_gib(facts, CTX_STEP, parallel) > limit:
            return 0
        lo, hi = 1, cap // CTX_STEP  # in steps; kv grows with ctx, so binary search
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if weights + COMPUTE_OVERHEAD_GIB + kv_gib(facts, mid * CTX_STEP, parallel) <= limit:
                lo = mid
            else:
                hi = mid - 1
        return lo * CTX_STEP

    return {"fits_gpu": largest(vram) if vram else None, "gpu_plus_ram": largest(total), "model_max": model_max}


def estimate(file_bytes: int, facts: dict, budget: dict, ctx: int = 16384, parallel: int = 1) -> dict:
    weights = file_bytes / 2**30
    kv = kv_gib(facts, ctx, parallel)
    need = weights + kv + COMPUTE_OVERHEAD_GIB
    vram = (budget.get("gpu_memory_gib") or 0) * GPU_HEADROOM
    ram = budget.get("ram_gib") or 0
    on_gpu = min(1.0, max(0.0, (vram - kv - COMPUTE_OVERHEAD_GIB) / weights)) if vram else 0.0
    spill = weights * (1 - on_gpu)
    ram_left = ram - spill - RAM_RESERVE_GIB

    if vram and need <= vram:
        verdict, speed = "fits_gpu", "fast"
        why = "everything in GPU memory"
    elif ram_left < 0:
        verdict, speed = "too_big", "n/a"
        why = f"needs ~{need:.1f} GiB, more than GPU + RAM can hold"
    elif facts.get("moe"):
        verdict = "gpu_plus_ram"
        speed = "good" if on_gpu > 0.3 or not vram else "ok"
        why = (f"MoE ({facts['experts_used']}/{facts['experts']} experts active per token): llama.cpp puts experts "
               f"in RAM first, so it stays usable. ~{on_gpu:.0%} of weights in GPU memory")
    else:
        verdict = "gpu_plus_ram" if vram else "cpu_only"
        speed = "ok" if on_gpu > 0.8 else "slow" if on_gpu > 0.4 or not vram else "very_slow"
        why = (f"dense model, ~{on_gpu:.0%} of weights in GPU memory; every token reads the RAM part, "
               "which is ~10x slower than VRAM") if vram else "no GPU: speed set by RAM bandwidth"
    return {"verdict": verdict, "expected_speed": speed, "why": why, "need_gib": round(need, 2),
            "weights_gib": round(weights, 2), "kv_cache_gib": round(kv, 2), "ctx": ctx, "parallel": parallel,
            "share_on_gpu": round(on_gpu, 2), "max_ctx": max_context(file_bytes, facts, budget, parallel)}


def fit_source(src: str, file_bytes: int, budget: dict, ctx: int = 16384, parallel: int = 1) -> dict:
    facts = model_facts(read_metadata(src))
    return {"facts": facts, **estimate(file_bytes, facts, budget, ctx, parallel)}
