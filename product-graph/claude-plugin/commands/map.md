---
description: The repo map for this project - features, services, who owns what, where to start
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/pgq.py" projects`

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/pgq.py" map`

Show the Features and Services tables as they are, then stop. If the map says it is behind HEAD or the user asked about something not in it, say how to rebuild: `python -I pg/build.py projects/<name> --repo <checkout>`.
