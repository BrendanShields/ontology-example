# pg: the product graph in Claude Code

A Claude Code plugin that puts the product graph next to the work. Claude learns what a file is for when it opens it, sees what an edit can break before it moves on, and answers "what is this" from a slice of the graph instead of the codebase.

| Surface | What it does |
| --- | --- |
| `/pg:where <file>` | feature → capability → service → file, owner, what breaks |
| `/pg:blast <name or file>` | callers, then their callers, then the features users would see break; with no argument, the current `git diff` |
| `/pg:slice <name>` | the node and its neighbours under a token budget, loaded as context |
| `/pg:ask <question>` | picks a competency question and runs it; never writes SPARQL |
| `/pg:map` | the repo map index: features, services, owners, where to start |
| `/pg:build <project> <checkout>` | extract → build → map → tests |
| SessionStart hook | one line: this repo has a graph, where its map is, which commands to use |
| PostToolUse hook | on Read: the file's service and features; on Edit: plus its blast radius and owner. Once per unit per session, so it never floods context |
| `graph-scout` agent | answers "what is this / where is it" from the graph first, code last |
| `product-graph` skill | when and how to ask the graph before reading code |

Everything runs through `scripts/pgq.py`, which uses the standard library only, so hooks start in milliseconds and need no virtualenv. It reads the repo maps that `pg/repomap.py` writes. `/pg:ask` and `pgq cq run` also need the graph's Python environment (`PG_PYTHON`) and a built graph.

## Install

From the root of the monorepo (the marketplace file is `.claude-plugin/marketplace.json`):

```bash
claude plugin marketplace add .
claude plugin install pg@ontology-example
claude plugin install product-graph@ontology-example
```

`product-graph` is the pane mod in `mods/product-graph`: `/graph` opens a pane that follows the file Claude is working on (feature → capability → service, a blast-radius bar, the owner), lists the features, and ranks every service by how many others break when it changes. A band above the prompt carries the same line for the file in hand. It reads `pgq view`.

Or for one session: `claude --plugin-dir product-graph/claude-plugin --plugin-dir mods/product-graph`.

When you work in a product's own checkout (such as `opentelemetry-demo`), set `PG_HOME` to this `product-graph` folder so pgq can find the maps. It picks the project whose repository matches the checkout's `origin` remote; `PG_PROJECT` overrides that.

## Status line

A plugin can't set the status line, so add it in `~/.claude/settings.json`:

```json
{ "statusLine": { "type": "command", "command": "python3 /path/to/product-graph/claude-plugin/scripts/pgq.py status" } }
```

It shows `◆ otel-demo · 9 features · 21 services · map ✓`, or `map behind HEAD` when the checkout has moved past the commit the map was built from.
