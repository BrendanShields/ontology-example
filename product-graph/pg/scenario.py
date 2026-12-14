"""Run failure scenarios against the OTel Demo by switching its flagd flags.

    python -I pg/scenario.py <demo checkout> <scenario out.yaml> NAME:MINUTES[:flag=variant,...] ...

flagd watches src/flagd/demo.flagd.json, so setting a flag's defaultVariant
there takes effect within seconds. Each window's start and end, and the flags it
set, are logged so pg/signals.py can tie telemetry to an Incident. Every flag is
put back to off at the end, whatever happened.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml


def set_flags(flag_file: Path, values: dict[str, str]) -> None:
    doc = json.loads(flag_file.read_text())
    for name, flag in doc["flags"].items():
        flag["defaultVariant"] = values.get(
            name, "off" if "off" in flag["variants"] else flag["defaultVariant"]
        )
    flag_file.write_text(json.dumps(doc, indent=2))


def main(repo: Path, out: Path, specs: list[str]) -> None:
    flag_file = repo / "src" / "flagd" / "demo.flagd.json"
    original = flag_file.read_text()
    windows = []
    try:
        for spec in specs:
            name, minutes, *rest = spec.split(":")
            flags = dict(kv.split("=") for kv in rest[0].split(",")) if rest else {}
            set_flags(flag_file, flags)
            time.sleep(10)  # flagd picks up the change
            start = datetime.now(UTC)
            time.sleep(float(minutes) * 60)
            end = datetime.now(UTC)
            windows.append(
                {"name": name, "start": start.isoformat(), "end": end.isoformat(), "flags": flags}
            )
            out.write_text(yaml.safe_dump({"windows": windows}, sort_keys=False))
            print(f"{name}: {start:%H:%M:%S} to {end:%H:%M:%S} {flags}", flush=True)
    finally:
        flag_file.write_text(original)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
