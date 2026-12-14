"""The repo map: files resolve to the graph, and no map is older than what it maps.

Reads the committed maps (projects/*/map/files.json), so no checkout is needed.
Rebuild them with `python -I pg/build.py projects/<name> --repo <checkout>`.
"""

import json
from pathlib import Path

import pytest
import repomap

ROOT = Path(__file__).resolve().parent.parent


def load(project):
    return json.loads((ROOT / "projects" / project / "map" / "files.json").read_text())


@pytest.mark.parametrize("project", ["otel-demo", "eshop"])
def test_the_map_is_built_from_the_current_graph(project):
    assert load(project)["graph_hash"] == repomap.graph_hash(ROOT / "projects" / project), (
        f"projects/{project}/map is older than the graph: rebuild it with --repo"
    )


@pytest.mark.parametrize("project", ["otel-demo", "eshop"])
def test_every_node_a_file_points_at_is_in_the_map(project):
    m = load(project)
    for path, f in m["files"].items():
        for key in ("services", "capabilities", "features"):
            for n in f[key]:
                assert n in m["nodes"], f"{path} points at {n}, which the map does not define"


def test_a_file_resolves_to_its_service_capabilities_and_features():
    f = load("otel-demo")["files"]["src/cart/src/services/CartService.cs"]
    assert f["anchor"] == "module/cart"
    assert f["services"] == ["service/cart"]
    assert f["capabilities"] == ["capability/manage-cart", "capability/place-order"]
    assert f["features"] == ["feature/manage-cart", "feature/place-order"]
    assert "EmptyCart" in {d["name"] for d in f["definitions"]}


def test_a_file_lists_the_graph_facts_it_is_evidence_for():
    f = load("otel-demo")["files"]["src/accounting/Consumer.cs"]
    cited = {(e["node"], e.get("line")) for e in f["evidence_for"]}
    assert ("dependency/accounting--database--astronomy-db", 22) in cited


def test_the_nearest_unit_wins():
    f = load("eshop")["files"]["src/Basket.API/Extensions/Extensions.cs"]
    assert f["anchor"] == "module/basket-api"
    assert f["capabilities"] == ["capability/manage-cart"]


def test_ontology_classes_carry_their_definitions():
    classes = load("otel-demo")["classes"]
    assert {"Feature", "Capability", "Service", "Module"} <= set(classes)


def test_this_folders_own_map_is_current():
    import re

    listed = set(re.findall(r"^\| `([^`]+)` \|", (ROOT / "MAP.md").read_text(), re.MULTILINE))
    gone = sorted(p for p in listed if not (ROOT / p).exists())
    missing = sorted(
        str(p.relative_to(ROOT))
        for p in (ROOT / "pg").glob("*.py")
        if str(p.relative_to(ROOT)) not in listed
    )
    assert not gone and not missing, (
        f"MAP.md is out of date (gone: {gone}, missing: {missing}): run python -I pg/repomap.py --self"
    )
