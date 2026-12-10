"""A gate that was configured away is reported, not passed in silence."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from onto import gateconfig, scaffold
from onto.cli import main
from onto.config import find_root
from onto.testing import scratch_repo

SETTINGS = ".claude/settings.json"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    scratch = scratch_repo(tmp_path, term="Finding")
    (scratch.root / ".claude").mkdir()
    shutil.copy(find_root() / SETTINGS, scratch.root / SETTINGS)
    monkeypatch.setenv("ONTO_ROOT", str(scratch.root))
    monkeypatch.delenv("ONTO_TASK", raising=False)
    subprocess.run(["git", "-C", str(scratch.root), "init", "-q", "-b", "main"], check=True)
    return scratch


def configure(repo, old: str, new: str) -> None:
    path = repo.root / "onto.toml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def said(repo) -> list[str]:
    return [p.found for p in gateconfig.problems(repo.ws().cfg)]


def test_the_configuration_as_it_is_switches_every_gate_on(repo, capsys):
    assert said(repo) == []
    assert gateconfig.hooks_missing(repo.ws().cfg) == []
    assert main(["validate"]) == 0 and main(["guard", "--check-settings"]) == 0


def test_no_graph_gates_is_an_error_in_validate_and_in_trace(repo, capsys):
    repo.item("REQ-0001", status="done")  # no Test: the graph gate would say so
    assert main(["trace"]) == 1
    configure(repo, 'gates = ["ontology/shapes/gates.shacl.ttl"]', "gates = []")

    assert said(repo) == ["gates = []"]
    capsys.readouterr()
    assert main(["validate"]) == 1 and "error[gate-config]" in capsys.readouterr().out
    assert main(["trace"]) == 1 and "error[gate-config]" in capsys.readouterr().out
    assert main(["trace", "--gate", "stop", "--scope", "branch"]) == 2


def test_an_ontology_source_that_is_not_protected_is_an_error(repo, capsys):
    configure(repo, '    "ontology/domains/**",\n', "")

    assert said(repo) == ["ontology/domains/call-qa.yaml"]
    assert main(["validate"]) == 1


@pytest.mark.parametrize("ref", ["HEAD", "@", "HEAD~1", "HEAD^"])
def test_a_branch_compared_with_itself_is_an_error(repo, ref):
    configure(repo, 'base_ref = "origin/main"', f'base_ref = "{ref}"')

    assert said(repo) == [ref]


@pytest.mark.parametrize(
    ("change", "missing"),
    [
        (lambda s: {}, ["PreToolUse", "PostToolUse", "Stop"]),
        (lambda s: {**s, "hooks": {**s["hooks"], "Stop": []}}, ["Stop"]),
        (
            lambda s: {
                **s,
                "hooks": {
                    **s["hooks"],
                    "PreToolUse": [{**s["hooks"]["PreToolUse"][0], "matcher": "Edit|Write"}],
                },
            },
            ["PreToolUse"],
        ),
        (
            lambda s: {
                **s,
                "hooks": {
                    **s["hooks"],
                    "PreToolUse": [{**s["hooks"]["PreToolUse"][0], "matcher": "NotebookEdit"}],
                },
            },
            ["PreToolUse"],
        ),
        (
            lambda s: {
                **s,
                "hooks": {
                    **s["hooks"],
                    "PostToolUse": [{"hooks": [{"type": "command", "command": "true"}]}],
                },
            },
            ["PostToolUse"],
        ),
    ],
)
def test_settings_without_a_hook_of_the_gates_fail_the_settings_check(
    repo, capsys, change, missing
):
    path = repo.root / SETTINGS
    path.write_text(json.dumps(change(json.loads(path.read_text()))))

    assert [p.found for p in gateconfig.hooks_missing(repo.ws().cfg)] == missing
    assert main(["guard", "--check-settings"]) == 1
    assert "error[hook]" in capsys.readouterr().out


def options(root, **changes) -> scaffold.Options:
    return scaffold.Options(root=root, context="loans", onto_cmd="uv run onto", **changes)


def test_the_scaffolded_ci_checks_the_settings_when_there_are_settings(tmp_path):
    scaffold.scaffold(options(tmp_path))
    workflow = (tmp_path / ".github/workflows/ontology-gates.yml").read_text()
    targets = (tmp_path / "onto.mk").read_text()

    assert "run: $ONTO guard --check-settings" in workflow
    assert "\t$(ONTO) guard --check-settings\n" in targets
    assert gateconfig.hooks_missing(scaffold.load_config(tmp_path)) == []
    assert "prov/verify.json" in (tmp_path / ".gitignore").read_text().splitlines()


def test_without_the_claude_layer_no_step_checks_settings_that_are_not_there(tmp_path):
    scaffold.scaffold(options(tmp_path, claude=False))
    workflow = (tmp_path / ".github/workflows/ontology-gates.yml").read_text()
    targets = (tmp_path / "onto.mk").read_text()

    assert "check-settings" not in workflow and "check-settings" not in targets
    assert "run: $ONTO check-terms\n\n      - name: Tests of the Test items" in workflow
    assert "\t$(ONTO) check-terms\n\t$(ONTO) trace --collect\n" in targets


def test_a_path_that_was_never_checked_is_not_reported_clean(repo, capsys):
    repo.item("REQ-0001")
    assert main(["validate", str(repo.root / "work/REQ-0001.md")]) == 0
    capsys.readouterr()

    assert main(["validate", str(repo.root / "work/REQ-0009.md")]) == 1
    assert main(["validate", "/etc/passwd"]) == 1
    assert main(["check-terms", str(repo.root / "nope.py")]) == 1
    said = capsys.readouterr()
    assert "0 error(s)" not in said.out and "work/REQ-0009.md is not a work item" in said.err


@pytest.mark.parametrize(
    ("old", "new", "section_key"),
    [
        (
            'gates = ["ontology/shapes/gates.shacl.ttl"]',
            'gates = "ontology/shapes/gates.shacl.ttl"',
            "[workflow] gates",
        ),
        (
            'protected = [\n    "ontology/workflow.yaml",\n    "ontology/domains/**",',
            'protected = "ontology/workflow.yaml" #',
            "[guard] protected",
        ),
        (
            'gate_files = [".github/CODEOWNERS", ".github/workflows/**"]',
            'gate_files = ".github/CODEOWNERS"',
            "[guard] gate_files",
        ),
    ],
)
def test_a_bare_string_for_a_top_level_glob_list_is_a_config_error(
    repo, capsys, old, new, section_key
):
    path = repo.root / "onto.toml"
    text = path.read_text(encoding="utf-8")
    if section_key == "[guard] protected":
        text = text.replace(
            'protected = [\n    "ontology/workflow.yaml",\n    "ontology/domains/**",',
            'protected = "ontology/workflow.yaml"',
        ).replace('\n    "ontology/shapes/gates.shacl.ttl",\n]', "")
    else:
        assert old in text
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")

    assert main(["validate"]) == 1
    said = capsys.readouterr().err
    assert section_key in said and "a list of globs" in said


def test_commented_hooks_bad_deny_shapes_and_lowercase_head_are_rejected(repo, capsys):
    from pathlib import Path

    from onto import denyrules, gateconfig, paths

    here = Path(__file__).resolve().parents[3]
    base_settings = json.loads((here / ".claude/settings.json").read_text(encoding="utf-8"))

    # Commented-out hooks must not satisfy hook registration.
    commented = {
        **base_settings,
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Edit|Write|MultiEdit|NotebookEdit",
                    "hooks": [{"type": "command", "command": "true # onto guard"}],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": "Edit|Write|MultiEdit|NotebookEdit",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "true # onto check-terms --changed-from-stdin",
                        }
                    ],
                }
            ],
            "Stop": [{"hooks": [{"type": "command", "command": "true # onto trace --gate stop"}]}],
        },
    }
    repo.write(".claude/settings.json", json.dumps(commented))
    assert len(gateconfig.hooks_missing(repo.ws().cfg)) == 3

    # Non-list permissions.deny (string or null) fails cleanly with missing rules, never crashes.
    for bad_deny in (None, " ".join(denyrules.rules(repo.ws().cfg))):
        repo.write(
            ".claude/settings.json",
            json.dumps({**base_settings, "permissions": {"deny": bad_deny}}),
        )
        assert main(["guard", "--check-settings"]) == 1
        capsys.readouterr()

    if paths.ignores_case(repo.ws().cfg.root):
        toml = repo.root / "onto.toml"
        toml.write_text(toml.read_text().replace('"origin/main"', '"head"'), encoding="utf-8")
        assert any(p.rule == gateconfig.RULE for p in gateconfig.problems(repo.ws().cfg))
