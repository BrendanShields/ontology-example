"""Turn recorded telemetry into Signal and Incident nodes. No model.

    python -I pg/signals.py projects/<name> <traces.jsonl> <scenario.yaml>

Reads OTLP JSON traces (the collector's file exporter) and the scenario log
written by pg/scenario.py, and writes <project>/signals.generated.yaml:

- one Incident per flag the scenario turned on, affecting the services whose
  code reads that flag (from generated.yaml);
- one Signal per (feature, window): the traces whose root route belongs to the
  feature and that recorded an error, tagged to the Feature;
- one Signal per (service, window): the error spans the service emitted, tagged
  to the Service.

Tags from a route rule or from the span's own service.name are certain
(confidence 1.0). A failed trace no rule matches is written to the review queue
instead of being guessed.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

import yaml


def attrs(lst) -> dict:
    out = {}
    for a in lst or []:
        v = a.get("value", {})
        out[a["key"]] = next(iter(v.values()), None) if v else None
    return out


def read_traces(path: Path):
    """Yield (trace_id, service, span) for every span in an OTLP JSON lines file."""
    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                batch = json.loads(line)
            except json.JSONDecodeError:
                continue  # the line the collector is still writing
            for rs in batch.get("resourceSpans", []):
                service = attrs(rs.get("resource", {}).get("attributes")).get("service.name", "?")
                for ss in rs.get("scopeSpans", []):
                    for span in ss.get("spans", []):
                        yield span["traceId"], service, span


def route_of(span: dict) -> str:
    a = attrs(span.get("attributes"))
    path = a.get("url.path") or a.get("http.target") or a.get("http.route")
    if not path and a.get("http.url"):
        path = re.sub(r"^\w+://[^/]+", "", a["http.url"])
    method = a.get("http.request.method") or a.get("http.method") or ""
    return f"{method} {path}".strip() if path else span.get("name", "")


def ts(ns: str | int) -> datetime:
    return datetime.fromtimestamp(int(ns) / 1e9, tz=UTC)


def main(project: Path, traces: Path, scenario: Path) -> None:
    cfg = yaml.safe_load((project / "signals.yaml").read_text())
    rules = [(re.compile(r["pattern"]), r["feature"]) for r in cfg["feature_routes"]]
    gen = yaml.safe_load((project / "generated.yaml").read_text())
    ns = yaml.safe_load((project / "extract.yaml").read_text())["prefix"]
    run = yaml.safe_load(scenario.read_text())
    windows = [
        (w["name"], datetime.fromisoformat(w["start"]), datetime.fromisoformat(w["end"]), w)
        for w in run["windows"]
    ]

    def window_of(t: datetime):
        return next((w for w in windows if w[1] <= t < w[2]), None)

    spans_by_trace: dict[str, list] = defaultdict(list)
    for trace_id, service, span in read_traces(traces):
        spans_by_trace[trace_id].append((service, span))

    feature_errors: Counter = Counter()
    feature_totals: Counter = Counter()
    service_errors: Counter = Counter()
    review = []
    for trace_id, spans in spans_by_trace.items():
        roots = [(s, sp) for s, sp in spans if not sp.get("parentSpanId")]
        if not roots:
            continue
        root_service, root = min(roots, key=lambda r: int(r[1]["startTimeUnixNano"]))
        w = window_of(ts(root["startTimeUnixNano"]))
        if not w:
            continue
        errors = [
            (s, sp)
            for s, sp in spans
            if sp.get("status", {}).get("code") in (2, "STATUS_CODE_ERROR")
        ]
        for s, _ in errors:
            service_errors[(w[0], s)] += 1
        route = f"{root.get('name', '')} {route_of(root)}"
        feature = next((f for rx, f in rules if rx.search(route)), None)
        if feature is None:
            if errors:
                review.append(
                    {
                        "trace_id": trace_id,
                        "root_service": root_service,
                        "route": route,
                        "window": w[0],
                    }
                )
            continue
        feature_totals[(w[0], feature)] += 1
        if errors:
            feature_errors[(w[0], feature)] += 1

    incidents, signals = [], []
    services = {s["label"]: s for s in gen["services"]}
    for name, start, end, w in windows:
        inc_id = None
        if w.get("flags"):
            inc_id = f"{ns}incident/{name}"
            affected = sorted(
                f"{ns}service/{s}"
                for s, svc in services.items()
                if set(w["flags"]) & set(svc.get("reads_flag", []))
            )
            incidents.append(
                {
                    "id": inc_id,
                    "label": f"{name}: " + ", ".join(f"{k}={v}" for k, v in w["flags"].items()),
                    "origin": "manifest",
                    "triggered_by_flag": sorted(w["flags"]),
                    "affects": affected,
                    "started_at": start.isoformat(),
                    "evidence": [str(scenario.name)],
                }
            )
        for (wn, feature), total in sorted(feature_totals.items()):
            if wn != name:
                continue
            n = feature_errors[(wn, feature)]
            sig = {
                "id": f"{ns}signal/{name}/feature/{feature}",
                "label": f"{n} of {total} traces failed",
                "origin": "parser",
                "signal_kind": "error_spans",
                "count": n,
                "out_of": total,
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "tagged_to": f"{ns}feature/{feature}",
                "confidence": 1.0,
            }
            if inc_id:
                sig["part_of_incident"] = inc_id
            signals.append(sig)
        for (wn, svc), n in sorted(service_errors.items()):
            if wn != name or svc not in services:
                continue
            sig = {
                "id": f"{ns}signal/{name}/service/{svc}",
                "label": f"{n} error spans from {svc}",
                "origin": "parser",
                "signal_kind": "error_spans",
                "count": n,
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "tagged_to": f"{ns}service/{svc}",
                "confidence": 1.0,
            }
            if inc_id:
                sig["part_of_incident"] = inc_id
            signals.append(sig)

    out = project / "signals.generated.yaml"
    out.write_text(
        "# Generated by pg/signals.py. Do not edit.\n"
        + yaml.safe_dump({"incidents": incidents, "signals": signals}, sort_keys=False, width=140)
    )
    (project / "build").mkdir(exist_ok=True)
    with (project / "build" / "review-queue.jsonl").open("w") as f:
        for r in review:
            f.write(json.dumps(r) + "\n")
    print(
        f"{len(spans_by_trace)} traces, {len(incidents)} incidents, {len(signals)} signals, "
        f"{len(review)} for review"
    )
    for (wn, feature), total in sorted(feature_totals.items()):
        print(f"  {wn:<14} {feature:<20} {feature_errors[(wn, feature)]:>5} failed of {total}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]), Path(sys.argv[3]))
