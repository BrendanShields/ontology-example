"""Export the built graphs and the competency-question answers for the visualiser.

    python -I pg/viz_export.py [--repo <otel-demo checkout>]

Reads projects/*/build/graph.ttl (run pg/build.py first) and writes
viz/data.js, which viz/index.html loads. Every question is run for every value
its parameter can take, so the page can show any answer without a SPARQL
engine in the browser.

Two simplifications for drawing: a Dependency node becomes one edge from the
source service to the target service (it keeps its kind, origin and evidence),
and the Graph container nodes and their membership edges are left out.

The agent-run view replays the paired-run tasks (harness/tasks.yaml) through
the graph: the query each should route to, the slice a coding agent gets back,
whether the slice holds every fact the task needs, and, with --repo, how big
the code behind the answer is. Sizes are estimates (characters / 4), not the
measured paired-run cost, which needs an API key (pg/harness.py).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import ask
import pyoxigraph as ox
import store
import yaml
from graph_json import PROJECTS, Shortener, load_all, value

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "viz" / "data.js"

# Paths asked of CQ-06: one file per module, plus the one pinned by the tests.
EXTRA_PATHS = ["src/ad/src/main/java/oteldemo/AdService.java"]


def run_questions(short: Shortener, nodes: dict) -> list[dict]:
    qs = store.questions()
    out = []
    by_type: dict[tuple[str, str], list[dict]] = {}
    for n in nodes.values():
        for g in n["g"]:
            by_type.setdefault((g, n["t"]), []).append(n)

    def ids(project, t, kind):
        prefix = project + ":" + kind + "/"
        return sorted(
            n["id"][len(prefix) :]
            for n in by_type.get((project, t), [])
            if n["id"].startswith(prefix)
        )

    for project, title in PROJECTS.items():
        s, prefix = store.open_store(ROOT / "projects" / project)
        plans = {
            "CQ-01": [{"capability": c} for c in ids(project, "Capability", "capability")],
            "CQ-02": [{"service": c} for c in ids(project, "Service", "service")],
            "CQ-03": [{"incident": c} for c in ids(project, "Incident", "incident")],
            "CQ-04": [{"incident": c} for c in ids(project, "Incident", "incident")],
            "CQ-05": [
                {"feature": f, "release": r}
                for r in ids(project, "Release", "release")
                for f in ids(project, "Feature", "feature")
            ],
            "CQ-06": [
                {"path": p}
                for p in sorted(
                    {
                        n["a"]["path"] + "/"
                        for n in by_type.get((project, "Module"), [])
                        if isinstance(n["a"].get("path"), str)
                    }
                )
                + [p for p in EXTRA_PATHS if p.startswith("src/") and project == "otel-demo"]
            ]
            if by_type.get((project, "Ownership"))
            else [],
        }
        for qid, runs in plans.items():
            for binding in runs:
                out.append(answer(qs[qid], s, prefix, binding, project, title, short, nodes))
    s, prefix = store.open_all()
    for c in sorted(
        n["id"][len("core:capability/") :] for n in nodes.values() if n["t"] == "CapabilityConcept"
    ):
        out.append(answer(qs["CQ-07"], s, prefix, {"concept": c}, "all", "Both", short, nodes))
    return [a for a in out if a]


def answer(q, s, prefix, binding, project, title, short, nodes) -> dict:
    res = s.query(store.bind(q, prefix, **binding))
    cols = [v.value for v in res.variables]
    rows, hits = [], set()
    for sol in res:
        row = []
        for c in cols:
            term = sol[c]
            if term is None:
                row.append(None)
            elif isinstance(term, ox.NamedNode):
                sid = short(term.value)
                if sid in nodes:
                    hits.add(sid)
                    row.append({"n": sid})
                else:
                    row.append(sid)
            else:
                v = value(term)
                if isinstance(v, str):
                    hits.update(
                        n["id"]
                        for n in nodes.values()
                        if n["l"] == v and project in (*n["g"], "all")
                    )
                row.append(v)
        rows.append(row)
    for name, v in binding.items():
        tmpl = q.params[name]
        if tmpl != "literal":
            sid = (
                ("core:" + tmpl[5:].format(v))
                if tmpl.startswith("core:")
                else (project + ":" + tmpl.format(v))
            )
            if sid in nodes:
                hits.add(sid)
    return {
        "q": q.id,
        "g": project,
        "b": binding,
        "cols": cols,
        "rows": rows,
        "hits": sorted(hits),
    }


# The query each paired-run task should route to, as in harness/route-eval.yaml.
TASK_ROUTES = {
    "T1-place-order": ("CQ-01", {"capability": "place-order"}),
    "T2-catalog-dependents": ("CQ-02", {"service": "product-catalog"}),
    "T3-ad-owner": ("CQ-06", {"path": "src/ad/src/main/java/oteldemo/AdService.java"}),
    "T4-payment-flag": ("CQ-03", {"incident": "payment-50"}),
    "T5-kafka-consumers": ("CQ-01", {"capability": "place-order"}),
    "T6-checkout-changes": ("CQ-05", {"feature": "place-order", "release": "3.2.0"}),
}
CODE_SUFFIXES = {
    ".go",
    ".cs",
    ".java",
    ".kt",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".rs",
    ".rb",
    ".php",
    ".ex",
    ".exs",
    ".cpp",
    ".h",
    ".proto",
    ".yaml",
    ".yml",
    ".toml",
    ".csproj",
    ".lua",
}
SKIP = {"node_modules", "vendor", "genproto", "gen", "generated", "fixtures", "build", ".git"}


def code_chars(path: Path) -> int:
    total = 0
    for f in path.rglob("*"):
        if (
            f.is_file()
            and not SKIP & set(f.parts)
            and (f.suffix in CODE_SUFFIXES or f.name == "Dockerfile")
        ):
            total += f.stat().st_size
    return total


def tokens(chars: int) -> int:
    return round(chars / 4)


def agent_runs(repo: Path | None, nodes: dict) -> dict:
    project = ROOT / "projects" / "otel-demo"
    st, prefix = store.open_store(project)
    qs = store.questions()
    menu = ask.menu(qs, ask.directory(st, prefix))
    tasks = yaml.safe_load((ROOT / "harness" / "tasks.yaml").read_text())["tasks"]
    by_service = {}
    if repo:
        for n in nodes.values():
            if n["t"] == "Module" and "otel-demo" in n["g"] and isinstance(n["a"].get("path"), str):
                d = repo / n["a"]["path"]
                if d.is_dir():
                    by_service[d.name] = tokens(code_chars(d))
    runs = []
    for t in tasks:
        qid, binding = TASK_ROUTES[t["id"]]
        q = qs[qid]
        rows = store.ask(st, prefix, q, **binding)
        head = f"{q.id}: {q.title}  ({', '.join(f'{k}={v}' for k, v in binding.items())})"
        lines = [head] + ["  " + "  ".join(f"{k}={v}" for k, v in r.items()) for r in rows]
        slice_text = "\n".join(lines)
        # Only the answer rows count: the header repeats the task's own words.
        found = "\n".join(lines[1:]).lower()
        covered = {
            f: bool(re.search(rf"(?<![\w-]){re.escape(f.lower())}(?![\w-])", found))
            for f in t["required"]
        }
        services = sorted({v for r in rows for v in r.values() if v in by_service})
        runs.append(
            {
                "id": t["id"],
                "prompt": t["prompt"],
                "required": covered,
                "q": qid,
                "b": binding,
                "sparql": store.bind(q, prefix, **binding),
                "slice": slice_text,
                "slice_tokens": tokens(len(slice_text)),
                "services": {s: by_service[s] for s in services},
            }
        )
    return {
        "menu_tokens": tokens(len(menu) + len(ask.SYSTEM)),
        "repo_tokens": tokens(code_chars(repo / "src") + code_chars(repo / "pb")) if repo else None,
        "graph_triples": sum(1 for _ in st),
        "runs": runs,
    }


def main() -> None:
    repo = Path(sys.argv[sys.argv.index("--repo") + 1]) if "--repo" in sys.argv else None
    short, nodes, edges = load_all()
    qs = store.questions()
    data = {
        "projects": PROJECTS,
        "nodes": list(nodes.values()),
        "edges": edges,
        "questions": [{"id": q.id, "title": q.title, "params": q.params} for q in qs.values()],
        "answers": run_questions(short, nodes),
        "agent": agent_runs(repo, nodes),
        "paired": [
            yaml.safe_load(f.read_text())
            for f in sorted((ROOT / "harness" / "runs").glob("*.yaml"))
        ],
        "windows": yaml.safe_load(
            (ROOT / "projects" / "otel-demo" / "runs" / "scenario-2026-12-14.yaml").read_text()
        )["windows"],
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("window.PG_DATA = " + json.dumps(data, separators=(",", ":")) + ";\n")
    print(f"{len(nodes)} nodes, {len(edges)} edges, {len(data['answers'])} answers -> {OUT}")


if __name__ == "__main__":
    main()
