"""Measure the question router: accuracy, escalation rate and cost per question.

    python -I pg/route_eval.py

Runs every case in harness/route-eval.yaml through pg/ask.route and compares the
chosen query and bindings with the expected ones. Spends real money (small
model calls, plus the large model on escalation).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ask  # noqa: E402
import llm  # noqa: E402
import store  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    spec = yaml.safe_load((ROOT / "harness" / "route-eval.yaml").read_text())
    st, prefix = store.open_store(ROOT / "projects" / spec["project"])
    before = len(llm.LOG.read_text().splitlines()) if llm.LOG.exists() else 0
    right = escalated = 0
    for case in spec["cases"]:
        choice, trail = ask.route(case["q"], st, prefix)
        got = (
            ("none", {})
            if choice is None
            else (choice.question, {b.name: b.value for b in choice.bindings})
        )
        want = (case["cq"], {k: str(v) for k, v in case["bind"].items()})
        ok = got == want
        right += ok
        escalated += any(t.startswith("large") for t in trail)
        print(
            f"{'ok  ' if ok else 'MISS'} {case['q'][:60]:<60} -> {got[0]} {got[1]}  "
            f"[{' -> '.join(trail)}]"
        )
    calls = [json.loads(line) for line in llm.LOG.read_text().splitlines()[before:]]
    cost = sum(c["cost_usd"] for c in calls)
    large = sum(c["cost_usd"] for c in calls if c["tier"] == "large")
    n = len(spec["cases"])
    print(
        f"\n{right}/{n} routed correctly, {escalated} escalated, ${cost:.4f} total "
        f"(${cost / n:.5f} per question, {large / cost if cost else 0:.0%} on the large model)"
    )


if __name__ == "__main__":
    main()
