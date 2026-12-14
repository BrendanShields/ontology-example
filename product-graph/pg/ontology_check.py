"""Check the project ontologies against the core, and list promotion candidates.

    python -I pg/ontology_check.py            # every projects/*/ontology.yaml

A project ontology may extend the core: add classes that specialise a core
class (is_a), and add slots. It may not redefine the core: a class or slot that
reuses a core name, or a class that hangs off nothing in the core, is an error.

A concept that two projects both define, by name or by alias, is a promotion
candidate: it probably belongs in the core. The check lists it for a person to
decide; it never promotes anything itself. Exit status 1 on any error.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

from linkml_runtime.utils.schemaview import SchemaView

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "ontology" / "product.yaml"


def own_elements(path: Path) -> tuple[dict, dict]:
    """The classes and slots a project ontology declares itself, not those it imports."""
    import yaml

    doc = yaml.safe_load(path.read_text())
    return doc.get("classes") or {}, doc.get("slots") or {}


def check(projects: list[Path]) -> tuple[list[str], dict[str, list[str]]]:
    core = SchemaView(str(CORE))
    core_classes = set(core.all_classes())
    core_slots = set(core.all_slots())
    errors: list[str] = []
    seen: dict[str, list[str]] = defaultdict(list)  # normalised term -> ["project: Element"]
    for path in projects:
        project = path.parent.name
        classes, slots = own_elements(path)
        for name, spec in classes.items():
            spec = spec or {}
            if name in core_classes:
                errors.append(
                    f"{project}: class {name} redefines a core class; extend it with is_a instead"
                )
            parent = spec.get("is_a")
            if parent not in core_classes and parent not in classes:
                errors.append(
                    f"{project}: class {name} does not specialise a core class (is_a: {parent})"
                )
            if name == "ProjectGraph":
                continue
            for term in [name, *(spec.get("aliases") or [])]:
                seen[term.lower().replace("_", " ")].append(f"{project}: class {name}")
        for name in slots:
            if name in core_slots:
                errors.append(f"{project}: slot {name} redefines a core slot")
            seen[name.lower().replace("_", " ")].append(f"{project}: slot {name}")
    candidates = {}
    for term, where in sorted(seen.items()):
        if len({w.split(":")[0] for w in where}) > 1:
            candidates[term] = where
    return errors, candidates


def main() -> int:
    paths = sorted((ROOT / "projects").glob("*/ontology.yaml"))
    errors, candidates = check(paths)
    for e in errors:
        print(f"error: {e}")
    if candidates:
        print("promotion candidates (defined in more than one project; a person decides):")
        for term, where in candidates.items():
            print(f"  {term!r}: " + "; ".join(where))
    print(
        f"pg ontology-check: {len(paths)} project ontologies, {len(errors)} error(s), "
        f"{len(candidates)} candidate(s)"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
