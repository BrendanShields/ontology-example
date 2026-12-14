---
description: The smallest context that explains a node - the node and its neighbours, under a token budget
argument-hint: <name> [--budget tokens]
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/pgq.py" slice $ARGUMENTS`

This slice is now in context. Use it as the map of the area instead of reading the codebase: answer what was asked from it, and open code only for what the slice can't answer. Reply with a one-line summary of what the node is and what is next to it. Don't repeat the slice.
