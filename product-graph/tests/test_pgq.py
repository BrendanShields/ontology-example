"""pgq, the Claude Code plugin's command line: the answers its commands and hooks show.

Runs the script as Claude Code does (a subprocess, the standard library only) against
the committed repo maps.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PGQ = ROOT / "claude-plugin" / "scripts" / "pgq.py"


def pgq(*args, stdin=None, project=None):
    env = {"PG_HOME": str(ROOT), "PATH": "/usr/bin:/bin"}
    if project:
        env["PG_PROJECT"] = project
    r = subprocess.run(
        [sys.executable, "-I", str(PGQ), *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        cwd=ROOT,
        check=True,
    )
    return r.stdout


def test_where_names_the_features_a_file_serves():
    out = pgq("where", "src/cart/src/services/CartService.cs")
    assert "features  Shopping cart, Checkout" in out
    assert "breaks    agent, checkout, frontend, mcp" in out


def test_blast_follows_callers_through_other_services():
    out = pgq("blast", "cart", project="otel-demo")
    assert "callers   checkout, frontend  (direct)" in out
    assert "then      agent, mcp  (through them)" in out
    assert "Checkout" in out.split("users see")[1]


def test_slice_stays_under_its_budget():
    out = pgq("slice", "cart", "--budget", "200", project="otel-demo")
    assert out.startswith("# slice of cart")
    assert "# stopped at" in out
    assert int(out.split("# stopped at ")[1].split()[0]) <= 200


def test_the_edit_hook_speaks_once_per_unit_per_session():
    event = {
        "cwd": str(ROOT),
        "session_id": "test-once",
        "tool_name": "Edit",
        "tool_input": {"file_path": "src/payment/charge.js"},
    }
    marker = Path("/tmp/pgq-test-once.seen")
    marker.unlink(missing_ok=True)
    first = pgq("hook", "PostToolUse", stdin=json.dumps(event), project="otel-demo")
    second = pgq("hook", "PostToolUse", stdin=json.dumps(event), project="otel-demo")
    ctx = json.loads(first)["hookSpecificOutput"]["additionalContext"]
    assert "part of payment" in ctx and "Checkout" in ctx
    assert second == ""


def test_a_file_outside_every_map_is_said_plainly():
    assert "not in any repo map" in pgq("where", "no/such/file.go")
