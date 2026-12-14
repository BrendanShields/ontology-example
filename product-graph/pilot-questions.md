# Pilot questions: OpenTelemetry Demo

Draft 2, 14 December 2026. These questions are the pass mark for the pilot: the graph is done when it answers every one of them correctly and cites the nodes it used. Each answer below was worked out by hand from the source, so the competency-question tests can pin it.

**Target.** `open-telemetry/opentelemetry-demo`, pinned at release tag `3.2.0` (10 December 2026). The default `compose.yaml` stack plus `compose.full.yaml` (Kafka, accounting, fraud detection) and `compose.agent.yaml` (AI shopping assistant).

**Where the answers came from.** Code: gRPC clients in each service, `pb/demo.proto`, the `*_ADDR` variables and `depends_on` in the compose files. Ownership: `.github/CODEOWNERS` and `.github/component_owners.yml`. Signals: the flagd failure flags in `src/flagd/demo.flagd.json`. Change history: git between tags `3.1.0` and `3.2.0`.

## The product layer these answers assume

The demo has no product documents, so this layer is written by hand. It is the first draft of the authored product subgraph (FR4).

| Feature (what a shopper sees) | Capability | Services |
| --- | --- | --- |
| Product pages | Browse catalog | frontend, product-catalog, image-provider |
| "You may also like" | Recommend products | recommendation, product-catalog |
| Banner ads | Serve ads | ad |
| Shopping cart | Manage cart | cart, valkey-cart |
| Prices in my currency | Convert currency | currency |
| Shipping estimate | Quote shipping | shipping, quote |
| Checkout | Place order | checkout, cart, product-catalog, currency, shipping, payment, email |
| Order confirmation email | Confirm order | email |
| (back office) | Screen orders for fraud | fraud-detection, kafka |
| (back office) | Record orders | accounting, kafka |
| Shopping assistant | Answer shopper questions | chatbot, agent, mcp |

## Q1. Which services implement capability X?

Asked for **Place order**.

