"""Phase 4 preparation: turn the model call log into a training set for a small tuned model.

    python -I pg/export_training.py [--job route-question] > build/train.jsonl

Keeps only calls whose output was accepted downstream: a route-question call
whose choice passed the check (the large model's escalations included, which
is what makes them worth learning from). Each line is a chat-format example
{"messages": [system, user, assistant]}, ready for a LoRA run on a small
open-weight model. Training itself needs a GPU and is not run here.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", default="route-question")
    a = ap.parse_args()
    if not llm.LOG.exists():
        sys.exit("no model calls logged yet: run pg/ask.py first")
    accepted = {}
    if llm.ACCEPTED.exists():
        for line in llm.ACCEPTED.read_text().splitlines():
            r = json.loads(line)
            accepted[r["call_id"]] = r["accepted"]
    kept = 0
    for line in llm.LOG.read_text().splitlines():
        c = json.loads(line)
        if c["job"] != a.job or not c.get("output") or not accepted.get(c.get("id")):
            continue
        print(
            json.dumps(
                {
                    "messages": [
                        {"role": "system", "content": c["system"]},
                        {"role": "user", "content": c["input"]},
                        {"role": "assistant", "content": json.dumps(c["output"])},
                    ],
                    "meta": {"tier": c["tier"], "model": c["model"]},
                }
            )
        )
        kept += 1
    print(f"{kept} examples", file=sys.stderr)


if __name__ == "__main__":
    main()
