# product-graph

A maintained map of a product that joins its code, its product intent and its
production signals, so a person or an agent can ask what the product is from a
small slice of context. This folder is the pilot of the method in the PRD
(`Product graph PRD and architecture`), proved on two public products: the
OpenTelemetry Demo (pilot) and dotnet/eShop (second project). It is built the
same way as `onto` in this repository: LinkML source, generated SHACL, an RDF
graph rebuilt from files, competency questions as SPARQL with pinned answers.

## Layout

```text
ontology/product.yaml            core ontology (LinkML): join layer, code, ownership, change, operations
ontology/shapes/                 SHACL generated from it (gen-shacl)
ontology/concepts.yaml           shared capability vocabulary that lets one question span products
projects/<name>/
  ontology.yaml                  the project's own ontology (L2): extends the core, never redefines it
  shapes.shacl.ttl               SHACL generated from it
  product.yaml                   written by people: features, capabilities, ownership
  extract.yaml, signals.yaml     how the extractor and the signal tagger read this project
  generated.yaml                 written by pg/extract.py: services, modules, dependencies, changes, events
  signals.generated.yaml         written by pg/signals.py: incidents and signals
pg/extract.py                    parsers and manifests -> generated.yaml. No model.
  codescan.py, aspire.py, events.py   Tree-sitter readers: code mentions, .NET Aspire AppHost, C# integration events
pg/scenario.py, pg/signals.py    inject failures with flagd; turn OTLP traces into Signal and Incident nodes
pg/build.py                      merge, convert to RDF, add ancestor types, validate with SHACL -> build/graph.ttl
pg/store.py                      Oxigraph; runs a competency question with bound parameters
pg/ontology_check.py             project ontologies extend the core; lists promotion candidates
pg/llm.py                        the two model tiers and the call log (every call: tier, tokens, cost)
pg/ask.py                        question in words -> small model picks a query -> check -> retry -> escalate
pg/summarise.py                  small model summarises files, then services; proposes links for review
pg/route_eval.py, pg/harness.py  routing accuracy; the paired cost test (the stop gate)
pg/export_training.py            Phase 4: accepted model calls -> chat-format training set
pg/repomap.py                    graph + checkout -> projects/<name>/map/ (MAP.md, files.json); --self -> MAP.md
pg/viz_export.py                 graphs + every question's answers -> viz/data.js
viz/index.html                   the explorer: open in a browser, no server needed
cq/CQ-*.rq                       the competency questions
claude-plugin/                   Claude Code plugin "pg": /pg:where, /pg:blast, /pg:slice, /pg:ask, hooks (see its README)
MAP.md                           this folder's own map, generated from each file's first line
harness/                         paired-run tasks, routing eval cases
tests/                           pins every answer worked out by hand
pilot-questions.md               the pass mark for the pilot
```

## Repo map

`pg/build.py ... --repo <checkout>` also writes the project's repo map in
`projects/<name>/map/`, in the shape of pstack's feature map: a short index read
first (`MAP.md`: features, then services ranked by how many others break when they
change, then one section per service) and a fixed set of fields per entry.

`files.json` maps every tracked file to the graph: the deepest Module or Service
whose path holds it, and through that its capabilities, features, owner and blast
radius, plus its Tree-sitter definitions and the graph facts it is evidence for
(`file:line`). This per-file mapping is derived on every build, never written by
people, and files stay out of the RDF graph: there are 30x more files than nodes,
they churn on every commit, and slices must stay small. The Claude Code plugin's
hooks, the VS Code extension and the browser extension read it. Tests fail when a
map is older than its graph.

## Run it

```bash
# sources
git clone --filter=blob:none https://github.com/open-telemetry/opentelemetry-demo /tmp/otel && git -C /tmp/otel checkout 3.2.0
git clone --filter=blob:none https://github.com/dotnet/eShop /tmp/eshop && git -C /tmp/eshop checkout f75cb1d

# no model
python -I pg/extract.py /tmp/otel projects/otel-demo --from 3.1.0 --to 3.2.0
python -I pg/extract.py /tmp/eshop projects/eshop
python -I pg/build.py projects/otel-demo --repo /tmp/otel && python -I pg/build.py projects/eshop --repo /tmp/eshop
python -I pg/store.py projects/otel-demo CQ-02 product-catalog
python -I pg/store.py --all CQ-07 place-order
python -I pg/ontology_check.py
pytest tests

# explorer: rebuild its data after any build, then open viz/index.html
python -I pg/viz_export.py --repo /tmp/otel   # --repo adds code sizes to the agent view

# signals: run the demo (docker compose, see below), then
python -I pg/scenario.py /tmp/otel build/scenario.yaml baseline:5 payment-50:5:paymentFailure=50% cart25-pay10:10:cartFailure=25%,paymentFailure=10%
python -I pg/signals.py projects/otel-demo <collector traces.jsonl> build/scenario.yaml

# models (ANTHROPIC_API_KEY)
python -I pg/ask.py projects/otel-demo "what breaks if I change the cart service?"
python -I pg/summarise.py /tmp/otel projects/otel-demo
python -I pg/route_eval.py
python -I pg/harness.py /tmp/otel --runs 5
```

Needs `linkml`, `pyshacl`, `pyoxigraph`, `rdflib`, `pyyaml`, `tree-sitter` with the
per-language grammar packages (`tree-sitter-go`, `tree-sitter-c-sharp`, ...), and
`anthropic` for the model steps. The demo's collector needs a file exporter for
traces: `OTEL_COLLECTOR_CONFIG_EXTRAS` pointing at a file that adds
`file/traces` to the traces pipeline (see `docs/run-notes.md`).
