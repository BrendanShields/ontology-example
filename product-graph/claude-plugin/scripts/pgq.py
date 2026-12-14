#!/usr/bin/env python3
"""pgq: the product graph from the terminal, for Claude Code's hooks, commands and status line.

    pgq where <file>              what a file realises: service, capabilities, features, owner
    pgq node <name>               one node's definition and its neighbours
    pgq blast <name|file>         what breaks if it changes: callers, capabilities, features
    pgq slice <name> [--budget N] the smallest context that explains a node, under N tokens
    pgq map                       the repo map index (MAP.md) for the current project
    pgq projects                  the projects with a map
    pgq cq list | cq run <CQ> <args...>   competency questions (needs the graph's Python env)
    pgq view [--project P] [--file F]  everything the Claude Code pane draws, as JSON
    pgq status                    one line for a status line (reads Claude Code's JSON on stdin)
    pgq hook <event>              Claude Code hook entry point (reads the hook JSON on stdin)

Standard library only, so hooks start in milliseconds and need no virtualenv. It
reads the maps that pg/repomap.py writes (projects/<name>/map/files.json). It
finds them in $PG_HOME, in a product-graph folder at or above the working
directory, or in the product-graph folder this plugin was loaded from. The
current project is $PG_PROJECT, or the one whose repository is
the git remote of the working directory.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from functools import cache
from pathlib import Path

TOKENS_PER_CHAR = 0.25


# --- finding the graph ---------------------------------------------------------


@cache
def home() -> Path | None:
    env = os.environ.get("PG_HOME")
    if env and (Path(env) / "projects").is_dir():
        return Path(env).resolve()
    here = Path.cwd().resolve()
    plugin_home = (
        Path(__file__).resolve().parents[2]
    )  # loaded in place: product-graph/claude-plugin/scripts
    for d in (here, *here.parents, plugin_home):
        for cand in (d, d / "product-graph"):
            if (cand / "projects").is_dir() and (cand / "pg" / "repomap.py").exists():
                return cand
    return None


@cache
def maps() -> dict[str, dict]:
    h = home()
    if h is None:
        return {}
    out = {}
    for f in sorted(h.glob("projects/*/map/files.json")):
        try:
            out[f.parent.parent.name] = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
    return out


def git(cwd: Path, *args: str) -> str:
    try:
        r = subprocess.run(
            ["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=3
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def norm_repo(url: str | None) -> str:
    if not url:
        return ""
    url = re.sub(r"^git@([^:]+):", r"https://\1/", url.strip())
    return re.sub(r"(\.git)?/?$", "", url).lower()


def project_for(cwd: Path) -> str | None:
    env = os.environ.get("PG_PROJECT")
    if env and env in maps():
        return env
    remote = norm_repo(git(cwd, "remote", "get-url", "origin"))
    for name, m in maps().items():
        if remote and norm_repo(m.get("repository")) == remote:
            return name
    return None


def locate(path: str, cwd: Path | None = None) -> tuple[str, str] | None:
    """(project, path in its repo) for a file, from a checkout or a repo-relative path."""
    cwd = cwd or Path.cwd()
    p = Path(path)
    full = (cwd / p).resolve() if not p.is_absolute() else p
    top = git(full.parent if full.parent.exists() else cwd, "rev-parse", "--show-toplevel")
    if top:
        proj = project_for(Path(top))
        rel = str(full.relative_to(top)) if full.is_relative_to(top) else path
        if proj and rel in maps()[proj]["files"]:
            return proj, rel
    rel = path.lstrip("./")
    preferred = project_for(cwd)
    for name in sorted(maps(), key=lambda n: n != preferred):
        if rel in maps()[name]["files"]:
            return name, rel
        hits = [f for f in maps()[name]["files"] if f.endswith("/" + rel)]
        if len(hits) == 1:
            return name, hits[0]
    return None


def resolve_node(name: str, project: str | None) -> tuple[str, str] | None:
    """(project, node key) for 'cart', 'service/cart', 'otel:service/cart' or a label."""
    name = name.split(":", 1)[-1].strip()
    order = sorted(maps(), key=lambda n: n != project)
    for proj in order:
        nodes = maps()[proj]["nodes"]
        if name in nodes:
            return proj, name
    kinds = (
        "service",
        "capability",
        "feature",
        "module",
        "owner",
        "incident",
        "topic",
        "integration_event",
    )
    for proj in order:
        for kind in kinds:
            if f"{kind}/{name}" in maps()[proj]["nodes"]:
                return proj, f"{kind}/{name}"
    for proj in order:
        for key, n in maps()[proj]["nodes"].items():
            if n.get("label", "").lower() == name.lower():
                return proj, key
    return None


# --- what the graph says -------------------------------------------------------


def label(m: dict, key: str) -> str:
    return m["nodes"].get(key, {}).get("label", key.split("/", 1)[-1])


def labels(m: dict, keys) -> str:
    return ", ".join(label(m, k) for k in keys) or "none"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def callers(m: dict, service: str, depth: int = 3) -> list[str]:
    seen, frontier = set(), {service}
    for _ in range(depth):
        frontier = {c for s in frontier for c in m["nodes"].get(s, {}).get("called_by", [])}
        frontier -= seen | {service}
        seen |= frontier
    return sorted(seen)


def services_of(m: dict, key: str) -> list[str]:
    n = m["nodes"].get(key, {})
    if n.get("kind") == "service":
        return [key]
    if n.get("kind") == "capability":
        return n.get("implemented_by", [])
    if n.get("kind") == "feature":
        return sorted(
            {
                s
                for c in n.get("delivers", [])
                for s in m["nodes"].get(c, {}).get("implemented_by", [])
            }
        )
    if n.get("kind") == "module":
        return sorted(
            k
            for k, v in m["nodes"].items()
            if v.get("kind") == "service" and v.get("path") == n.get("path")
        )
    return []


def where(path: str) -> str:
    hit = locate(path)
    if not hit:
        return f"{path}: not in any repo map"
    proj, rel = hit
    m = maps()[proj]
    f = m["files"].get(rel)
    if f is None:
        return f"{rel}: not in the {proj} map (new file, or the map is older than the checkout)"
    if not f["anchor"]:
        return f"{rel} ({proj}): no service or module claims this file" + (
            f"; owner {', '.join(f['owners'])}" if f["owners"] else ""
        )
    lines = [f"{rel}  ({proj})"]
    lines.append(
        f"  part of   {labels(m, f['services']) if f['services'] else label(m, f['anchor'])}"
    )
    lines.append(f"  for       {labels(m, f['capabilities'])}")
    lines.append(f"  features  {labels(m, f['features'])}")
    if f["owners"]:
        lines.append(f"  owner     {', '.join(f['owners'])}")
    radius = sorted({c for s in f["services"] for c in callers(m, s)})
    if radius:
        lines.append(f"  breaks    {labels(m, radius)} (if its contract changes)")
    for e in f.get("evidence_for", [])[:6]:
        at = f":{e['line']}" if e.get("line") else ""
        lines.append(f"  evidence  {e['label'] or e['node']}  ({rel}{at})")
    if f.get("definitions"):
        lines.append(
            "  defines   " + ", ".join(f"{d['name']}:{d['line']}" for d in f["definitions"][:10])
        )
    return "\n".join(lines)


def blast(target: str) -> str:
    proj_hint = project_for(Path.cwd())
    hit = locate(target)
    file_rel = None
    if hit and hit[1] in maps()[hit[0]]["files"]:
        proj, file_rel = hit
        m = maps()[proj]
        roots = m["files"][file_rel]["services"]
        what = file_rel
    else:
        node = resolve_node(target, proj_hint)
        if not node:
            return f"{target}: no file or node by that name in any map"
        proj, key = node
        m = maps()[proj]
        roots = services_of(m, key)
        what = f"{m['nodes'][key]['kind']} {label(m, key)}"
    if not roots:
        return f"{what} ({proj}): no service behind it, so no runtime blast radius in the graph"
    direct = sorted({c for s in roots for c in m["nodes"][s].get("called_by", [])} - set(roots))
    radius = sorted({c for s in roots for c in callers(m, s)} - set(roots))
    hit_services = set(roots) | set(radius)
    caps = sorted({c for s in hit_services for c in m["nodes"].get(s, {}).get("capabilities", [])})
    feats = sorted({f for c in caps for f in m["nodes"].get(c, {}).get("features", [])})
    incidents = sum(m["nodes"][s].get("incidents", 0) for s in roots)
    changes = sum(m["nodes"][s].get("changes", 0) for s in roots)
    files = [p for p, f in m["files"].items() if set(f["services"]) & set(roots)]
    lines = [f"Blast radius of {what} ({proj})", ""]
    lines.append(
        f"  changes   {labels(m, roots)}  ({plural(len(files), 'file')}, "
        f"{plural(changes, 'commit')} in the graph, {plural(incidents, 'incident')})"
    )
    lines.append(f"  callers   {labels(m, direct)}  (direct)")
    if set(radius) - set(direct):
        lines.append(f"  then      {labels(m, sorted(set(radius) - set(direct)))}  (through them)")
    lines.append(f"  at risk   {len(caps)} capabilities: {labels(m, caps)}")
    lines.append(f"  users see {len(feats)} features: {labels(m, feats)}")
    owners = sorted({o for p in files for o in m["files"][p]["owners"]})
    if owners:
        lines.append(f"  review    {', '.join(owners)}")
    lines += [
        "",
        "From the dependency graph (code and manifests). Runtime-only paths, such as a flag",
        "that changes behaviour, are in the graph only once signals tag them: check",
        "`pgq node` for incidents.",
    ]
    return "\n".join(lines)


def node(name: str) -> str:
    hit = resolve_node(name, project_for(Path.cwd()))
    if not hit:
        return f"{name}: no node by that name in any map"
    proj, key = hit
    m = maps()[proj]
    n = m["nodes"][key]
    cls = n["kind"].title().replace("_", "")
    lines = [f"{label(m, key)}  [{cls}] {proj}:{key}"]
    others = [p for p in maps() if p != proj and key in maps()[p]["nodes"]]
    if others:
        lines.append(f"  also in        {', '.join(others)} (set PG_PROJECT to choose)")
    if m.get("classes", {}).get(cls):
        lines.append(f"  a {cls} is: {m['classes'][cls]}")
    for field, value in n.items():
        if field in ("kind", "label"):
            continue
        if isinstance(value, list):
            value = (
                labels(m, value)
                if value and isinstance(value[0], str) and "/" in value[0]
                else ", ".join(map(str, value)) or "none"
            )
        lines.append(f"  {field:<14} {value}")
    files = [
        p
        for p, f in m["files"].items()
        if key in (f["anchor"], *f["services"], *f["capabilities"], *f["features"])
    ]
    if files:
        lines.append(f"  files          {len(files)}, e.g. " + ", ".join(files[:4]))
    return "\n".join(lines)


def slice_(name: str, budget: int = 1500) -> str:
    """The node, then its neighbours by distance, until the token budget is spent."""
    hit = resolve_node(name, project_for(Path.cwd()))
    if not hit:
        return f"{name}: no node by that name in any map"
    proj, key = hit
    m = maps()[proj]

    def neighbours(k: str) -> list[str]:
        n = m["nodes"].get(k, {})
        out = []
        for field in (
            "capabilities",
            "calls",
            "called_by",
            "implemented_by",
            "features",
            "delivers",
        ):
            out += n.get(field, [])
        if n.get("entry_service"):
            out.append(n["entry_service"])
        return [x for x in out if x in m["nodes"]]

    def render(k: str) -> str:
        n = m["nodes"][k]
        parts = [f"{n['kind']} {n['label']}"]
        for field in ("path", "language", "service_kind", "dependency_kind"):
            if n.get(field):
                parts.append(f"{field}={n[field]}")
        for field in (
            "capabilities",
            "calls",
            "called_by",
            "implemented_by",
            "features",
            "delivers",
        ):
            if n.get(field):
                parts.append(f"{field}=[{labels(m, n[field])}]")
        if n.get("incidents"):
            parts.append(f"incidents={n['incidents']}")
        return "- " + " ".join(parts)

    out, seen, frontier, spent = (
        [f"# slice of {label(m, key)} ({proj}), budget {budget} tokens"],
        {key},
        [key],
        0,
    )
    distance = 0
    while frontier:
        nxt = []
        for k in frontier:
            line = render(k) + (f"  (hop {distance})" if distance else "")
            cost = int(len(line) * TOKENS_PER_CHAR) + 1
            if spent + cost > budget:
                out.append(
                    f"# stopped at {spent} tokens; {len(frontier) - frontier.index(k)} nodes"
                    f" at hop {distance} left out"
                )
                return "\n".join(out)
            out.append(line)
            spent += cost
            nxt += [x for x in neighbours(k) if x not in seen]
            seen.update(nxt)
        frontier, distance = nxt, distance + 1
    out.append(f"# whole neighbourhood: {spent} tokens")
    return "\n".join(out)


def map_index() -> str:
    proj = project_for(Path.cwd())
    h = home()
    if h is None:
        return "No product-graph folder found: set PG_HOME"
    path = h / "projects" / proj / "map" / "MAP.md" if proj else h / "MAP.md"
    return path.read_text() if path.exists() else f"{path} does not exist yet"


def projects() -> str:
    if not maps():
        return "No repo maps found" + (
            "" if home() else ": set PG_HOME to the product-graph folder"
        )
    rows = []
    for name, m in maps().items():
        files = m["files"]
        mapped = sum(1 for f in files.values() if f["anchor"])
        kinds = {}
        for n in m["nodes"].values():
            kinds[n["kind"]] = kinds.get(n["kind"], 0) + 1
        rows.append(
            f"{name:<12} {kinds.get('service', 0):>3} services "
            f"{kinds.get('feature', 0):>3} features "
            f"{len(files):>5} files ({round(100 * mapped / max(len(files), 1))}% mapped)  "
            f"{m.get('repository', '')}"
        )
    return "\n".join(rows)


def cq(args: list[str]) -> str:
    h = home()
    py = os.environ.get("PG_PYTHON", sys.executable)
    if not args or args[0] == "list":
        out = []
        for f in sorted((h / "cq").glob("CQ-*.rq")):
            text = f.read_text()
            title = re.search(r"^# (CQ-\d+: .+)$", text, re.MULTILINE).group(1)
            params = re.findall(r"^# bind: (\S+)$", text, re.MULTILINE)
            out.append(f"{title}   params: {', '.join(params) or 'none'}")
        return "\n".join(out)
    if args[0] == "run":
        args = args[1:]
    proj = os.environ.get("PG_PROJECT") or project_for(Path.cwd()) or "otel-demo"
    if "--all" not in args and not (h / "projects" / proj / "build" / "graph.ttl").exists():
        return f"projects/{proj} has no built graph: run python -I pg/build.py projects/{proj}"
    target = "--all" if args[1:2] == ["--all"] else str(h / "projects" / proj)
    rest = [a for a in args[1:] if a != "--all"]
    r = subprocess.run(
        [py, "-I", str(h / "pg" / "store.py"), target, args[0], *rest],
        capture_output=True,
        text=True,
    )
    return (r.stdout + r.stderr).strip()


# --- Claude Code surfaces ------------------------------------------------------


def self_purpose(rel: str) -> str | None:
    """What this folder's own map (MAP.md) says a product-graph file is."""
    h = home()
    if h is None or not (h / "MAP.md").exists():
        return None
    m = re.search(rf"^\| `{re.escape(rel)}` \| (.*) \|$", (h / "MAP.md").read_text(), re.MULTILINE)
    return m.group(1).strip() if m else None


