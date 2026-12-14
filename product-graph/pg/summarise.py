"""The semantic layer (FR2): the small model summarises files, then modules, then
services, and proposes which capability each service serves.

    python -I pg/summarise.py <repo checkout> projects/<name>

Only files whose content hash changed since the last run are read again
(build/summaries.json holds the cache). Proposed links are not written into the
graph: they go to build/link-proposals.jsonl for a person to accept, because
the product layer is authored by people (D2).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import yaml
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract
import llm

MAX_FILE_CHARS = 24_000  # about 7k tokens: a file longer than this is summarised from its head


class FileSummary(BaseModel):
    summary: str


class ServiceSummary(BaseModel):
    summary: str
    capabilities: list[str]  # ids from the list given, or empty
    confidence: float


FILE_SYSTEM = (
    "Summarise what this source file does for the product, in at most two sentences. No preamble."
)
SERVICE_SYSTEM = """You are given summaries of a service's files. Summarise what the service does in
three sentences at most, then list the ids of the capabilities it takes part in, chosen only from
the list given, and how sure you are (0 to 1)."""


def main(repo: Path, project: Path) -> None:
    gen = yaml.safe_load((project / "generated.yaml").read_text())
    authored = yaml.safe_load((project / "product.yaml").read_text())
    caps = {c["id"].split("/")[-1]: c["label"] for c in authored["capabilities"]}
    cache_path = project / "build" / "summaries.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    proposals, read, reused = [], 0, 0
    for svc in gen["services"]:
        if not svc.get("built_from"):
            continue
        root = repo / svc["path"]
        file_summaries = []
        for f in extract.source_files(root):
            if f.suffix not in extract.LANG:
                continue
            text = f.read_text(errors="ignore")
            digest = hashlib.sha256(text.encode()).hexdigest()
            rel = str(f.relative_to(repo))
            if cache.get(rel, {}).get("sha256") != digest:
                r = llm.call(
                    "summarise-file",
                    "small",
                    FILE_SYSTEM,
                    f"{rel}\n\n{text[:MAX_FILE_CHARS]}",
                    FileSummary,
                )
                cache[rel] = {"sha256": digest, "summary": r.parsed.summary if r.parsed else ""}
                read += 1
            else:
                reused += 1
            file_summaries.append(f"- {rel}: {cache[rel]['summary']}")
        listing = "\n".join(f"- {k}: {v}" for k, v in caps.items())
        prompt = (
            f"Service {svc['label']} ({svc.get('language')}).\n\n"
            f"Capabilities:\n{listing}\n\nFiles:\n" + "\n".join(file_summaries)
        )
        r = llm.call("summarise-service", "small", SERVICE_SYSTEM, prompt, ServiceSummary)
        if r.parsed:
            cache[f"service:{svc['label']}"] = {"summary": r.parsed.summary}
            authored_caps = {
                c["id"].split("/")[-1]
                for c in authored["capabilities"]
                if svc["id"] in c["implemented_by"]
            }
            for cap in set(r.parsed.capabilities) - authored_caps:
                if cap in caps:
                    proposals.append(
                        {
                            "service": svc["label"],
                            "add_capability": cap,
                            "confidence": r.parsed.confidence,
                            "why": r.parsed.summary,
                        }
                    )
    cache_path.parent.mkdir(exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=1, sort_keys=True))
    with (project / "build" / "link-proposals.jsonl").open("w") as f:
        for p in proposals:
            f.write(json.dumps(p) + "\n")
    print(f"{read} files read, {reused} unchanged, {len(proposals)} link proposals for review")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]).resolve())
