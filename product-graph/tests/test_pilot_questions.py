"""Pin the answers to the pilot questions (pilot-questions.md) on the OTel Demo at 3.2.0.

Each expected answer was worked out by hand from the demo's source before the
query was written. A change to the ontology, the extractor or a query that
changes an answer fails here.

Needs a checkout of open-telemetry/opentelemetry-demo at 3.2.0 with history back
to 3.1.0, and `python -I pg/extract.py <checkout> projects/otel-demo --from 3.1.0
--to 3.2.0` run before it. The test builds and validates the graph itself.
"""

from pathlib import Path

import build
import pytest
import store

ROOT = Path(__file__).resolve().parent.parent

PROJECT = ROOT / "projects" / "otel-demo"


@pytest.fixture(scope="module")
def ask():
    build.build(PROJECT)
    s, prefix = store.open_store(PROJECT)
    qs = store.questions()
    return lambda qid, **kw: store.ask(s, prefix, qs[qid], **kw)


def test_q1_services_behind_place_order(ask):
    rows = {(r["service"], r["role"]) for r in ask("CQ-01", capability="place-order")}
    assert rows == {
        ("checkout", "entry"),
        ("cart", "participant"),
        ("product-catalog", "participant"),
        ("currency", "participant"),
        ("shipping", "participant"),
        ("payment", "participant"),
        ("email", "participant"),
        ("fraud-detection", "downstream"),
        ("accounting", "downstream"),
    }
    languages = {r["service"]: r.get("language") for r in ask("CQ-01", capability="place-order")}
    assert (
        languages["checkout"] == "go"
        and languages["cart"] == "csharp"
        and languages["shipping"] == "rust"
    )


def test_q2_what_product_catalog_depends_on(ask):
    rows = {
        (r["direction"], r["other"], r["kind"], r["origin"])
        for r in ask("CQ-02", service="product-catalog")
    }
    assert rows == {
        ("called_by", "frontend", "grpc", "parser"),
        ("called_by", "checkout", "grpc", "parser"),
        # recommendation is a Spring app: the address is set in application.yaml, not in code
        ("called_by", "recommendation", "grpc", "manifest"),
        ("called_by", "agent", "startup_order", "manifest"),  # known from compose only, and says so
        ("calls", "astronomy-db", "database", "parser"),
        ("calls", "flagd", "feature_flags", "parser"),
    }


def test_q5_checkout_changes_in_3_2_0(ask):
    prs = {int(r["pr"]) for r in ask("CQ-05", feature="place-order", release="3.2.0")}
    assert prs == {
        4034,
        4087,
        4107,
        4190,
        4215,
        4217,
        4226,
        4261,
        4264,
        4336,
        4338,
        4339,
        4391,
        4399,
        4402,
        4440,
        4448,
        4449,
        4456,
        4466,
        4468,
        4470,
    }


def test_q6_specific_owner_wins_over_fallback(ask):
    rows = ask("CQ-06", path="src/ad/src/main/java/oteldemo/AdService.java")
    winners = {r["owner"] for r in rows if r["wins"] == "true"}
    assert winners == {"jack-berg", "mateuszrzeszutek", "trask"}
    assert {r["owner"] for r in rows if r["fallback"] == "true"} == {
        "@open-telemetry/demo-approvers"
    }


def test_q6_fallback_is_reported_as_fallback(ask):
    rows = ask("CQ-06", path="src/cart/src/services/CartService.cs")
    assert [(r["owner"], r["fallback"], r["wins"]) for r in rows] == [
        ("@open-telemetry/demo-approvers", "true", "true")
    ]


def test_every_service_dependency_names_its_origin(ask):
    # the SHACL shapes require it; this is the reminder of why
    for svc in ("checkout", "frontend", "cart"):
        assert all(r["origin"] in {"parser", "manifest"} for r in ask("CQ-02", service=svc))


# Q3 and Q4 read the recorded scenario run (runs/scenario-2026-12-14.yaml and
# signals.generated.yaml), so they do not need the demo running.


def test_q3_payment_incident_touches_checkout_only(ask):
    rows = ask("CQ-03", incident="payment-50")
    assert [(r["feature"], r["failed"], r["observed"], r["exposed"]) for r in rows] == [
        ("Checkout", "13", "29", "true")
    ]


def test_q4_ranking_puts_checkout_first(ask):
    rows = ask("CQ-04", incident="cart25-pay10")
    assert (rows[0]["feature"], rows[0]["excess"]) == ("Checkout", "19")
    assert all(r["excess"] == "0" for r in rows[1:])
    cart = next(r for r in rows if r["feature"] == "Shopping cart")
    assert (cart["failed"], cart["observed"]) == ("0", "223")
