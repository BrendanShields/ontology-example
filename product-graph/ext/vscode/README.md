# Product Graph for VS Code

Keeps the product graph in view while you code.

| Where | What you get |
|---|---|
| Any id in any file (`otel:service/cart`, `pg:Capability`, a full IRI, `CQ-02`) | Hover: type, the chain from feature down to code, a picture of its links. **F12** jumps to the line that defines it. **Shift+F12** lists every graph file that names it. |
| Graph sources (`*.yaml`, `*.ttl`, `*.rq`) | Also class names and slot keys (`implemented_by:`) |
| Markdown | Also names in prose ("Place order", "Shopping cart") |
| A file in a product checkout | A lens above line 1 and a status bar item: feature › capability › service, owner, incidents. **Cmd/Ctrl+Alt+M** opens the full map. |
| Sidebar | *This file*: where it sits. *Browse*: the ontology and every node by type. |
| **Cmd/Ctrl+Alt+G** | Find any node, class or question. |

It reads `product-graph/ext/terms.json` from the workspace (written by
`python pg/term_index.py`) and reloads when the file changes. A product
checkout is recognised by its git remote (the product's `repository`), by the
module paths it contains, or by `productGraph.repositories`.

Install: `npm run package` here, then *Extensions › … › Install from VSIX*.
Or open this folder in VS Code and press F5.
