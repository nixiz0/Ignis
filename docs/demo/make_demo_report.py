"""Builds the EXAMPLE report shown in the README, from ILLUSTRATIVE data (no real model, no real machine).

A fake model server (tests/fake_server.py) answers the quick-tier questions with each question's reference answer
or a known wrong answer, following simple rules written below, with simulated speed and latency. The data is made
up on purpose: the point is to show what the report looks like, not to claim results.

    uv run python docs/demo/make_demo_report.py <output folder>
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))


def h(salt: str, t: dict) -> float:
    """Deterministic pseudo-random number in [0, 1) per question."""
    return int(hashlib.sha256(f"{salt}|{t['id']}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


HARD = {"code", "data", "reasoning", "long_context"}


def base_ok(t):            # the 4-bit model without thinking gets ~75% right
    return h("base", t) < 0.75


def thinking_ok(t):        # thinking rescues many hard questions, rarely changes the others
    if t["category"] in HARD:
        return base_ok(t) or h("think", t) < 0.9
    return base_ok(t) and h("think-slip", t) > 0.03


def low_bit_ok(t):         # a 3-bit quantization loses code / SQL / tools first
    if t["category"] in {"code", "data", "tools"}:
        return base_ok(t) and h("quant", t) > 0.45
    return base_ok(t) and h("quant-other", t) > 0.05


CONFIGS = [
    # label, quant, think, decide, tokens per answer, tokens/s
    ("Example 8B · Q4_K_M · no thinking", "Q4_K_M", "off", base_ok, 320, 62.0),
    ("Example 8B · Q4_K_M · thinking", "Q4_K_M", "on", thinking_ok, 2300, 58.0),
    ("Example 8B · IQ3_XXS · no thinking", "IQ3_XXS", "off", low_bit_ok, 320, 79.0),
]


def main(out: str) -> None:
    os.environ["IGNIS_HOME"] = str(Path(out).resolve())
    os.environ["IGNIS_NO_GPU_MONITOR"] = "1"  # nothing from the machine that builds the demo
    import fake_server
    from ignis import bench, report

    for label, quant, think, decide, tokens, tok_s in CONFIGS:
        srv, url = fake_server.serve(decide=decide, tokens=lambda t, n=tokens: n,
                                     tok_s=tok_s, latency=lambda t, n=tokens, s=tok_s: n / s)
        try:
            bench.run({"think": think, "parallel": 8, "label": label}, tier="quick", base_url=url, repeat=3,
                      api_model="example-8b", quant=quant, family="Example 8B (illustrative data)",
                      run_name=f"example-{quant.lower()}-think-{think}")
        finally:
            srv.shutdown()
    page = report.build(open_browser=False, lang="en")
    print(page)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo-home")
