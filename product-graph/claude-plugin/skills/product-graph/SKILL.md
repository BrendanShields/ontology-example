---
name: product-graph
description: Use when working in a repo that has a product graph map (the SessionStart note says so), before reading code to find what a file or service is for, what a change could break, who owns a path, or which features a service carries.
---

# Product graph

The repo has a product graph: features → capabilities → services → modules → files, with dependencies, owners, changes and incidents. A slice of it answers most "what is this and what does it touch" questions in a few hundred tokens, where reading code takes thousands.

## Ask the graph first

| You want to know | Run |
| --- | --- |
| what a file is for | `pgq where <file>` |
| what a change breaks | `pgq blast <service, feature or file>` |
| the context around a node | `pgq slice <name> --budget 800` |
| one node's definition | `pgq node <name>` |
| a competency question | `pgq cq list`, then `pgq cq run <CQ> <values>` |
| the whole picture | the project's `map/MAP.md` |

`pgq` is `python3 <plugin>/scripts/pgq.py`; the SessionStart note gives the full path.

## Rules

- The graph is evidence, not proof. When a change's safety rests on one fact, check that fact in code (`file:line`) and say which facts came from the graph.
- A file the map doesn't know is new or the map is stale. Say so rather than guessing its service; the fix is `python -I pg/build.py projects/<name> --repo <checkout>`.
- The map is generated. Never edit `MAP.md` or `files.json`; fix `product.yaml` (people's layer) or the extractor.