def focus(path: str, cwd: Path) -> dict | None:
    h = home()
    full = Path(path) if Path(path).is_absolute() else (cwd / path)
    if h and full.exists() and full.resolve().is_relative_to(h):
        rel = str(full.resolve().relative_to(h))
        return {
            "path": rel,
            "project": "product-graph",
            "self": True,
            "purpose": self_purpose(rel) or "",
        }
    hit = locate(path, cwd)
    if not hit:
        return {"path": path, "project": None, "mapped": False}
    proj, rel = hit
    m = maps()[proj]
    f = m["files"].get(rel)
    if f is None or not f["anchor"]:
        return {"path": rel, "project": proj, "mapped": False, "owners": f["owners"] if f else []}
    radius = sorted({c for s in f["services"] for c in callers(m, s)})
    return {
        "path": rel,
        "project": proj,
        "mapped": True,
        "services": [label(m, s) for s in f["services"]] or [label(m, f["anchor"])],
        "capabilities": [label(m, c) for c in f["capabilities"]],
        "features": [label(m, x) for x in f["features"]],
        "owners": f["owners"],
        "radius": [label(m, s) for s in radius],
        "definitions": [d["name"] for d in f.get("definitions", [])][:8],
        "evidence": [
            {"fact": e["label"] or e["node"], "line": e.get("line")}
            for e in f.get("evidence_for", [])[:5]
        ],
    }


