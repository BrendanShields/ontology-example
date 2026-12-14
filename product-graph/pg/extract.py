"""Generate the code, dependency and change parts of a project graph. No model.

    python -I pg/extract.py <repo checkout> <project dir> [--from TAG --to TAG]

Writes <project dir>/generated.yaml in the shape of the ontology's Graph class:
Services and Modules from the deploy manifests, Dependencies from the code and
the manifests, and Releases and Changes from git. Every node records its origin
and its evidence.

The code is read with Tree-sitter (pg/codescan.py): a dependency or a flag read is a
string literal or identifier in code, never a comment. Config files a service
ships are matched as text and count as manifests.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aspire
import codescan
import events

SOURCE_SUFFIXES = {
    ".properties",
    ".yaml",
    ".yml",
    ".go",
    ".cs",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".java",
    ".kt",
    ".rs",
    ".rb",
    ".php",
    ".cpp",
    ".h",
    ".ex",
}
SKIP_DIRS = {
    "node_modules",
    "cypress",
    "e2e",
    "__tests__",
    "spec",
    "vendor",
    "build",
    "dist",
    ".next",
    "obj",
    "bin",
    "target",
    "test",
    "tests",
}
LANG = {
    ".go": "go",
    ".cs": "csharp",
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".java": "java",
    ".kt": "kotlin",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".cpp": "cpp",
    ".ex": "elixir",
}


def load_config(project: Path) -> dict:
    return yaml.safe_load((project / "extract.yaml").read_text())


def compose_services(repo: Path, cfg: dict) -> dict[str, dict]:
    services: dict[str, dict] = {}
    for f in cfg["compose_files"]:
        doc = yaml.safe_load((repo / f).read_text())
        for name, spec in (doc.get("services") or {}).items():
            if name in cfg.get("ignore_services", []):
                continue
            entry = services.setdefault(name, {"files": [], "env": set(), "depends_on": set()})
            entry["files"].append(f)
            env = spec.get("environment") or []
            if isinstance(env, dict):
                env = [f"{k}={v}" for k, v in env.items()]
            entry["env"].update(e.split("=", 1)[0] for e in env)
            deps = spec.get("depends_on") or []
            entry["depends_on"].update(deps if isinstance(deps, list) else deps.keys())
    return services


def aspire_services(repo: Path, cfg: dict, paths: dict, kinds: dict):
    """The same shape as compose_services, read from a .NET Aspire AppHost.

    A resource's name is how its clients find it, so the name and the URLs built
    from it ("http://basket-api", "https+http://catalog-api") are its address
    variables. A reference to a project whose code has .proto files is gRPC.
    """
    apphost = cfg["aspire_apphost"]
    resources = aspire.read_apphost(repo / apphost)
    apphost_dir = (repo / apphost).parent
    addr: dict[str, list] = {}
    for name, r in resources.items():
        if name in cfg.get("ignore_services", []):
            continue
        kinds.setdefault(name, r["kind"])
        if r.get("path"):
            paths.setdefault(
                name, str((apphost_dir / r["path"]).resolve().relative_to(repo.resolve()))
            )
        if r["kind"] == "application":
            root = repo / paths[name]
            kind = "grpc" if any(root.rglob("*.proto")) else "http"
        else:
            kind = {"datastore": "database", "broker": "messaging"}.get(r["kind"], "http")
        for spelling in (name, f"http://{name}", f"https://{name}", f"https+http://{name}"):
            addr[spelling] = [name, kind]
    found = {}
    for name, r in resources.items():
        if name in cfg.get("ignore_services", []):
            continue
        refs = {t for t, how, _ in r["references"] if how == "WithReference"}
        waits = {t for t, how, _ in r["references"] if how == "WaitFor"} - refs
        found[name] = {"files": [apphost], "env": refs, "depends_on": waits}
    return found, addr


def source_files(root: Path):
    for p in sorted(root.rglob("*")):
        if (
            p.suffix in SOURCE_SUFFIXES
            and p.is_file()
            and not (set(p.relative_to(root).parts[:-1]) & SKIP_DIRS)
        ):
            yield p


def main_language(root: Path) -> str | None:
    counts: dict[str, int] = {}
    for p in source_files(root):
        if p.suffix in LANG:
            counts[LANG[p.suffix]] = counts.get(LANG[p.suffix], 0) + 1
    return max(counts, key=counts.get) if counts else None


def extract(repo: Path, project: Path, from_tag: str | None, to_tag: str | None) -> dict:
    cfg = load_config(project)
    ns = cfg["prefix"]

    def sid(n: str) -> str:
        return f"{ns}service/{n}"

    paths = dict(cfg.get("service_paths", {}))
    kinds = dict(cfg.get("service_kinds", {}))
    if cfg.get("aspire_apphost"):
        found, addr = aspire_services(repo, cfg, paths, kinds)
    else:
        found = compose_services(repo, cfg)
        addr = cfg["address_variables"]  # variable -> (target service, dependency kind)
    flags = []
    if cfg.get("flag_file"):
        import json

        flags = sorted(json.loads((repo / cfg["flag_file"]).read_text())["flags"])

    services, modules, deps = [], [], {}

    def add_dep(src, var, origin, evidence):
        target, kind = addr[var]
        if target == src or target not in found:
            return
        key = (src, target, kind)
        d = deps.setdefault(
            key,
            {
                "id": f"{ns}dependency/{src}--{kind}--{target}",
                "label": f"{src} -> {target} ({kind})",
                "origin": origin,
                "source_service": sid(src),
                "target_service": sid(target),
                "dependency_kind": kind,
                "evidence": [],
            },
        )
        if origin == "parser":
            d["origin"] = "parser"  # the code outranks the manifest
        d["evidence"].append(evidence)

    for name, info in sorted(found.items()):
        svc = {
            "id": sid(name),
            "label": name,
            "origin": "manifest",
            "service_kind": kinds.get(name, "application"),
            "evidence": sorted(set(info["files"])),
        }
        path = paths.get(name, f"src/{name}")
        root = repo / path
        if root.is_dir():
            svc["path"] = path
            lang = main_language(root)
            if lang and svc["service_kind"] == "application":
                svc["language"] = lang
                mid = f"{ns}module/{name}"
                svc["built_from"] = [mid]
                modules.append(
                    {"id": mid, "label": path, "origin": "parser", "path": path, "language": lang}
                )
            # the code: which address variables does this service read?
            pattern = re.compile(r"\b(" + "|".join(map(re.escape, addr)) + r")\b")
            names = set(addr) | set(flags)
            read = set()
            for f in source_files(root):
                rel = f.relative_to(repo)
                hits = codescan.mentions(f, names)
                if hits is None:
                    # no grammar: a config file the service ships (Spring, appsettings).
                    # It is not code, so what it names counts as a manifest.
                    for i, line in enumerate(f.read_text(errors="ignore").splitlines(), 1):
                        for var in pattern.findall(line):
                            add_dep(name, var, "manifest", f"{rel}:{i}")
                    continue
                for word, line_no in hits:
                    if word in addr:
                        add_dep(name, word, "parser", f"{rel}:{line_no}")
                    else:
                        read.add(word)
            if read:
                svc["reads_flag"] = sorted(read)
        services.append(svc)
        # the manifest: variables it is given, and what it must start after
        for var in sorted(info["env"] & addr.keys()):
            add_dep(name, var, "manifest", f"{info['files'][0]}#services.{name}.environment.{var}")
        for other in sorted(info["depends_on"]):
            if other in found and not any(k[0] == name and k[1] == other for k in deps):
                deps[(name, other, "startup_order")] = {
                    "id": f"{ns}dependency/{name}--startup_order--{other}",
                    "label": f"{name} -> {other} (startup_order)",
                    "origin": "manifest",
                    "source_service": sid(name),
                    "target_service": sid(other),
                    "dependency_kind": "startup_order",
                    "evidence": [f"{info['files'][0]}#services.{name}.depends_on.{other}"],
                }

    for d in deps.values():  # keep evidence short: the first three places it was seen
        d["evidence"] = sorted(set(d["evidence"]))[:3]

    graph = {
        "services": services,
        "modules": modules,
        "dependencies": sorted(deps.values(), key=lambda d: d["id"]),
    }
    if cfg.get("csharp_integration_events"):
        by_label = {s["label"]: s["path"] for s in services if s.get("path")}
        graph["integration_events"] = [
            {
                "id": f"{ns}event/{name}",
                "label": name,
                "origin": "parser",
                "published_by": [sid(s) for s in sorted(e["published_by"])],
                "subscribed_by": [sid(s) for s in sorted(e["subscribed_by"])],
                "evidence": sorted(
                    set(e["published_by"].values()) | set(e["subscribed_by"].values())
                )[:4],
            }
            for name, e in sorted(events.scan(repo, by_label).items())
        ]
    if from_tag and to_tag:
        graph.update(
            changes_between(repo, ns, from_tag, to_tag, {m["path"]: m["id"] for m in modules})
        )
    return graph


DEP_RE = re.compile(
    r"^((chore|fix)\(deps\)|bump |chore\(deps-dev\))|lock file maintenance|update dependency",
    re.IGNORECASE,
)
KIND_RE = re.compile(r"^(feat|fix|chore|docs|ci|test|refactor|perf|build|revert)\b", re.IGNORECASE)


def change_kind(subject: str) -> str:
    """Conventional-commit prefix first; the model tier takes over when this guesses."""
    if DEP_RE.search(subject):
        return "dependency"
    m = KIND_RE.match(subject)
    if m:
        k = m.group(1).lower()
        return {
            "feat": "feature",
            "fix": "fix",
            "revert": "fix",
            "perf": "feature",
            "refactor": "chore",
        }.get(k, "chore")
    if subject.lower().startswith("revert"):
        return "fix"
    return (
        "feature"  # "[cart] Add ..." and plain sentences in this repository add or change behaviour
    )


def changes_between(repo: Path, ns: str, a: str, b: str, module_by_path: dict[str, str]) -> dict:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
        ).stdout

    releases = []
    for tag, prev in ((a, None), (b, a)):
        r = {
            "id": f"{ns}release/{tag}",
            "label": tag,
            "origin": "parser",
            "tag": tag,
            "released_on": git("log", "-1", "--format=%cs", tag).strip(),
            "evidence": [f"git tag {tag}"],
        }
        if prev:
            r["follows"] = f"{ns}release/{prev}"
        releases.append(r)
    out = git("log", "--format=%x1e%H%x1f%s", "--name-only", f"{a}..{b}", "--", *module_by_path)
    changes = []
    for rec in out.split("\x1e")[1:]:
        head, *files = rec.strip().split("\n")
        sha, subject = head.split("\x1f", 1)
        touched = sorted(
            {mid for f in files if f for p, mid in module_by_path.items() if f.startswith(p + "/")}
        )
        if not touched:
            continue
        c = {
            "id": f"{ns}change/{sha[:12]}",
            "label": subject,
            "origin": "parser",
            "sha": sha,
            "summary": subject,
            "change_kind": change_kind(subject),
            "touches": touched,
            "in_release": f"{ns}release/{b}",
        }
        pr = re.search(r"\(#(\d+)\)\s*$", subject)
        if pr:
            c["pull_request"] = int(pr.group(1))
        changes.append(c)
    return {"releases": releases, "changes": changes}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", type=Path)
    ap.add_argument("project", type=Path)
    ap.add_argument("--from", dest="from_tag")
    ap.add_argument("--to", dest="to_tag")
    a = ap.parse_args()
    g = extract(a.repo, a.project, a.from_tag, a.to_tag)
    (a.project / "generated.yaml").write_text(
        "# Generated by pg/extract.py. Do not edit.\n"
        + yaml.safe_dump(g, sort_keys=False, width=140)
    )
    print({k: len(v) for k, v in g.items()})
