---
description: What a file is for in the product graph - its service, capabilities, features, owner and blast radius
argument-hint: <file path>
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/pgq.py" where "$ARGUMENTS"`

Show the result above as a short chain, most useful first, with no extra prose:

feature(s) → capability → service → this file, then one line for the owner and one for what breaks.

If the file is not in the map, say so in one line and suggest `/pg:map` to see what is mapped.
