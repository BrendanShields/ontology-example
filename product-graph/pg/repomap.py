"""Write the repo map: every file in a product's checkout, joined to the graph. No model.

    python -I pg/repomap.py <repo checkout> projects/<name>    # a product's map
    python -I pg/repomap.py --self                            # this folder's own map

The map is the first thing an agent or a person reads before opening code. It
follows pstack's feature-map shape: a short index read first, then one entry per
unit, each with a fixed set of fields, and a check that says when it has drifted.
The difference is that this map is generated on every build, so freezing a file
path into it costs nothing: the next build moves it.

Two outputs for a product, both in <project>/map/:

  MAP.md       the index: one section per service, in the order a reader needs
               (what it is for, where it lives, who owns it, what it touches)
  files.json   every tracked file -> the graph nodes it realises, its owner, its
               definitions (Tree-sitter) and the graph facts it is evidence for

Per-file ontology mapping is derived, never written by people. A file resolves to
the deepest Module or Service whose path contains it, and from there the graph
gives its capabilities, features, owner and dependencies. Files are kept out of
the RDF graph on purpose: there are ~30x more files than nodes, they churn on
every commit, and a slice must stay small. The map is the lookup table that
joins the two, rebuilt from the graph each time.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
import codescan

ROOT = Path(__file__).resolve().parent.parent
MAP_VERSION = 1

SKIP_PARTS = {"node_modules", "vendor", "dist", ".next", "obj", "bin", "target", "__pycache__"}

# Tree-sitter node types that define a name worth listing, across the grammars in
# codescan.GRAMMARS. The name is the node's `name` field (or, for Go types, its spec).
DEFINITIONS = {
    "function_declaration": "function",
    "function_definition": "function",
    "function_item": "function",
    "method_declaration": "method",
    "method_definition": "method",
    "method": "method",
    "constructor_declaration": "constructor",
    "class_declaration": "class",
    "class_definition": "class",
    "class": "class",
    "interface_declaration": "interface",
    "record_declaration": "record",
    "struct_declaration": "struct",
    "struct_item": "struct",
    "enum_declaration": "enum",
    "enum_item": "enum",
    "trait_item": "trait",
    "type_spec": "type",
    "object_declaration": "object",
    "module": "module",
}
MAX_DEFINITIONS = 15


def kind_of(node_id: str) -> str:
    local = node_id.split(":", 1)[-1]
    return local.split("/", 1)[0] if "/" in local else local


def local(node_id: str) -> str:
    return node_id.split(":", 1)[-1]


def tracked_files(repo: Path) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(repo), "ls-files"], capture_output=True, text=True, check=True
    ).stdout.split("\n")
    return sorted(f for f in out if f and not (set(Path(f).parts) & SKIP_PARTS))


def head(repo: Path) -> str:
    r = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True
    )
    return r.stdout.strip() if r.returncode == 0 else ""


def definitions(path: Path) -> list[dict]:
    """Named definitions in a source file, outermost first, capped for a small map."""
    try:
        p = codescan.parser(path.suffix)
    except ImportError:
        return []
    if p is None:
        return []
    source = path.read_bytes()
    found = []
    stack = [(p.parse(source).root_node, 0)]
    while stack:
        node, depth = stack.pop()
        kind = DEFINITIONS.get(node.type)
        if kind:
            name = node.child_by_field_name("name")
            if name is not None:
                text = source[name.start_byte : name.end_byte].decode(errors="ignore")
                found.append(
                    {"name": text, "kind": kind, "line": node.start_point[0] + 1, "_d": depth}
                )
        if depth < 3:
            stack.extend((c, depth + (1 if kind else 0)) for c in node.children)
    found.sort(key=lambda d: (d["_d"], d["line"]))
    for d in found:
        del d["_d"]
    return sorted(found[:MAX_DEFINITIONS], key=lambda d: d["line"])


def line_count(path: Path) -> int:
    try:
        return path.read_bytes().count(b"\n") + 1
    except OSError:
        return 0


def class_definitions(project: Path) -> dict[str, str]:
    """Ontology class -> its definition, core first, the project's own ontology after."""
    out = {}
    for f in (ROOT / "ontology" / "product.yaml", project / "ontology.yaml"):
        if f.exists():
            for name, c in (yaml.safe_load(f.read_text()).get("classes") or {}).items():
                if c and c.get("description"):
                    out[name] = " ".join(c["description"].split())
    return out