def view(project: str | None, file: str | None) -> dict:
    cwd = Path.cwd()
    summary = []
    for name, m in maps().items():
        files = m["files"]
        summary.append(
            {
                "name": name,
                "repository": m.get("repository"),
                "services": sum(1 for n in m["nodes"].values() if n["kind"] == "service"),
                "features": sum(1 for n in m["nodes"].values() if n["kind"] == "feature"),
                "files": len(files),
                "mapped": sum(1 for f in files.values() if f["anchor"]),
            }
        )
    summary.sort(key=lambda p: (-p["services"], p["name"]))
    seen = focus(file, cwd) if file else None
    chosen = (
        project
        if project in maps()
        else (seen or {}).get("project")
        if (seen or {}).get("project") in maps()
        else project_for(cwd) or (summary[0]["name"] if summary else None)
    )
    out = {
        "version": 1,
        "project": chosen,
        "projects": summary,
        "focus": seen,
        "fresh": None,
        "commit": None,
        "total_services": 0,
        "features": [],
        "services": [],
    }
    if chosen is None:
        return out
    m = maps()[chosen]
    head_ = git(cwd, "rev-parse", "HEAD") if project_for(cwd) == chosen else ""
    out["commit"] = (m.get("commit") or "")[:12]
    out["fresh"] = (head_ == m.get("commit")) if head_ else None
    files_of = {}
    for f in m["files"].values():
        for s in f["services"]:
            files_of[s] = files_of.get(s, 0) + 1
    services = [k for k, n in m["nodes"].items() if n["kind"] == "service"]
    out["total_services"] = len(services)
    for k, n in m["nodes"].items():
        if n["kind"] == "feature":
            svcs = services_of(m, k)
            out["features"].append(
                {
                    "key": k,
                    "label": n["label"],
                    "capabilities": [label(m, c) for c in n.get("delivers", [])],
                    "services": [label(m, s) for s in svcs],
                    "radius": [
                        label(m, s)
                        for s in sorted({c for s in svcs for c in callers(m, s)} - set(svcs))
                    ],
                }
            )
    for k in services:
        n = m["nodes"][k]
        out["services"].append(
            {
                "key": k,
                "label": n["label"],
                "kind": n.get("service_kind", ""),
                "path": n.get("path"),
                "files": files_of.get(k, 0),
                "capabilities": [label(m, c) for c in n.get("capabilities", [])],
                "callers": [label(m, c) for c in n.get("called_by", [])],
                "radius": [label(m, c) for c in callers(m, k)],
                "incidents": n.get("incidents", 0),
                "changes": n.get("changes", 0),
            }
        )
    out["services"].sort(key=lambda s: (-len(s["radius"]), s["label"]))
    return out


