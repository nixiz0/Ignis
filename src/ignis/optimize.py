"""Machine check-up: deterministic rules on top of the probe. Ignis never changes system settings itself:
each finding says what, why, how, and whether it needs the user's consent (always for system changes)."""

from __future__ import annotations

import re
import sys


def findings(p: dict) -> list[dict]:
    out = []

    def add(id_, level, title, why, how, needs_consent=True, auto=False):
        out.append({"id": id_, "level": level, "title": title, "why": why, "how": how,
                    "needs_user_consent": needs_consent, "applied_automatically_by_ignis": auto})

    # RAM running below its rated speed (XMP/EXPO off). Token generation that spills to RAM scales with RAM speed.
    mods = p.get("ram_modules", [])
    conf = min((m["configured_mhz"] for m in mods if m.get("configured_mhz")), default=None)
    xmps = [m.get("xmp_mhz_from_part_number") for m in mods]
    if conf and mods and all(xmps):
        slowest = min(xmps)
        if slowest > conf:
            add("ram_xmp", "high", f"RAM runs at {conf} MHz, the modules are rated {slowest} MHz",
                "Everything that does not fit in the GPU runs from RAM: its speed sets the token rate for big and "
                "MoE models. The rated speed is unlocked by the XMP/EXPO profile in the BIOS.",
                "Reboot into the BIOS/UEFI, enable XMP (Intel) or EXPO/DOCP (AMD), save. The user does it "
                "themselves; if the PC becomes unstable, disable it again.")
        if max(xmps) > slowest:
            fast = [m for m in mods if m["xmp_mhz_from_part_number"] > slowest]
            add("ram_mixed", "info", f"Mixed RAM: {len(mods) - len(fast)} module(s) rated {slowest} MHz, "
                                     f"{len(fast)} rated up to {max(xmps)} MHz",
                "All modules run at the speed of the slowest one. Removing the slower module(s) would allow a "
                f"higher speed but leave {sum(m['size_gib'] for m in fast):.0f} GiB of RAM instead of "
                f"{sum(m['size_gib'] for m in mods):.0f}: less room for big models. A trade-off, not a free win.",
                "Only worth it if the models you keep fit in the smaller amount. Hardware change: the user decides.")
    elif mods and any(m.get("jedec_mhz") and m.get("configured_mhz") and m["configured_mhz"] < m["jedec_mhz"]
                      for m in mods):
        add("ram_slow", "medium", "RAM runs below its standard speed",
            "Token generation from RAM scales with its speed.",
            "Check the memory settings (XMP/EXPO) in the BIOS.")

    plan = (p.get("power_plan") or "").lower()
    if sys.platform == "win32" and plan and not re.search(r"high|perf|ultimate|élevées|optimales", plan):
        add("power_plan", "medium", f"Windows power plan is '{p['power_plan']}'",
            "Balanced plans lower CPU clocks between bursts; prompt processing and RAM-offloaded layers are CPU-bound.",
            "Settings > System > Power > Best performance, or: powercfg /setactive SCHEME_MIN (undo: powercfg /setactive SCHEME_BALANCED).")
    if sys.platform.startswith("linux") and plan and plan not in ("performance",):
        add("cpu_governor", "medium", f"CPU governor is '{plan}'",
            "The 'performance' governor keeps clocks high during generation.",
            "sudo cpupower frequency-set -g performance (reversible, resets at reboot).")

    for g in p.get("gpus", []):
        procs = g.get("compute_processes") or []
        if procs:
            add("gpu_busy", "medium", "Other programs are using the GPU",
                "They take VRAM and GPU time: fewer model layers fit and benchmark speeds come out lower. "
                f"Seen: {', '.join(procs)[:300]}",
                "Close them (e.g. OBS, games, browsers with hardware acceleration) before benchmarking.", True)
        if g.get("vram_used_gib") and g.get("vram_gib") and g["vram_used_gib"] > 0.15 * g["vram_gib"]:
            add("vram_used", "low", f"{g['vram_used_gib']} GiB of VRAM already in use on {g['name']}",
                "The desktop normally takes 0.3-1 GiB; more means a program holds VRAM.",
                "Close GPU-heavy programs. Using the integrated GPU for the display frees VRAM.", True)

    ram = p.get("ram", {})
    if (ram.get("pagefile_system_managed") is False and ram.get("commit_limit_gib") and ram.get("total_gib")
            and ram["commit_limit_gib"] < ram["total_gib"] + 8):
        add("pagefile", "medium", "Small Windows page file",
            "llama.cpp can reserve more memory than the model size; with a small page file Windows refuses the "
            "allocation and the server crashes on big models.",
            "System > About > Advanced system settings > Performance > Virtual memory: 'System managed size'.")

    disk = p.get("disk", {})
    if disk.get("free_gib", 999) < 60:
        add("disk", "high", f"Only {disk['free_gib']} GiB free where models will be stored",
            "Each model is 3-25 GiB; testing several needs room for all of them at once.",
            "Free space, or store models on a bigger disk: `ignis storage D:\\ignis` (an SSD: loading from a hard drive is slow).", True)

    if not p.get("gpus"):
        add("no_gpu", "info", "No GPU found",
            "Models run on the CPU: aim for small models (1-8B) or MoE models with few active parameters.",
            "Nothing to do; the CPU build of llama.cpp is used.", False)

    # Settings Ignis applies by itself when it starts llama-server (no system change, nothing to consent to).
    add("llama_defaults", "info", "llama.cpp settings Ignis applies automatically",
        "Flash attention on; automatic GPU/RAM placement (--fit on) which puts MoE experts in RAM first; "
        "prompt cache in RAM disabled (--cache-ram 0, otherwise up to 8 GiB of extra RAM, no effect on answers).",
        "Nothing to do.", needs_consent=False, auto=True)
    return out