class Graph:
    """The merged project graph, indexed the ways the map needs."""

    def __init__(self, project: Path):
        self.data = build.merge(project)
        self.nodes = {n["id"]: n for items in self.data.values() for n in items}
        self.by_key = {k: v for k, v in self.data.items()}
        self.caps_of = defaultdict(list)  # service -> capabilities
        for c in self.data.get("capabilities", []):
            for s in c.get("implemented_by", []):
                self.caps_of[s].append(c["id"])
        self.feats_of = defaultdict(list)  # capability -> features
        for f in self.data.get("features", []):
            for c in f.get("delivers", []):
                self.feats_of[c].append(f["id"])
        self.calls, self.called_by = defaultdict(set), defaultdict(set)
        for d in self.data.get("dependencies", []):
            self.calls[d["source_service"]].add(d["target_service"])
            self.called_by[d["target_service"]].add(d["source_service"])
        self.services_of_module = defaultdict(list)
        for s in self.data.get("services", []):
            for m in s.get("built_from", []):
                self.services_of_module[m].append(s["id"])
        self.changes_of = Counter(
            m for c in self.data.get("changes", []) for m in c.get("touches", [])
        )
        self.incidents_of = Counter(
            s for i in self.data.get("incidents", []) for s in i.get("affects", [])
        )
        # Path anchors, deepest first, so a file resolves to its nearest unit.
        anchors = [
            (n["path"].rstrip("/"), n["id"])
            for key in ("modules", "services")
            for n in self.data.get(key, [])
            if n.get("path")
        ]
        self.anchors = sorted(
            anchors, key=lambda a: (-len(a[0]), not a[1].split(":")[-1].startswith("module"))
        )
        self.rules = sorted(
            self.data.get("ownerships", []), key=lambda r: -int(r.get("precedence", 0))
        )

    def label(self, node_id: str) -> str:
        return self.nodes.get(node_id, {}).get("label", local(node_id))

    def anchor(self, path: str) -> str | None:
        for prefix, node_id in self.anchors:
            if path == prefix or path.startswith(prefix + "/"):
                return node_id
        return None

    def services(self, anchor: str) -> list[str]:
        if kind_of(anchor) == "service":
            return [anchor]
        return self.services_of_module.get(anchor, [])

    def owner(self, path: str) -> list[str]:
        for r in self.rules:
            pat = r["path_pattern"]
            if (
                pat == "*"
                or fnmatch.fnmatch(path, pat)
                or path.startswith(pat.rstrip("*").rstrip("/") + "/")
            ):
                return r.get("owned_by", [])
        return []

    def evidence(self) -> dict[str, list[dict]]:
        """file -> the graph facts that cite it ("path" or "path:line" in evidence)."""
        out = defaultdict(list)
        for n in self.nodes.values():
            for e in n.get("evidence", []) or []:
                m = re.match(r"^([^#:\s]+\.[A-Za-z0-9]+)(?::(\d+))?(?:#.*)?$", str(e))
                if m:
                    entry = {"node": local(n["id"]), "label": n.get("label", "")}
                    if m.group(2):
                        entry["line"] = int(m.group(2))
                    out[m.group(1)].append(entry)
        return out


