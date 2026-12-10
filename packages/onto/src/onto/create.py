"""The typed write path for work items: `onto new`.

A work item created here is validated before anything touches the disk. If it
breaks a rule, nothing is written and the caller gets the violations, with the
values that would have been accepted, so it can correct itself and try again.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import frontmatter, paths
from .guard import APPROVED
from .report import ERROR, Violation, errors
from .workitems import validate_item
from .workspace import WorkItem, Workspace

DERIVED = {"Evidence": "evidence is recorded by a test run: `onto evidence collect`"}


def next_id(ws: Workspace, cls: str) -> str:
    """The next free id of a class: one past the highest in use, on disk or loaded."""
    prefix = ws.schema.id_prefix(cls)
    pattern = ws.schema.record_classes[cls]
    used = [int(item.id.rsplit("-", 1)[1]) for item in ws.items if item.cls == cls]
    if ws.cfg.work_dir.is_dir():
        flags = re.IGNORECASE if paths.ignores_case(ws.cfg.root) else 0
        for path in ws.cfg.work_dir.iterdir():
            if path.suffix.lower() != ".md" if flags else path.suffix != ".md":
                continue
            if re.search(pattern.pattern, path.stem, flags):
                tail = path.stem.rsplit("-", 1)[-1]
                if tail.isdigit():
                    used.append(int(tail))
    return f"{prefix}-{max(used, default=0) + 1:04d}"


def parse_fields(ws: Workspace, cls: str, pairs: list[str]) -> dict:
    """Turn `key=value` arguments into frontmatter. Multivalued slots take commas or repeats."""
    multivalued = {slot.name for slot in ws.schema.slots(cls) if slot.multivalued}
    fields: dict = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator or not key:
            raise ValueError(f"'{pair}' is not of the form key=value")
        if key in multivalued:
            fields.setdefault(key, []).extend(v.strip() for v in value.split(",") if v.strip())
        else:
            fields[key] = value
    return fields


def draft(
    ws: Workspace, cls: str, fields: dict, body: str = ""
) -> tuple[WorkItem | None, list[Violation]]:
    """The work item `create` would write, validated, with nothing written.

    Returns (item, warnings) or (None, violations) if it would be refused.
    """
    classes = tuple(c for c in ws.schema.record_classes if c not in DERIVED)
    if cls in DERIVED:
        return None, [
            Violation("derived", ERROR, f"{cls} is never created by hand: {DERIVED[cls]}")
        ]
    if cls not in classes:
        return None, [
            Violation(
                "unknown-class",
                ERROR,
                f"'{cls}' is not a class of work item",
                found=cls,
                allowed=classes,
            )
        ]

    if cls == "OntologyChangeRequest" and fields.get("status") in APPROVED:
        return None, [
            Violation(
                "approval",
                ERROR,
                f"a person approves an OntologyChangeRequest: it is not created {fields['status']}",
                found=fields["status"],
                fix="create it as a draft and have a person set its status",
            )
        ]

    order = [slot.name for slot in ws.schema.slots(cls)]
    given = {"status": "draft", **fields, "id": next_id(ws, cls)}
    meta = {key: given[key] for key in order if key in given}
    meta.update({key: value for key, value in given.items() if key not in meta})

    path = ws.cfg.work_dir / f"{meta['id']}.md"
    text = frontmatter.render(meta, body)
    rel = ws.cfg.rel(path)
    try:
        frontmatter.split(text)
    except frontmatter.FrontmatterError as exc:
        return None, [Violation("frontmatter", ERROR, str(exc), file=rel, line=1)]
    item = WorkItem(path, rel, meta, body, text, cls)
    problems = validate_item(ws, item)
    if errors(problems):
        return None, problems
    return item, problems


def create(
    ws: Workspace, cls: str, fields: dict, body: str = ""
) -> tuple[Path | None, list[Violation]]:
    """Create a work item. Returns (path, warnings) or (None, violations) if it was refused."""
    item, problems = draft(ws, cls, fields, body)
    if item is None:
        return None, problems
    item.path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with item.path.open("x", encoding="utf-8") as handle:
            handle.write(item.text)
    except FileExistsError:
        return None, [
            Violation(
                "file-exists",
                ERROR,
                f"{item.rel} already exists and `onto new` never overwrites an existing file",
                file=item.rel,
                subject=item.id,
            )
        ]
    ws.reload()
    return item.path, problems
