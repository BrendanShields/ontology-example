"""Open a built project graph in Oxigraph and answer competency questions.

    python -I pg/store.py projects/<name> CQ-02 product-catalog

A competency question is a SPARQL file in cq/ with a header that names it and
its parameters:

    # CQ-02: What depends on a service, and what does it depend on?
    # bind: service=service/{}

Each parameter is bound with VALUES at the top of every WHERE block (subqueries
too), so the small model's job is to pick a question and fill in names, never
to write SPARQL.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

import pyoxigraph
import yaml

ROOT = Path(__file__).resolve().parent.parent
CQ_DIR = ROOT / "cq"


@dataclass
class Question:
    id: str
    title: str
    params: dict[str, str]  # name -> IRI template relative to the project prefix
    sparql: str


def questions() -> dict[str, Question]:
    out = {}
    for f in sorted(CQ_DIR.glob("CQ-*.rq")):
        text = f.read_text()
        m = re.search(r"^# (CQ-\d+): (.+)$", text, re.MULTILINE)
        params = dict(p.split("=", 1) for p in re.findall(r"^# bind: (\S+)$", text, re.MULTILINE))
        out[m.group(1)] = Question(m.group(1), m.group(2), params, text)
    return out


def open_store(project: Path) -> tuple[pyoxigraph.Store, str]:
    store = pyoxigraph.Store()
    store.load(path=str(project / "build" / "graph.ttl"), format=pyoxigraph.RdfFormat.TURTLE)
    prefix = yaml.safe_load((project / "extract.yaml").read_text())["namespace"]
    return store, prefix


CORE_NS = "https://onto.example/core/"


def open_all() -> tuple[pyoxigraph.Store, str]:
    """Every built project in one store, for questions that span products."""
    store = pyoxigraph.Store()
    for ttl in sorted((ROOT / "projects").glob("*/build/graph.ttl")):
        store.load(path=str(ttl), format=pyoxigraph.RdfFormat.TURTLE)
    return store, CORE_NS


def ask(store: pyoxigraph.Store, prefix: str, q: Question, **values: str) -> list[dict[str, str]]:
    results = store.query(bind(q, prefix, **values))
    names = [v.value for v in results.variables]
    return [{n: short(sol[n], prefix) for n in names if sol[n] is not None} for sol in results]


def bind(q: Question, prefix: str, **values: str) -> str:
    """The question's SPARQL with each parameter fixed by VALUES."""
    if set(values) != set(q.params):
        raise ValueError(f"{q.id} takes {sorted(q.params)}, got {sorted(values)}")
    sparql = q.sparql
    for name, template in q.params.items():
        if template == "literal":
            term = '"' + values[name].replace("\\", "\\\\").replace('"', '\\"') + '"'
        elif template.startswith("core:"):
            term = f"<{CORE_NS}{template[5:].format(values[name])}>"
        else:
            term = f"<{prefix}{template.format(values[name])}>"
        sparql = re.sub(
            r"(\bWHERE\s*\{)",
            lambda m, n=name, t=term: f"{m.group(1)}\n  VALUES ?{n} {{ {t} }}",
            sparql,
        )
    return sparql


def short(term, prefix: str) -> str:
    v = term.value
    return v.removeprefix(prefix)


if __name__ == "__main__":
    project, qid, *args = sys.argv[1:]
    q = questions()[qid]
    if project == "--all":
        store, prefix = open_all()
    else:
        store, prefix = open_store(Path(project).resolve())
    rows = ask(store, prefix, q, **dict(zip(q.params, args, strict=True)))
    print(f"{q.id}: {q.title}")
    for r in rows:
        print("  " + "  ".join(f"{k}={v}" for k, v in r.items()))