def status() -> str:
    try:
        info = json.load(sys.stdin)
    except ValueError:
        info = {}
    cwd = Path(info.get("workspace", {}).get("current_dir") or info.get("cwd") or Path.cwd())
    proj = project_for(cwd)
    if not maps():
        return "◇ product graph: no map"
    if not proj:
        if home() and cwd.resolve().is_relative_to(home()):
            return f"◆ product-graph · {len(maps())} maps · /pg:map"
        return f"◇ product graph · {len(maps())} maps · not this repo"
    m = maps()[proj]
    kinds = {}
    for n in m["nodes"].values():
        kinds[n["kind"]] = kinds.get(n["kind"], 0) + 1
    head = git(cwd, "rev-parse", "HEAD")
    fresh = "map ✓" if head and head == m.get("commit") else "map behind HEAD"
    counts = f"{kinds.get('feature', 0)} features · {kinds.get('service', 0)} services"
    return f"◆ {proj} · {counts} · {fresh}"


def seen_once(session: str, key: str) -> bool:
    """True the first time a key is seen in a session, so a hook speaks once per unit."""
    marker = (
        Path(tempfile.gettempdir()) / f"pgq-{re.sub(r'[^A-Za-z0-9_-]', '', session) or 'x'}.seen"
    )
    seen = set(marker.read_text().split("\n")) if marker.exists() else set()
    if key in seen:
        return False
    with marker.open("a") as f:
        f.write(key + "\n")
    return True