**Answer.** checkout (Go) carries it out. In order, it calls cart (C#) for the items, product-catalog (Go) for each product, currency (C++) to convert prices, shipping (Rust) for the quote and the shipment, payment (JavaScript) to charge the card, then cart again to empty it and email (Ruby) to confirm. If `KAFKA_ADDR` is set, it then publishes the order to Kafka, which fraud-detection (Kotlin) and accounting (C#) consume.

**Derived from.** `PlaceOrder` and the `pb.New*Client` calls in `src/checkout/main.go`, and the consumer group in `src/fraud-detection` and `src/accounting`.

**Tests.** Calls between services across five languages, and a message link that is not a gRPC call.

## Q2. What depends on service Y, and what does it depend on?

Asked for **product-catalog**.

**Answer.**
- **Called by:** frontend and checkout, whose code reads `PRODUCT_CATALOG_ADDR`; recommendation, which is given that address in its Spring `application.yaml` rather than in code; and agent, which is linked only through `depends_on` in `compose.agent.yaml`.
- **Calls:** astronomy-db (PostgreSQL), and flagd for the `productCatalogFailure` and `productCatalogLockContention` flags.

**Tests.** Edges in both directions, and an edge that comes from a manifest rather than from the code. The answer must say which is which.

## Q3. Which features did incident Z touch?

The incident is **`paymentFailure` set to 50%**, run for 5 minutes under the load generator (window `payment-50` in `projects/otel-demo/runs/scenario-2026-12-14.yaml`).

**Answer (measured).** Checkout only: 13 of 29 checkout traces failed (44.8%), against 0 of 42 in the 5-minute baseline. No other feature's failure rate rose above its own baseline. The graph also marks Checkout as *exposed*, because the incident's flag is read by `payment`, which Checkout depends on. Order confirmation email, fraud screening and accounting get no events for the failed orders, since checkout stops before `sendOrderConfirmation` and the Kafka publish; that shows up as missing traffic, not as errors.

**Derived from.** Traces from the OTLP file exporter, tagged to a feature by root span name and route (`signals.yaml`), with failure rates per window. CQ-03 keeps a feature when its rate is more than 0.02 above its baseline rate.

**Tests.** `test_q3_payment_incident_touches_checkout_only`.

## Q4. Which features drew the most production signals in the last 30 days?

The 30-day window is replaced by a **fixed scenario**: 10 minutes with `cartFailure` at 25% and `paymentFailure` at 10% (window `cart25-pay10`). The run was 10 minutes, not the 30 first planned.

**Answer (measured).** Checkout first, with 19 of 57 traces failed and 19 failures above baseline. Every other feature has zero excess failures. *(Draft 2 predicted Shopping cart first. That was wrong.)* `cartFailure` only swaps in a broken store inside `EmptyCart` (`src/cart/src/services/CartService.cs`), and the only caller of `EmptyCart` is checkout, after payment succeeds. So shoppers adding to or viewing their cart never see it: Shopping cart had 0 failures in 223 traces, while the cart service itself logged 15 error spans, all under Checkout. The graph gets this right because errors are counted on the feature's root trace, not on the service that raised them.

The Shopping assistant fails 100% of the time in every window, because the agent behind it is not deployed in this run. Ranking by raw failures would put it first; ranking by failures above each feature's own baseline puts it at zero, which is why CQ-04 ranks by excess.

**Tests.** `test_q4_ranking_puts_checkout_first`.

## Q5. What changed in the code behind feature F since the last release?

Asked for **Checkout**, from `3.1.0` to `3.2.0`.

**Answer.** 22 changes, once dependency bumps and chores are left out. *(Corrected from draft 1, which missed product-catalog and the older half of the range.)*
- **checkout:** compile-time instrumentation with `otelc` (#4034), gRPC client closed in the paymentUnreachable path (#4107), Kafka TLS and SASL (#4261), logging of failures, order summary and Kafka queue state (#4336), configurable flagd protocol (#4449).
- **payment:** distroless nodejs24 runtime (#4190), flag provider set once (#4226), revert to OTel API only (#4264), OTLP/HTTP telemetry (#4402), auto-instrumentation loaded from CMD (#4456), configurable flagd protocol (#4470).
- **cart:** metric cardinality flag (#4087), Valkey TLS and password (#4215), nullable reference types (#4217), `valkeyMemoryPressure` flag (#4391).
- **product-catalog:** lookup, failure and slow-query logs (#4338), manual SDK configuration (#4440), configurable flagd protocol (#4448).
- **email:** `emailMemoryLeak` flag fix (#4466), configurable flagd protocol (#4468).
- **currency:** HTTP exporter and better logging (#4399).
- **shipping:** request and slowdown logs (#4339).
- **quote:** dependency bumps only.

**Derived from.** `git log 3.1.0..3.2.0 -- src/{checkout,payment,cart,shipping,currency,email,product-catalog}`, read commit by commit. Dependency bumps (`chore(deps)`, `fix(deps)`, `Bump ...`, lockfile maintenance) and `chore(...)` commits are left out.

**Tests.** Feature to services to paths to change history.

## Q6. Who owns the thing I am about to change?

Asked for **`src/ad/src/main/java/oteldemo/AdService.java`**.

**Answer.** jack-berg, mateuszrzeszutek and trask, listed in `component_owners.yml`. Behind them, the fallback owner of every path is `@open-telemetry/demo-approvers` (CODEOWNERS `*`). For any other service the answer is that group alone, and the graph should say it is a fallback.

**Tests.** File to module to service to owner, a more specific owner taking priority over the general one, and reporting a fallback honestly.

## What is left out, and why

- **Frontend internals (Next.js pages and components).** No question needs them, and leaving them out keeps the code subgraph to the service boundary plus one level of modules.
- **React Native app, Grafana, Jaeger, OpenSearch and Prometheus.** These are infrastructure or alternative clients, not product capabilities.
