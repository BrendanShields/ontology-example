"""The checks around the model in the question-to-query path (no model is called here)."""

from pathlib import Path

import ask
import build
import pytest
import store

ROOT = Path(__file__).resolve().parent.parent

PROJECT = ROOT / "projects" / "otel-demo"


@pytest.fixture(scope="module")
def ctx():
    build.build(PROJECT)
    st, prefix = store.open_store(PROJECT)
    return store.questions(), ask.directory(st, prefix)


def choice(q, **b):
    return ask.Choice(
        question=q, bindings=[ask.Binding(name=k, value=v) for k, v in b.items()], reason=""
    )


def test_a_valid_choice_passes(ctx):
    assert ask.check(choice("CQ-02", service="product-catalog"), *ctx) is None


def test_an_unknown_name_is_rejected_with_what_was_wrong(ctx):
    assert (
        ask.check(choice("CQ-02", service="catalog"), *ctx)
        == "'catalog' is not a service in the directory"
    )


def test_an_unknown_question_is_rejected(ctx):
    assert "not one of the queries" in ask.check(choice("CQ-99", service="cart"), *ctx)


def test_missing_parameters_are_rejected(ctx):
    assert "takes parameters" in ask.check(choice("CQ-05", feature="place-order"), *ctx)


def test_none_is_an_answer_not_an_error(ctx):
    assert ask.check(choice("none"), *ctx) is None


def test_the_menu_stays_small(ctx):
    # the small model sees the menu, never the graph: keep it well under a slice budget
    assert len(ask.menu(*ctx)) / 3.5 < 3000