def hook(event: str) -> None:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    cwd = Path(data.get("cwd") or Path.cwd())
    os.chdir(cwd) if cwd.is_dir() else None
    if event == "SessionStart":
        proj = project_for(cwd)
        if not maps():
            return
        if proj:
            m = maps()[proj]
            ctx = (
                f"This repo has a product graph ({proj}): "
                "features -> capabilities -> services -> files. Before reading code, run "
                "`pgq where <file>`, `pgq blast <service|file>` or `pgq slice <name>` "
                f"(script: {Path(__file__).resolve()}), or the /pg: commands. "
                f"Index: {home()}/projects/{proj}/map/MAP.md "
                f"({len(m['files'])} files, map at {m.get('commit', '')[:12]})."
            )
        elif home() and cwd.resolve().is_relative_to(home().parent):
            ctx = (
                f"product-graph is here ({home()}). Its own map is {home()}/MAP.md; product maps: "
                + ", ".join(maps())
                + ". Use /pg:map, /pg:where, /pg:blast, /pg:slice, /pg:ask."
            )
        else:
            return
        print(
            json.dumps(
                {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": ctx}}
            )
        )
        return
    if event == "PostToolUse":
        tool_input = data.get("tool_input") or {}
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        if not path:
            return
        hit = locate(path, cwd)
        if not hit:
            return
        proj, rel = hit
        f = maps()[proj]["files"].get(rel)
        if not f or not f["anchor"]:
            return
        edit = data.get("tool_name") in ("Edit", "Write", "MultiEdit", "NotebookEdit")
        key = f"{proj}:{f['anchor']}:{'edit' if edit else 'read'}"
        if not seen_once(data.get("session_id", ""), key):
            return
        m = maps()[proj]
        msg = (
            f"[product graph] {rel} is part of "
            f"{labels(m, f['services']) or label(m, f['anchor'])}, "
            f"for {labels(m, f['capabilities'])} (features: {labels(m, f['features'])})."
        )
        if edit:
            radius = sorted({c for s in f["services"] for c in callers(m, s)})
            if radius:
                msg += (
                    f" If its contract changes, {len(radius)} services can break: "
                    f"{labels(m, radius)}."
                )
            if f["owners"]:
                msg += f" Owner: {', '.join(f['owners'])}."
        print(
            json.dumps(
                {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}
            )
        )


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    cmd, args = argv[0], argv[1:]
    if cmd == "hook":
        hook(args[0] if args else "")
        return 0
    if cmd != "status" and home() is None:
        print("pgq: no product-graph folder found. Set PG_HOME to it.", file=sys.stderr)
        return 2
    if cmd == "where" and args:
        print(where(args[0]))
    elif cmd == "node" and args:
        print(node(" ".join(args)))
    elif cmd == "blast" and args:
        print(blast(" ".join(args)))
    elif cmd == "slice" and args:
        budget = 1500
        if "--budget" in args:
            i = args.index("--budget")
            budget, args = int(args[i + 1]), args[:i] + args[i + 2 :]
        print(slice_(" ".join(args), budget))
    elif cmd == "map":
        print(map_index())
    elif cmd == "projects":
        print(projects())
    elif cmd == "cq":
        print(cq(args))
    elif cmd == "view":
        opts = {"--project": None, "--file": None}
        for i, a in enumerate(args):
            if a in opts and i + 1 < len(args):
                opts[a] = args[i + 1]
        print(json.dumps(view(opts["--project"], opts["--file"])))
    elif cmd == "status":
        print(status())
    else:
        print(__doc__.strip())
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
