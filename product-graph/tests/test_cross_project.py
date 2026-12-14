"""Phase 3: a second project, project ontologies, the promotion rule, one cross-project question.

Needs projects/eshop/generated.yaml from `python -I pg/extract.py <eShop checkout>
projects/eshop` (dotnet/eShop at f75cb1d).
"""

from pathlib import Path

import build
import ontology_check
import pytest
import store

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def ask_all():
    for p in ("otel-demo", "eshop"):
        build.build(ROOT / "projects" / p)
    s, prefix = store.open_all()
    qs = store.questions()
    return lambda qid, **kw: store.ask(s, prefix, qs[qid], **kw)


def test_one_question_spans_both_products(ask_all):
    rows = {
        (r["product"], r["entry"], r["entry_language"])
        for r in ask_all("CQ-07", concept="place-order")
    }
    assert rows == {
        ("OpenTelemetry Demo (Astronomy Shop)", "checkout", "go"),
        ("eShop reference application", "ordering-api", "csharp"),
    }


def test_a_concept_only_one_product_has(ask_all):
    rows = ask_all("CQ-07", concept="sign-in")
    assert [r["product"] for r in rows] == ["eShop reference application"]


def test_project_ontologies_extend_the_core_and_share_two_candidates():
    errors, candidates = ontology_check.check(sorted((ROOT / "projects").glob("*/ontology.yaml")))
    assert errors == []
    assert set(candidates) == {"message", "published by"}


def test_a_project_ontology_that_redefines_the_core_is_rejected(tmp_path):
    bad = tmp_path / "bad" / "ontology.yaml"
    bad.parent.mkdir()
    bad.write_text(
        "classes:\n"
        "  Service: {is_a: Node}\n"  # reuses a core class name
        "  Widget: {is_a: Gadget}\n"  # specialises nothing in the core
        "slots:\n"
        "  language: {range: string}\n"  # reuses a core slot
    )
    errors, _ = ontology_check.check([bad])
    assert len(errors) == 3


def test_eshop_events_come_from_the_code(ask_all):
    import yaml

    g = yaml.safe_load((ROOT / "projects" / "eshop" / "generated.yaml").read_text())
    events = {e["label"]: e for e in g["integration_events"]}
    paid = events["OrderStatusChangedToPaidIntegrationEvent"]
    assert paid["published_by"] == ["eshop:service/ordering-api"]
    assert set(paid["subscribed_by"]) == {
        "eshop:service/catalog-api",
        "eshop:service/webapp",
        "eshop:service/webhooks-api",
    }
