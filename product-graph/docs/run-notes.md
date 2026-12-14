# Running the OTel Demo for the signal scenarios

How the signal run in this pilot was done, so it can be repeated.

- **Images.** `IMAGE_NAME=otel/demo`, `DEMO_VERSION=3.2.0` (the Docker Hub copies
  of the release images). The collector and Valkey came from Docker Hub too:
  `COLLECTOR_CONTRIB_IMAGE=otel/opentelemetry-collector-contrib:0.166.0`,
  `VALKEY_IMAGE=valkey/valkey:9.2.1-alpine3.24`.
- **flagd** was built from source (`go install github.com/open-feature/flagd/flagd@v0.19.0`)
  into a scratch image, `FLAGD_IMAGE=local/flagd:v0.19.0`, because its registry
  was not reachable from the sandbox.
- **Compose.** `compose.yaml` + `compose.full.yaml` (Kafka, accounting, fraud
  detection) + `demo-run/compose.override.yaml`. The override mounts the
  collector's output directory, and works around a sandbox with no IPv6 and no
  `ulimit`: telemetry-docs and flagd-ui are left out, and image-provider's
  nginx drops its `[::]` listener. None of that changes the product's behaviour.
- **Collector.** `OTEL_COLLECTOR_CONFIG_EXTRAS=demo-run/collector-extras.yml`
  writes traces and logs to `/otel-out/*.jsonl` (OTLP JSON).
- **Load.** The demo's own load generator, 10 users.
- **Not deployed:** the AI shopping assistant (`compose.agent.yaml` needs an
  LLM). Its route fails every time, in every window, which is why Q3 and Q4
  compare each feature with its own baseline rate.
