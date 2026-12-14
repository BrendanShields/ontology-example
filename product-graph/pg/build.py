"""Build a project graph: merge authored and generated files, validate, store.

    python -I pg/build.py projects/<name> [--repo <checkout>]

1. Merge <project>/product.yaml (written by people) and generated.yaml (written
   by pg/extract.py) into one instance of the ontology's Graph class.
2. Convert it to RDF with LinkML, so the RDF is exactly what the schema says.
3. Validate it with the SHACL shapes generated from the schema (inference off).
4. Write <project>/build/graph.ttl. pg/store.py loads it into Oxigraph.
5. With --repo, rewrite the repo map (<project>/map/, pg/repomap.py) from the
   same graph, so the map is never older than the graph it joins files to.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pyshacl
import rdflib
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "ontology" / "product.yaml"
SHAPES = ROOT / "ontology" / "shapes" / "product.shacl.ttl"


def merge(project: Path) -> dict:
    graph: dict[str, list] = {}
    sources = [ROOT / "ontology" / "concepts.yaml"]
    sources += [project / n for n in ("product.yaml", "generated.yaml", "signals.generated.yaml")]
    for path in sources:
        if not path.exists():
            continue
        for key, items in (yaml.safe_load(path.read_text()) or {}).items():
            graph.setdefault(key, []).extend(items)
    ids = [n["id"] for items in graph.values() for n in items]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        sys.exit(f"pg build: an id is defined twice, by people and by the extractor: {dupes}")
    return graph


def schema_for(project: Path) -> tuple[Path, Path, str]:
    """A project with an ontology of its own (ontology.yaml) is built against it."""
    own = project / "ontology.yaml"
    if own.exists():
        return own, project / "shapes.shacl.ttl", "ProjectGraph"
    return SCHEMA, SHAPES, "Graph"


def add_ancestor_types(data: rdflib.Graph, schema: Path) -> None:
    """Type every node with all its ancestors' classes, as onto's graph builder does.

    The shapes check with inference off, so a Feature must also say it is a
    prov:Entity (Node) for a slot whose range is Node to accept it.
    """
    from linkml_runtime.utils.schemaview import SchemaView

    sv = SchemaView(str(schema))
    uri = {c: rdflib.URIRef(sv.get_uri(c, expand=True)) for c in sv.all_classes()}
    for c in sv.all_classes():
        ancestors = [a for a in sv.class_ancestors(c) if a != c]
        for node in list(data.subjects(rdflib.RDF.type, uri[c])):
            for a in ancestors:
                data.add((node, rdflib.RDF.type, uri[a]))


def build(project: Path) -> rdflib.Graph:
    out = project / "build"
    out.mkdir(exist_ok=True)
    merged = out / "merged.yaml"
    merged.write_text(yaml.safe_dump(merge(project), sort_keys=False))
    ttl = out / "graph.ttl"
    convert = Path(sys.executable).with_name("linkml-convert")
    schema, shapes, root_class = schema_for(project)
    subprocess.run(
        [
            str(convert),
            "-s",
            str(schema),
            "-C",
            root_class,
            "-t",
            "ttl",
            "-o",
            str(ttl),
            str(merged),
        ],
        check=True,
    )
    data = rdflib.Graph().parse(ttl)
    add_ancestor_types(data, schema)
    data.serialize(ttl, format="turtle")
    ok, _, report = pyshacl.validate(
        data, shacl_graph=rdflib.Graph().parse(shapes), inference="none"
    )
    if not ok:
        sys.exit("pg build: the graph does not conform to the ontology\n" + report)
    print(f"pg build: {len(data)} triples, conforms, written to {ttl.relative_to(ROOT)}")
    return data


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--repo", help="the product's checkout: also rewrite its repo map")
    a = ap.parse_args()
    build(Path(a.project).resolve())
    if a.repo:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import repomap

        repomap.product_map(Path(a.repo).resolve(), Path(a.project).resolve())
