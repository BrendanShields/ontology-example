"""The two tools the model works through, compiled from the ontology.

`record_finding` takes exactly a Finding. Its input schema is the JSON Schema
that `onto gen` generates from ontology/domains/call-qa.yaml, narrowed to the
Criteria of the Scorecard in use, so the model cannot even name a Criterion
that does not exist. The parameter descriptions are the glossary's definitions.

Both tools run against an EvaluationSession, which is where the rules are
enforced. A broken rule comes back as Rejections in the tool result.
"""

from __future__ import annotations

import json
from functools import cache
from importlib import resources

from .generated import Rejection, Scorecard
from .session import EvaluationSession

RECORD_FINDING = "record_finding"
FINISH_EVALUATION = "finish_evaluation"


@cache
def _generated(name: str) -> dict:
    text = resources.files("call_qa_agent").joinpath("schemas", name).read_text(encoding="utf-8")
    return json.loads(text)


def definition(term: str) -> str:
    """The glossary definition of a term, as generated from the ontology."""
    return _generated("call-qa.glossary.json")["terms"][term]["definition"]


def finding_schema(scorecard: Scorecard) -> dict:
    """The input schema of `record_finding`: a Finding for one Criterion of this Scorecard."""
    schema = _generated("call-qa.schema.json")
    defs = schema["$defs"]
    raw = defs["Finding"]["properties"]
    preferred = ("criterion", "finding_outcome", "cited_utterances", "rationale")
    ordered = [*[k for k in preferred if k in raw], *[k for k in raw if k not in preferred]]
    properties: dict[str, dict] = {}
    for name in ordered:
        spec = raw[name]
        if name == "criterion":
            properties[name] = {
                "type": "string",
                "enum": [criterion.criterion_id for criterion in scorecard.criteria],
                "description": spec["description"],
            }
        else:
            properties[name] = _strict_property(spec, defs)
    return {
        "type": "object",
        "properties": properties,
        # Strict tool use wants every property required and nothing extra. An
        # empty list is how a NOT_APPLICABLE Finding says it cites nothing.
        "required": list(properties),
        "additionalProperties": False,
    }


def _allows_null(schema: dict) -> bool:
    kind = schema.get("type")
    if kind == "null" or (isinstance(kind, list) and "null" in kind):
        return True
    return any(
        _allows_null(branch) for branch in schema.get("anyOf", ()) if isinstance(branch, dict)
    )


def _strict_property(spec: dict, defs: dict) -> dict:
    """Normalise one LinkML JSON Schema property for strict tool use."""
    out: dict = {}
    if "$ref" in spec:
        target = defs[spec["$ref"].rsplit("/", 1)[-1]]
        out.update(_strict_property(target, defs))
    elif "anyOf" in spec:
        branches = [branch for branch in spec["anyOf"] if branch != {"type": "null"}]
        has_null = len(branches) < len(spec["anyOf"])
        if len(branches) == 1:
            resolved = _strict_property(branches[0], defs)
            if has_null and resolved.get("type") != "array" and not _allows_null(resolved):
                if (
                    "enum" in resolved
                    or "properties" in resolved
                    or "type" not in resolved
                    or isinstance(resolved.get("type"), list)
                ):
                    out["anyOf"] = [resolved, {"type": "null"}]
                else:
                    resolved["type"] = [resolved["type"], "null"]
                    out.update(resolved)
            else:
                out.update(resolved)
        else:
            out["anyOf"] = [
                branch if branch == {"type": "null"} else _strict_property(branch, defs)
                for branch in spec["anyOf"]
            ]
    else:
        kind = spec.get("type")
        non_null = [t for t in kind if t != "null"] if isinstance(kind, list) else []
        has_null = isinstance(kind, list) and len(non_null) < len(kind)
        if has_null and len(non_null) == 1 and ("enum" in spec or "properties" in spec):
            inner = _strict_property(
                {k: v for k, v in spec.items() if k != "description"} | {"type": non_null[0]},
                defs,
            )
            out["anyOf"] = [inner, {"type": "null"}]
        else:
            if isinstance(kind, list):
                out["type"] = non_null[0] if non_null == ["array"] else list(dict.fromkeys(kind))
            elif kind is not None:
                out["type"] = kind
            if "items" in spec:
                out["items"] = _strict_property(spec["items"], defs)
            if "properties" in spec:
                out["properties"] = {
                    name: _strict_property(prop, defs) for name, prop in spec["properties"].items()
                }
                out["required"] = list(out["properties"])
                out["additionalProperties"] = False
            if "enum" in spec:
                out["enum"] = spec["enum"]
    if "description" in spec:
        out["description"] = spec["description"]
    return out


def tool_definitions(scorecard: Scorecard) -> list[dict]:
    """The tool list sent to the model for one Scorecard. Stable, so it can be cached."""
    return [
        {
            "name": RECORD_FINDING,
            "description": (
                f"Record one Finding. {definition('Finding')} Call this once for every Criterion "
                "of the Scorecard. If the Finding breaks a rule it is not recorded and the "
                "result lists the Rejections: correct the Finding and call again."
            ),
            "strict": True,
            "input_schema": finding_schema(scorecard),
        },
        {
            "name": FINISH_EVALUATION,
            "description": (
                "Complete the Evaluation. Call this once, after a Finding has been recorded for "
                "every Criterion. If a Criterion still has no Finding the result says which."
            ),
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
    ]


def run_tool(session: EvaluationSession, name: str, tool_input: object) -> tuple[str, bool]:
    """Run one tool call against the session. Returns (result text, is_error)."""
    if name == RECORD_FINDING:
        rejections = session.record_finding(tool_input)
        recorded = f"Recorded. {len(session.findings)} of {len(session.scorecard.criteria)} done."
    elif name == FINISH_EVALUATION:
        rejections = session.finish()
        recorded = "The Evaluation is complete."
    else:
        return f"There is no tool named {name!r}.", True
    if rejections:
        return render_rejections(rejections), True
    return recorded, False


def render_rejections(rejections: list[Rejection]) -> str:
    """Rejections as JSON, in the shape the ontology gives them."""
    return json.dumps(
        {"rejections": [r.model_dump(mode="json", exclude_none=True) for r in rejections]},
        indent=2,
    )