def file_entry(g: Graph, repo: Path, path: str, evidence: dict) -> dict:
    full = repo / path
    anchor = g.anchor(path)
    services = g.services(anchor) if anchor else []
    caps = sorted({c for s in services for c in g.caps_of.get(s, [])})
    feats = sorted({f for c in caps for f in g.feats_of.get(c, [])})
    entry = {
        "anchor": local(anchor) if anchor else None,
        "services": [local(s) for s in services],
        "capabilities": [local(c) for c in caps],
        "features": [local(f) for f in feats],
        "owners": [g.label(o) for o in g.owner(path)],
        "lines": line_count(full),
    }
    defs = definitions(full) if full.is_file() else []
    if defs:
        entry["definitions"] = defs
    if path in evidence:
        entry["evidence_for"] = sorted(evidence[path], key=lambda e: (e.get("line", 0), e["node"]))
    return entry


def node_index(g: Graph) -> dict[str, dict]:
    """Every node a file can point at, with what an editor hover or a hook shows."""
    out = {}
    for n in g.nodes.values():
        kind = kind_of(n["id"])
        if kind in ("change", "signal"):
            continue
        entry = {"kind": kind, "label": n.get("label", "")}
        for key in ("path", "service_kind", "language", "entry_service", "dependency_kind"):
            if n.get(key) is not None:
                entry[key] = local(n[key]) if key == "entry_service" else n[key]
        if kind == "service":
            entry["capabilities"] = [local(c) for c in g.caps_of.get(n["id"], [])]
            entry["calls"] = sorted(local(s) for s in g.calls.get(n["id"], []))
            entry["called_by"] = sorted(local(s) for s in g.called_by.get(n["id"], []))
            entry["incidents"] = g.incidents_of.get(n["id"], 0)
            entry["changes"] = sum(g.changes_of.get(m, 0) for m in n.get("built_from", []))
        if kind == "capability":
            entry["implemented_by"] = [local(s) for s in n.get("implemented_by", [])]
            entry["features"] = [local(f) for f in g.feats_of.get(n["id"], [])]
        if kind == "feature":
            entry["delivers"] = [local(c) for c in n.get("delivers", [])]
        out[local(n["id"])] = entry
    return dict(sorted(out.items()))


def blast(g: Graph, service: str, depth: int = 3) -> list[str]:
    """Services that call this one, directly or through others."""
    seen, frontier = set(), {service}
    for _ in range(depth):
        frontier = {c for s in frontier for c in g.called_by.get(s, set())} - seen - {service}
        seen |= frontier
    return sorted(seen)


