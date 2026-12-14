"""The paired cost test (FR7, the stop gate after step 3).

    python -I pg/harness.py <demo checkout> --runs 5 [--model claude-sonnet-5-5]

Runs every task in harness/tasks.yaml with Claude Code in headless mode, in two
arms: without the graph, and with harness/with-graph.md added to the system
prompt. Each run's cost comes from Claude Code's own accounting of the bill
(total_cost_usd), with input, cache writes and cache reads kept apart. A fixed
rubric judges success. The result is cost per successful task in each arm,
written to build/harness-<time>.jsonl and summarised at the end.

Token use is noisy (identical tasks vary by up to 30x), so a difference means
little below about five runs per task per arm. Spends real money: about
tasks x arms x runs agent sessions.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def run(repo: Path, prompt: str, model: str, extra_system: str | None) -> dict:
    cmd = [
        "claude",
        "-p",
        prompt,
        "--model",
        model,
        "--output-format",
        "json",
        "--allowedTools",
        "Bash,Read,Grep,Glob",
        "--max-turns",
        "40",
    ]
    if extra_system:
        cmd += ["--append-system-prompt", extra_system]
    env = dict(
        os.environ,
        ANTHROPIC_BASE_URL=os.environ.get("PG_ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
    )
    started = time.time()
    p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, env=env, timeout=1800)
    out = (
        json.loads(p.stdout)
        if p.stdout.strip().startswith("{")
        else {"result": p.stdout, "error": p.stderr}
    )
    u = out.get("usage", {})
    return {
        "seconds": round(time.time() - started, 1),
        "turns": out.get("num_turns"),
        "cost_usd": out.get("total_cost_usd"),
        "answer": out.get("result", ""),
        "input": u.get("input_tokens"),
        "output": u.get("output_tokens"),
        "cache_write": u.get("cache_creation_input_tokens"),
        "cache_read": u.get("cache_read_input_tokens"),
        "error": out.get("is_error") or out.get("error"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", type=Path)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--model", default="claude-sonnet-5-5")
    a = ap.parse_args()
    tasks = yaml.safe_load((ROOT / "harness" / "tasks.yaml").read_text())["tasks"]
    with_graph = (ROOT / "harness" / "with-graph.md").read_text().replace("{PG}", str(ROOT))
    out = ROOT / "build" / f"harness-{int(time.time())}.jsonl"
    out.parent.mkdir(exist_ok=True)
    results = []
    for i in range(a.runs):
        for t in tasks:
            for arm, extra in (("without", None), ("with", with_graph)):
                r = run(a.repo, t["prompt"], a.model, extra)
                r.update(
                    task=t["id"],
                    arm=arm,
                    run=i,
                    model=a.model,
                    success=all(f.lower() in (r["answer"] or "").lower() for f in t["required"]),
                )
                results.append(r)
                with out.open("a") as f:
                    f.write(json.dumps(r) + "\n")
                print(
                    f"{t['id']:<22} {arm:<8} run {i}  ${r['cost_usd'] or 0:.4f}  "
                    f"turns {r['turns']}  ok={r['success']}",
                    flush=True,
                )
    print(
        "\narm      runs  successes  total $   $ per successful task  median turns"
        "  cache read share"
    )
    for arm in ("without", "with"):
        rs = [r for r in results if r["arm"] == arm]
        ok = [r for r in rs if r["success"]]
        total = sum(r["cost_usd"] or 0 for r in rs)
        reads = sum(r["cache_read"] or 0 for r in rs)
        tokens = (
            sum((r["input"] or 0) + (r["cache_write"] or 0) + (r["cache_read"] or 0) for r in rs)
            or 1
        )
        per = total / len(ok) if ok else float("inf")
        print(
            f"{arm:<8} {len(rs):>4}  {len(ok):>9}  {total:>7.3f}   {per:>21.4f}  "
            f"{statistics.median(r['turns'] or 0 for r in rs):>12}  {reads / tokens:>15.0%}"
        )


if __name__ == "__main__":
    main()
