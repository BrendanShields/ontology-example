"""Find integration events in C# code with Tree-sitter: who publishes and who subscribes.

A service publishes an event when its code constructs it (`new XIntegrationEvent(...)`)
and subscribes when it registers a handler (`AddSubscription<XIntegrationEvent, ...>()`).
Returns {event: {"published_by": {service: evidence}, "subscribed_by": {...}}}.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import tree_sitter as ts
import tree_sitter_c_sharp

PARSER = ts.Parser(ts.Language(tree_sitter_c_sharp.language()))
SUFFIX = "IntegrationEvent"


def scan(repo: Path, services: dict[str, str]) -> dict[str, dict]:
    events: dict[str, dict] = defaultdict(lambda: {"published_by": {}, "subscribed_by": {}})
    for service, path in services.items():
        for f in sorted((repo / path).rglob("*.cs")):
            src = f.read_bytes()
            rel = f"{f.relative_to(repo)}"
            stack = [PARSER.parse(src).root_node]
            while stack:
                n = stack.pop()
                if n.type == "object_creation_expression":
                    t = n.child_by_field_name("type")
                    name = src[t.start_byte : t.end_byte].decode() if t else ""
                    if name.endswith(SUFFIX) and name != SUFFIX:
                        events[name]["published_by"].setdefault(
                            service, f"{rel}:{n.start_point[0] + 1}"
                        )
                elif n.type == "generic_name" and src[
                    n.start_byte : n.end_byte
                ].decode().startswith("AddSubscription<"):
                    args = [c for c in n.named_children if c.type == "type_argument_list"]
                    if args and args[0].named_children:
                        a = args[0].named_children[0]
                        name = src[a.start_byte : a.end_byte].decode()
                        if name.endswith(SUFFIX):
                            events[name]["subscribed_by"].setdefault(
                                service, f"{rel}:{n.start_point[0] + 1}"
                            )
                stack.extend(n.named_children)
    return dict(events)
