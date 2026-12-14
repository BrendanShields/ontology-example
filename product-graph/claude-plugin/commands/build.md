---
description: Rebuild a project's graph and repo map from its checkout
argument-hint: <project> <checkout>
allowed-tools: Bash
---

Rebuild the product graph and the repo map for `$ARGUMENTS` (project name, then the path to its checkout).

Run from the product-graph folder, with the graph's Python environment (`PG_PYTHON`, or a venv with linkml, pyshacl, pyoxigraph, tree-sitter):

1. `python -I pg/extract.py <checkout> projects/<project>` (add `--from TAG --to TAG` when the project's README or tests name a release window)
2. `python -I pg/build.py projects/<project> --repo <checkout>`
3. `pytest -q tests`

Report the three results as three lines (triples and conformance, files mapped, tests passed). If SHACL fails, show the first violation and the node it names; don't fix generated files by hand.
