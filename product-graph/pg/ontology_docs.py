"""The ontology's own documentation, for the explorer's ontology view.

Reads the core LinkML ontology and each project's ontology and returns every
class the explorer draws: its description, aliases, parent, which ontology
defines it, the layer it sits in, and its fields (range, required, many,
description), with each class's slot_usage applied.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = ("otel-demo", "eshop")

# Where each class sits in the explorer's ontology picture.
LAYERS = {
    "Product": "intent",
    "Feature": "intent",
    "Capability": "intent",
    "CapabilityConcept": "intent",
    "Service": "code",
    "Module": "code",
    "Dependency": "code",
    "Topic": "code",
    "IntegrationEvent": "code",
    "Owner": "ownership",
    "Ownership": "ownership",
    "Release": "change",
    "Change": "change",
    "Incident": "signals",
    "Signal": "signals",
}


def ontology_docs() -> dict:
    """The classes and slots of the core and each project ontology, for the docs view."""
    sources = [("core", ROOT / "ontology" / "product.yaml")] + [
        (name, ROOT / "projects" / name / "ontology.yaml") for name in PROJECTS
    ]
    classes, slots = {}, {}
    for src, path in sources:
        doc = yaml.safe_load(path.read_text())
        for name, s in (doc.get("slots") or {}).items():
            slots.setdefault(name, s or {})
        for name, c in (doc.get("classes") or {}).items():
            if name in LAYERS or name == "Node":
                classes[name] = {"src": src, "c": c or {}}
    out = {}
    for name, entry in classes.items():
        c = entry["c"]
        usage = c.get("slot_usage") or {}
        rows = []
        for sl in c.get("slots") or []:
            s = {**slots.get(sl, {}), **(usage.get(sl) or {})}
            rows.append(
                {
                    "n": sl,
                    "r": s.get("range", "string"),
                    "req": bool(s.get("required")),
                    "multi": bool(s.get("multivalued")),
                    "d": " ".join(str(s.get("description", "")).split()),
                }
            )
        out[name] = {
            "src": entry["src"],
            "layer": LAYERS.get(name, "base"),
            "is_a": c.get("is_a"),
            "d": " ".join(str(c.get("description", "")).split()),
            "aliases": c.get("aliases", []),
            "slots": rows,
        }
    return out
