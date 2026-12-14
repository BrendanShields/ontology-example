"""Write the term index that the editor and browser extensions read.

    python pg/term_index.py

Reads every built project graph (run pg/build.py first), the core and project
ontologies, and the competency questions, and writes ext/terms.json (and the
same data as ext/browser/data/terms.js for the browser extension): every
node with its type, edges and the line of the file that defines it, every
ontology class and slot with its description, and the prefixes a file may use
to name them. The extensions do all their matching and file mapping from this
one file, so they need no SPARQL engine and no Python.

A node is written under its short id (``otel-demo:service/cart``). Source files
name the same node with the project's own prefix (``otel:service/cart``) or a
full IRI; ``aliases`` maps every prefix back to the short one.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import store
import yaml
from graph_json import PROJECTS, load_all

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "ext" / "terms.json"
# The browser extension loads the same data as a script (content scripts cannot read JSON files).
BROWSER_OUT = ROOT / "ext" / "browser" / "data" / "terms.js"

# Attributes worth showing on a hover. The rest stay in the explorer.
KEEP_ATTRS = {
    "path",
    "language",
    "service_kind",
    "reads_flag",
    "owner_kind",
    "path_pattern",
    "precedence",
    "is_fallback",
    "tag",
    "released_on",
    "sha",
    "change_kind",
    "pull_request",
    "triggered_by_flag",
    "started_at",
    "signal_kind",
    "count",
    "out_of",
    "confidence",
    "origin",
    "evidence",
}
ID_LINE = re.compile(r"^\s*-?\s*\{?\s*id:\s*['\"]?([\w.-]+:[^\s'\",}#]+)")


def ontology_files() -> list[tuple[str | None, Path]]:
    out: list[tuple[str | None, Path]] = [(None, ROOT / "ontology" / "product.yaml")]
    out += [(p, ROOT / "projects" / p / "ontology.yaml") for p in PROJECTS]
    return out


def find_line(lines: list[str], section: str, name: str) -> int | None:
    """The 1-based line of ``  name:`` inside the top-level ``section:`` block."""
    inside = False
    for i, line in enumerate(lines, 1):
        if re.match(r"^\S", line):
            inside = line.startswith(section + ":")
        elif inside and re.match(rf"^  {re.escape(name)}:", line):
            return i
    return None


def ontology() -> tuple[dict, dict, dict, dict]:
    classes, slots, enums, prefixes = {}, {}, {}, {}
    for project, path in ontology_files():
        doc = yaml.safe_load(path.read_text())
        lines = path.read_text().splitlines()
        rel = str(path.relative_to(ROOT))
        prefixes.update(doc.get("prefixes") or {})
        for name, c in (doc.get("classes") or {}).items():
            c = c or {}
            classes[name] = {
                "d": " ".join((c.get("description") or "").split()),
                "is_a": c.get("is_a"),
                "slots": list(c.get("slots") or []) + list(c.get("attributes") or {}),
                "required": sorted(
                    k for k, v in (c.get("slot_usage") or {}).items() if (v or {}).get("required")
                ),
                "aliases": c.get("aliases") or [],
                "abstract": bool(c.get("abstract")),
                "project": project,
                "src": {"file": rel, "line": find_line(lines, "classes", name)},
            }
        for name, s in (doc.get("slots") or {}).items():
            s = s or {}
            slots[name] = {
                "d": " ".join((s.get("description") or "").split()),
                "range": s.get("range"),
                "many": bool(s.get("multivalued")),
                "project": project,
                "src": {"file": rel, "line": find_line(lines, "slots", name)},
            }
        for name, e in (doc.get("enums") or {}).items():
            enums[name] = {
                k: " ".join(((v or {}).get("description") or "").split())
                for k, v in (e.get("permissible_values") or {}).items()
            }
    return classes, slots, enums, prefixes


def aliases(prefixes: dict) -> dict[str, str]:
    """Every prefix a file may use -> the short prefix the index uses."""
    out = {"core": "core"}
    for name in PROJECTS:
        ext = yaml.safe_load((ROOT / "projects" / name / "extract.yaml").read_text())
        out[ext["prefix"].rstrip(":")] = name
        out[name] = name
        for p, ns in prefixes.items():
            if ns == ext["namespace"]:
                out[p] = name
            elif ns == ext["namespace"] + "ontology/":
                out[p] = "class"
    for p, ns in prefixes.items():
        if ns == "https://onto.example/ontology/product/":
            out[p] = "class"
    return out


def sources(alias: dict[str, str]) -> dict[str, dict]:
    """Short id -> the file and line where a person or the extractor wrote it."""
    out: dict[str, dict] = {}
    files = sorted((ROOT / "projects").glob("*/*.yaml")) + [ROOT / "ontology" / "concepts.yaml"]
    # Authored files first, so a node defined by a person points at that line.
    files.sort(key=lambda f: ("generated" in f.name, str(f)))
    for f in files:
        rel = str(f.relative_to(ROOT))
        for i, line in enumerate(f.read_text().splitlines(), 1):
            m = ID_LINE.match(line)
            if not m:
                continue
            prefix, rest = m.group(1).split(":", 1)
            short = alias.get(prefix)
            if short and short != "class":
                out.setdefault(f"{short}:{rest}", {"file": rel, "line": i})
    return out


def repositories() -> dict[str, str]:
    out = {}
    for name in PROJECTS:
        doc = yaml.safe_load((ROOT / "projects" / name / "product.yaml").read_text())
        for p in doc.get("products") or []:
            if p.get("repository"):
                out[name] = p["repository"]
    return out


def main() -> None:
    _, nodes, edges = load_all()
    classes, slots, enums, prefixes = ontology()
    alias = aliases(prefixes)
    src = sources(alias)
    for n in nodes.values():
        n["a"] = {k: v for k, v in n["a"].items() if k in KEEP_ATTRS}
        n.pop("iri", None)
        if n["id"] in src:
            n["src"] = src[n["id"]]
    counts: dict[str, int] = {}
    for n in nodes.values():
        counts[n["t"]] = counts.get(n["t"], 0) + 1
    for name, c in classes.items():
        c["count"] = counts.get(name, 0)
    repos = repositories()
    data = {
        "version": 1,
        "projects": {
            p: {"title": t, "repository": repos.get(p), "root": f"projects/{p}"}
            for p, t in PROJECTS.items()
        },
        "aliases": alias,
        "namespaces": {"https://onto.example/projects/" + p + "/": p for p in PROJECTS}
        | {"https://onto.example/core/": "core"},
        "classes": classes,
        "slots": slots,
        "enums": enums,
        "questions": [
            {
                "id": q.id,
                "title": q.title,
                "params": q.params,
                "src": {
                    "file": str(next(store.CQ_DIR.glob(q.id + "-*.rq")).relative_to(ROOT)),
                    "line": 1,
                },
            }
            for q in store.questions().values()
        ],
        "nodes": sorted(nodes.values(), key=lambda n: n["id"]),
        "edges": [[e["s"], e["p"], e["t"]] for e in edges],
    }
    OUT.parent.mkdir(exist_ok=True)
    text = json.dumps(data, separators=(",", ":"), sort_keys=True)
    OUT.write_text(text + "\n")
    BROWSER_OUT.parent.mkdir(parents=True, exist_ok=True)
    BROWSER_OUT.write_text(
        "// Generated from ext/terms.json by pg/term_index.py. Do not edit.\n"
        f"self.PG_TERMS = {text};\n"
    )
    print(
        f"{len(nodes)} nodes, {len(edges)} edges, {len(classes)} classes, "
        f"{len(slots)} slots, {len(src)} source lines -> {OUT.relative_to(ROOT)}"
    )


if __name__ == "__main__":
    main()
