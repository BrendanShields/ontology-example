# Product graph in your editor and browser

Two extensions that keep the product graph next to the work: hover a term to
see what it is, jump to where it is defined, and see where any file sits in the
product. Both read one file, `terms.json`, so they agree with each other and
with the [explorer](../viz/index.html).

## VS Code

| Hover any id | Where this file sits (Cmd/Ctrl+Alt+M) |
|---|---|
| ![Hover on otel:service/cart](docs/vscode-hover.png) | ![main.go in the checkout service](docs/vscode-file.png) |

| A node's card | |
|---|---|
| ![Place order capability](docs/vscode-card.png) | **Hover** ids (`otel:service/cart`, `pg:Capability`, IRIs, `CQ-02`) in any file; class names and slot keys in graph sources; names such as "Place order" in Markdown.<br>**F12** goes to the line that defines it. **Shift+F12** finds every graph file that names it.<br>**Lens and status bar** on files in a product checkout: feature › capability › service, owner, incidents. With a repo map (`projects/<name>/map/files.json`), a lens on each line that is evidence for a node.<br>**Sidebar**: *This file* and *Browse*. **Cmd/Ctrl+Alt+G** finds anything. |

## Browser (Chrome, Edge, any Chromium)

| Hover a term on GitHub | Open a file of a mapped product |
|---|---|
| ![Hover card on GitHub](docs/browser-hover.png) | ![File bar expanded](docs/browser-file.png) |

| Popup (Alt+Shift+G) | |
|---|---|
| ![Popup search](docs/browser-popup.png) | Underlines ids, and names in prose, on github.com. On any other page, **Highlight this page** in the popup does the same.<br>On a file of a product's repository (`repository` in its `product.yaml`), a bar shows feature › capability › service and owner; click it for the full ladder.<br>Options: turn each part off, or load a `terms.json` from another build. |

## Build and install

```bash
python pg/term_index.py          # after pg/build.py: writes ext/terms.json and ext/browser/data/terms.js
node ext/scripts/sync-core.js    # after editing ext/core/: copies it into both extensions
cd ext && npm test               # core and VS Code tests (Node 20+, no installs)
npm run package:vscode           # ext/vscode/product-graph-0.1.0.vsix -> Extensions › … › Install from VSIX
```

Browser: `chrome://extensions` › Developer mode › **Load unpacked** › `ext/browser`.

VS Code finds `**/ext/terms.json` in the workspace and reloads when it changes.
It recognises a product checkout by its git remote, by which project's module
paths it contains, or by `productGraph.repositories`
(`{"opentelemetry-demo": "otel-demo"}`).

## Layout

```text
core/graph-core.js   matching, cards, file mapping, search, the neighbourhood picture (no DOM)
core/card-html.js    the card and file ladder as HTML, shared by the VS Code panel and the browser
vscode/              extension.js and its package.json; lib/ is a copy of core/
browser/             Manifest V3: content.js (GitHub), popup, options; lib/ is a copy of core/
terms.json           written by pg/term_index.py from projects/*/build/graph.ttl and the ontologies
test/                core tests; vscode/test/ drives extension.js through a stand-in vscode API
```