def render_md(g: Graph, project: Path, files: dict, commit: str) -> str:
    product = (g.data.get("products") or [{}])[0]
    services = [s for s in g.data.get("services", [])]
    by_service = defaultdict(list)
    for path, e in files.items():
        for s in e["services"]:
            by_service[s].append(path)
    mapped = sum(1 for e in files.values() if e["anchor"])
    lines = [
        f"# Repo map: {product.get('label', project.name)}",
        "",
        "Generated by `pg/repomap.py` from the product graph and "
        f"{product.get('repository', 'the checkout')}"
        + (f" at `{commit[:12]}`" if commit else "")
        + ". Do not edit: rebuild it.",
        "",
        "Read this index first. Then open the section for the service you are changing, and only",
        "then the code. `files.json` beside this file has every file's capabilities, features,",
        "owner and definitions, for hooks and editors.",
        "",
        f"**{len(files)} files**, {mapped} mapped to a service or module "
        f"({round(100 * mapped / max(len(files), 1))}%).",
        "",
        "## Features",
        "",
        "| Feature | Capabilities | Services |",
        "| --- | --- | --- |",
    ]
    for f in g.data.get("features", []):
        caps = f.get("delivers", [])
        svcs = sorted(
            {g.label(s) for c in caps for s in g.nodes.get(c, {}).get("implemented_by", [])}
        )
        lines.append(
            f"| {f['label']} | {', '.join(g.label(c) for c in caps)} | {', '.join(svcs)} |"
        )
    lines += [
        "",
        "## Services",
        "",
        "| Service | Kind | Path | Files | Callers (blast) | Incidents |",
        "| --- | --- | --- | ---: | ---: | ---: |",
    ]
    for s in sorted(services, key=lambda s: (-len(blast(g, s["id"])), s["label"])):
        lines.append(
            f"| [{s['label']}](#{s['label'].lower().replace('.', '')}) "
            f"| {s.get('service_kind', '')} | `{s.get('path', '-')}` "
            f"| {len(by_service[local(s['id'])])} | {len(blast(g, s['id']))} "
            f"| {g.incidents_of.get(s['id'], 0)} |"
        )
    for s in sorted(services, key=lambda s: s["label"]):
        sid = s["id"]
        caps = g.caps_of.get(sid, [])
        feats = sorted({f for c in caps for f in g.feats_of.get(c, [])})
        owners = sorted({o for p in by_service[local(sid)] for o in files[p]["owners"]})
        lines += ["", f"### {s['label']}", ""]
        lines.append(
            f"- **For:** {', '.join(g.label(c) for c in caps) or 'no capability yet'}"
            + (f" (features: {', '.join(g.label(f) for f in feats)})" if feats else "")
        )
        lines.append(
            f"- **Lives in:** `{s.get('path', '-')}`"
            + (f", {s['language']}" if s.get("language") else "")
        )
        if owners:
            lines.append(f"- **Owner:** {', '.join(owners)}")
        if g.calls.get(sid):
            lines.append(f"- **Calls:** {', '.join(sorted(g.label(x) for x in g.calls[sid]))}")
        radius = blast(g, sid)
        if radius:
            lines.append(f"- **Breaks if changed:** {', '.join(g.label(x) for x in radius)}")
        key = sorted(
            by_service[local(sid)],
            key=lambda p: (
                -len(files[p].get("evidence_for", [])),
                -len(files[p].get("definitions", [])),
                p,
            ),
        )[:5]
        key = [p for p in key if files[p].get("evidence_for") or files[p].get("definitions")]
        if key:
            lines.append("- **Start with:** " + ", ".join(f"`{p}`" for p in key))
    unmapped = Counter(
        (p.split("/")[0] if "/" in p else ".") for p, e in files.items() if not e["anchor"]
    )
    if unmapped:
        lines += [
            "",
            "## Not in the graph",
            "",
            "Folders whose files no service or module claims:",
            "",
        ]
        lines += [f"- `{d}/` {n} files" for d, n in unmapped.most_common(10)]
    return "\n".join(lines) + "\n"


def product_map(repo: Path, project: Path) -> dict:
    g = Graph(project)
    evidence = g.evidence()
    files = {p: file_entry(g, repo, p, evidence) for p in tracked_files(repo)}
    commit = head(repo)
    out = project / "map"
    out.mkdir(exist_ok=True)
    data = {
        "version": MAP_VERSION,
        "project": project.name,
        "prefix": yaml.safe_load((project / "extract.yaml").read_text())["prefix"],
        "repository": (g.data.get("products") or [{}])[0].get("repository"),
        "commit": commit,
        "graph_hash": graph_hash(project),
        "classes": class_definitions(project),
        "nodes": node_index(g),
        "files": files,
    }
    (out / "files.json").write_text(dump(data))
    (out / "MAP.md").write_text(render_md(g, project, files, commit))
    mapped = sum(1 for e in files.values() if e["anchor"])
    print(f"pg map: {len(files)} files, {mapped} mapped, written to {out.relative_to(ROOT)}")
    return data


def dump(data: dict) -> str:
    """JSON with one line per node and per file, so a rebuild diffs line by line."""
    parts = []
    for key, value in data.items():
        if isinstance(value, dict) and key in ("classes", "nodes", "files"):
            rows = [
                f"  {json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}"
                for k, v in value.items()
            ]
            parts.append(f" {json.dumps(key)}: {{\n" + ",\n".join(rows) + "\n }")
        else:
            parts.append(f" {json.dumps(key)}: {json.dumps(value)}")
    return "{\n" + ",\n".join(parts) + "\n}\n"


