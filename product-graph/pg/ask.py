"""Answer a question in plain words from the graph (FR5).

    python -I pg/ask.py projects/<name> "what depends on the product catalog?"

1. The small model sees the list of competency questions and a short directory
   of node names (never the graph), and picks a question and its bindings.
2. The choice is checked: the question exists, every parameter is given, and
   every bound name is a node in the store. On failure the model is told what
   was wrong and tries once more.
3. Still wrong, or the model says no question fits: the large model gets the
   same slice and the same check. If it also finds none, the answer is "the
   graph cannot answer this", never a guess.

The answer cites the question it ran and the nodes it bound.
"""

from __future__ import annotations

import sys
from pathlib import Path

from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm
import store


class Binding(BaseModel):
    name: str
    value: str


class Choice(BaseModel):
    question: str  # a CQ id, or "none"
    bindings: list[Binding]
    reason: str


SYSTEM = """You route questions about a software product to a fixed set of graph queries.
Pick the one query that answers the question and give a value for each of its parameters,
chosen from the directory of names. If no query fits, answer with question "none".
Never invent a name that is not in the directory."""


LABEL = "http://www.w3.org/2000/01/rdf-schema#label"


def directory(st, prefix: str) -> dict[str, dict[str, str]]:
    """Node names by the parameter template that takes them, with their labels."""
    out: dict[str, dict[str, str]] = {}
    for base, tag in ((prefix, ""), (store.CORE_NS, "core:")):
        sparql = f'SELECT ?s ?l WHERE {{ ?s <{LABEL}> ?l FILTER(STRSTARTS(STR(?s), "{base}")) }}'
        for row in st.query(sparql):
            local = row[0].value[len(base) :]
            if "/" in local:
                kind, name = local.split("/", 1)
                out.setdefault(tag + kind, {})[name] = row[1].value
    return {k: dict(sorted(v.items())) for k, v in out.items()}


def menu(questions: dict, names: dict) -> str:
    lines = ["Queries:"]
    for q in questions.values():
        params = ", ".join(
            f"{k} ({'free text' if t == 'literal' else t.split('/')[0]})"
            for k, t in q.params.items()
        )
        lines.append(f"- {q.id}: {q.title}  parameters: {params or 'none'}")
    lines.append("\nDirectory of names, by kind:")
    for kind, values in names.items():
        if kind in ("service", "feature", "capability", "release", "incident", "core:capability"):
            shown = [n if n == lbl else f"{n} ({lbl})" for n, lbl in values.items()]
            lines.append(f"- {kind}: {', '.join(shown)}")
    return "\n".join(lines)


def check(choice: Choice, questions: dict, names: dict) -> str | None:
    if choice.question == "none":
        return None
    q = questions.get(choice.question)
    if q is None:
        return f"{choice.question} is not one of the queries"
    given = {b.name: b.value for b in choice.bindings}
    if set(given) != set(q.params):
        return f"{q.id} takes parameters {sorted(q.params)}, you gave {sorted(given)}"
    for name, template in q.params.items():
        if template == "literal":
            continue
        kind = template.split("/")[0]
        if given[name] not in names.get(kind, []):
            return f"{given[name]!r} is not a {kind} in the directory"
    return None


def route(question: str, st, prefix: str) -> tuple[Choice | None, list[str]]:
    questions, names = store.questions(), directory(st, prefix)
    slice_ = menu(questions, names)
    trail = []
    for tier in ("small", "small", "large"):
        prompt = f"{slice_}\n\nQuestion: {question}"
        if trail and tier == "small":
            prompt += f"\n\nYour last choice was rejected: {trail[-1]}. Choose again."
        result = llm.call("route-question", tier, SYSTEM, prompt, Choice)
        choice = result.parsed
        if choice is None:
            trail.append(f"{tier}: no answer ({result.stop_reason})")
            continue
        problem = check(choice, questions, names)
        llm.accept(result.id, problem is None, problem or "")
        if problem is None:
            trail.append(f"{tier}: chose {choice.question}")
            return (None if choice.question == "none" else choice), trail
        trail.append(problem)
    return None, trail


def main(project: Path, question: str) -> None:
    st, prefix = store.open_store(project)
    choice, trail = route(question, st, prefix)
    if choice is None:
        print("The graph cannot answer this with the queries it has.")
        print("  route: " + " -> ".join(trail))
        return
    q = store.questions()[choice.question]
    rows = store.ask(st, prefix, q, **{b.name: b.value for b in choice.bindings})
    print(f"{q.id}: {q.title}  ({', '.join(f'{b.name}={b.value}' for b in choice.bindings)})")
    for r in rows:
        print("  " + "  ".join(f"{k}={v}" for k, v in r.items()))
    print("  route: " + " -> ".join(trail))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), " ".join(sys.argv[2:]))
