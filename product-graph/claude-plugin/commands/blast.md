---
description: What breaks if this service, feature or file changes, from the product graph
argument-hint: <service | feature | capability | file>
allowed-tools: Bash(python3:*), Bash(git diff:*), Read, Grep
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/pgq.py" blast "$ARGUMENTS"`

The graph result above is the starting point, not the answer. Then:

1. Draw it as a small tree, the changed unit at the root, callers under it, and the user-facing features they carry as the leaves. Mark each edge with how it is known (code or manifest) only when that is in the output.
2. For the one or two direct callers that matter most, find the call site with Grep (the `evidence` lines from `pgq where` give file:line) and check whether the change touches the contract they use.
3. End with a verdict line: **safe because** a single fact, or **risky because** a named caller and feature. Say which of the two you proved by reading code and which rests on the graph alone.

If no argument was given, run `git diff --name-only` and take the blast radius of every changed file's service together.
