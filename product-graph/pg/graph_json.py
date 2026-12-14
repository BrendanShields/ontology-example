"""Read built project graphs (projects/*/build/graph.ttl) into plain nodes and edges.

Shared by the explorer export (viz_export.py) and the editor term index
(term_index.py). A Dependency node becomes one edge from the source service to
the target service (it keeps its kind, origin and evidence), and the Graph
container nodes and their membership edges are left out.
"""

from __future__ import annotations

from pathlib import Path

import pyoxigraph as ox
import store
import yaml

ROOT = Path(__file__).resolve().parent.parent

PG = "https://onto.example/ontology/product/"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
LABEL = "http://www.w3.org/2000/01/rdf-schema#label"
SKIP_TYPES = {"Graph", "ProjectGraph", "Entity"}

PROJECTS = {
    "otel-demo": "OTel Demo",
    "eshop": "eShop",
}


def local(iri: str) -> str:
    return iri.rstrip("/").rsplit("/", 1)[-1].rsplit("#", 1)[-1]


class Shortener:
    def __init__(self) -> None:
        self.prefixes = {store.CORE_NS: "core:"}
        for name in PROJECTS:
            ns = yaml.safe_load((ROOT / "projects" / name / "extract.yaml").read_text())[
                "namespace"
            ]
            self.prefixes[ns + "ontology/"] = name + "-o:"
            self.prefixes[ns] = name + ":"

    def __call__(self, iri: str) -> str:
        for ns, p in sorted(self.prefixes.items(), key=lambda kv: -len(kv[0])):
            if iri.startswith(ns):
                return p + iri[len(ns) :]
        return iri


def value(term) -> str | int | float | bool:
    if isinstance(term, ox.Literal):
        dt = term.datatype.value.rsplit("#", 1)[-1]
        if dt in ("integer", "int", "long"):
            return int(term.value)
        if dt in ("decimal", "double", "float"):
            return float(term.value)
        if dt == "boolean":
            return term.value == "true"
    return term.value


def export_graph(project: str, short: Shortener, nodes: dict, edges: list) -> None:
    s = ox.Store()
    s.load(
        path=str(ROOT / "projects" / project / "build" / "graph.ttl"), format=ox.RdfFormat.TURTLE
    )
    triples: dict[str, list] = {}
    for q in s.quads_for_pattern(None, None, None):
        triples.setdefault(q.subject.value, []).append((q.predicate.value, q.object))

    def types(props):
        return [local(o.value) for p, o in props if p == RDF_TYPE]

    def best_type(ts):
        # The most specific class: a project class first, then the core class.
        ts = [t for t in ts if t not in SKIP_TYPES and t != "Node"]
        return ts[0] if len(ts) == 1 else next((t for t in ts if t not in CORE_CLASSES), ts[0])

    for subj, props in triples.items():
        ts = types(props)
        if not ts or {"Graph", "ProjectGraph"} & set(ts) or set(ts) <= SKIP_TYPES | {"Node"}:
            continue
        t = best_type(ts)
        sid = short(subj)
        attrs, links = {}, []
        for p, o in props:
            if p in (RDF_TYPE, LABEL):
                continue
            name = local(p)
            if isinstance(o, ox.NamedNode):
                links.append((name, o.value))
            else:
                attrs.setdefault(name, []).append(value(o))
        attrs = {k: v[0] if len(v) == 1 else v for k, v in attrs.items()}
        label = next((o.value for p, o in props if p == LABEL), local(subj))
        if t == "Dependency":
            src = next(o for n, o in links if n == "source_service")
            dst = next(o for n, o in links if n == "target_service")
            edges.append(
                {
                    "s": short(src),
                    "t": short(dst),
                    "p": "depends on",
                    "id": sid,
                    "a": attrs,
                    "g": project,
                }
            )
            continue
        node = nodes.setdefault(
            sid, {"id": sid, "l": label, "t": t, "a": attrs, "g": [], "iri": subj}
        )
        if project not in node["g"]:
            node["g"].append(project)
        for name, o in links:
            edges.append({"s": sid, "t": short(o), "p": name.replace("_", " "), "g": project})


CORE_CLASSES: set[str] = set()


def load_all() -> tuple[Shortener, dict, list]:
    """Every project's graph, with edges to nodes outside the graphs dropped."""
    CORE_CLASSES.update(yaml.safe_load((ROOT / "ontology" / "product.yaml").read_text())["classes"])
    short = Shortener()
    nodes: dict = {}
    edges: list = []
    for project in PROJECTS:
        export_graph(project, short, nodes, edges)
    edges = [e for e in edges if e["s"] in nodes and e["t"] in nodes]
    return short, nodes, edges
