"""The two model tiers, and the log every model call is written to (FR6, FR7).

    small = Claude Haiku 5.5   high-volume reading, tagging, question routing
    large = Claude Opus 5.5    escalations and decisions

Every call appends one line to build/model-calls.jsonl: the job, the tier, the
model, the input, the output, the token usage split into uncached input, cache
writes and cache reads, and the cost in dollars at list price. That file is the
evaluation set now and the distillation set later (pg/export_training.py).

Needs ANTHROPIC_API_KEY. The base URL is pinned to the public API so that a
proxy URL set for something else in the environment is not picked up.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import anthropic
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "build" / "model-calls.jsonl"

TIERS = {"small": "claude-haiku-5-5", "large": "claude-opus-5-5"}
# $ per million tokens: input, output, cache write (5 minute), cache read.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
    "claude-opus-5-5": (4.00, 20.00, 5.00, 0.20),
}
SMALL_PROMPT_LIMIT = 100_000  # Haiku 5.5's price doubles past this; small jobs must stay under it


ACCEPTED = ROOT / "build" / "model-acceptance.jsonl"


@dataclass
class Call:
    id: str
    parsed: BaseModel | None
    stop_reason: str
    cost: float


def accept(call_id: str, accepted: bool, why: str = "") -> None:
    """Record whether a call's output passed the check downstream of it."""
    with ACCEPTED.open("a") as f:
        f.write(json.dumps({"call_id": call_id, "accepted": accepted, "why": why}) + "\n")


def client() -> anthropic.Anthropic:
    return anthropic.Anthropic(
        base_url=os.environ.get("PG_ANTHROPIC_BASE_URL", "https://api.anthropic.com")
    )


def cost_of(model: str, usage) -> float:
    i, o, cw, cr = PRICES[model]
    return (
        usage.input_tokens * i
        + usage.output_tokens * o
        + (usage.cache_creation_input_tokens or 0) * cw
        + (usage.cache_read_input_tokens or 0) * cr
    ) / 1e6


def call(
    job: str,
    tier: str,
    system: str,
    user: str,
    schema: type[BaseModel],
    effort: str = "low",
    max_tokens: int = 4000,
) -> Call:
    model = TIERS[tier]
    if tier == "small" and (len(system) + len(user)) / 3.5 > SMALL_PROMPT_LIMIT:
        raise ValueError(f"{job}: prompt too long for the small tier; slice it first")
    started = time.time()
    call_id = uuid.uuid4().hex
    response = client().messages.parse(
        model=model,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
        output_format=schema,
        output_config={"effort": effort},
    )
    cost = cost_of(model, response.usage)
    parsed = response.parsed_output if response.stop_reason != "refusal" else None
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as f:
        f.write(
            json.dumps(
                {
                    "id": call_id,
                    "time": started,
                    "seconds": round(time.time() - started, 2),
                    "job": job,
                    "tier": tier,
                    "model": model,
                    "system": system,
                    "input": user,
                    "output": parsed.model_dump() if parsed else None,
                    "stop_reason": response.stop_reason,
                    "usage": {
                        "input": response.usage.input_tokens,
                        "output": response.usage.output_tokens,
                        "cache_write": response.usage.cache_creation_input_tokens or 0,
                        "cache_read": response.usage.cache_read_input_tokens or 0,
                    },
                    "cost_usd": round(cost, 6),
                }
            )
            + "\n"
        )
    return Call(call_id, parsed, response.stop_reason, cost)