def graph_hash(project: Path) -> str:
    """A hash of the graph's sources, so a map can tell it is older than the graph."""
    h = hashlib.sha256()
    for n in ("product.yaml", "generated.yaml", "signals.generated.yaml"):
        f = project / n
        if f.exists():
            h.update(f.read_bytes())
    return h.hexdigest()[:16]


# --- this folder's own map ----------------------------------------------------

SELF_SECTIONS = [
    ("pg", "Pipeline and tools (one script per step)"),
    ("cq", "Competency questions"),
    ("ontology", "Ontology"),
    ("projects", "Projects"),
    ("claude-plugin", "Claude Code plugin"),
    ("harness", "Paired-run harness"),
    ("tests", "Tests"),
    ("viz", "Explorer"),
    ("docs", "Notes"),
]


def purpose(path: Path) -> str:
    """The first sentence a file gives about itself: docstring, header comment or H1."""
    try:
        text = path.read_text(errors="ignore")
    except (OSError, UnicodeDecodeError):
        return ""
    if path.suffix == ".py":
        m = re.search(r'^(?:#![^\n]*\n)?\s*"""(.+?)(?:\n\n|""")', text, re.DOTALL)
        if m:
            return " ".join(m.group(1).split())
    if path.suffix == ".rq":
        m = re.search(r"^# (CQ-\d+: .+)$", text, re.MULTILINE)
        if m:
            return m.group(1)
    if path.suffix == ".md":
        fm = re.search(r"^description:\s*(.+)$", text, re.MULTILINE)
        if fm:
            return fm.group(1).strip().strip('"')
        m = re.search(r"^# (.+)$", text, re.MULTILINE)
        if m:
            return m.group(1)
    for line in text.splitlines()[:5]:
        if line.startswith(("# ", "// ")) and len(line) > 4:
            return line.lstrip("#/ ").strip()
    if path.suffix == ".json":
        try:
            desc = json.loads(text).get("description")
            if desc:
                return desc
        except (ValueError, AttributeError):
            pass
    return ""


def self_files() -> list[str]:
    skip = {"build", "map", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules"}
    out = []
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if (
            p.is_file()
            and not (set(rel.parts) & skip)
            and not rel.name.startswith(".")
            and rel.name != "MAP.md"
        ):
            if (
                rel.suffix in {".pyc", ".LICENSE"}
                or rel.name.endswith(".min.js")
                or rel.name == "data.js"
            ):
                continue
            out.append(str(rel))
    return out


def self_map() -> str:
    files = self_files()
    lines = [
        "# Repo map: product-graph",
        "",
        "Generated by `python -I pg/repomap.py --self` from each file's own first line. Do not",
        "edit: fix the file's docstring or header instead, then rebuild. `pytest` fails when this",
        "map names a file that is gone or leaves out a pipeline script.",
        "",
        "Read top to bottom: the pipeline runs in the order the `pg/` table lists it.",
    ]
    for top, title in SELF_SECTIONS:
        group = [f for f in files if f.split("/")[0] == top]
        if not group:
            continue
        lines += ["", f"## {title}", "", "| File | What it is |", "| --- | --- |"]
        if top == "projects":
            for proj in sorted({f.split("/")[1] for f in group}):
                parts = sorted(
                    {"/".join(f.split("/")[2:]) for f in group if f.split("/")[1] == proj}
                )
                lines.append(
                    f"| `projects/{proj}/` | {', '.join(f'`{p}`' for p in parts if '/' not in p)} |"
                )
            continue
        for f in group:
            lines.append(f"| `{f}` | {purpose(ROOT / f).replace('|', '/')} |")
    rest = [f for f in files if "/" not in f]
    if rest:
        lines += ["", "## Top level", "", "| File | What it is |", "| --- | --- |"]
        lines += [f"| `{f}` | {purpose(ROOT / f).replace('|', '/')} |" for f in rest]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if sys.argv[1:] == ["--self"]:
        (ROOT / "MAP.md").write_text(self_map())
        print("pg map: wrote MAP.md")
    else:
        product_map(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
