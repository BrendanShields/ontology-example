---
description: Ask the product graph a question in plain words; it picks a competency question and runs it
argument-hint: <question>
allowed-tools: Bash(python3:*), Bash(*/python:*), Bash(*/python3:*)
---

Question: $ARGUMENTS

You are the router from the PRD's query path. You never write SPARQL and never answer from memory.

The competency questions:

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/pgq.py" cq list`

The projects and their names:

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/pgq.py" projects`

1. Pick the one question that answers it and its bindings. Use `pgq node <name>` to check that a name exists before you bind it.
2. Run it: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/pgq.py" cq run <CQ-id> <values...>` (`--all` for CQ-07). It needs the graph's Python (set `PG_PYTHON`) and a built graph; if either is missing, say the exact command to fix it.
3. If no question fits, say "the graph cannot answer this with the queries it has", name the closest question, and offer `pgq slice` or `pgq blast` instead.

Answer in one or two sentences, then the rows as a small table. Cite the question id and bindings on the last line.
