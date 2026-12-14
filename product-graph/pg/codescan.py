"""Find the names a source file uses in code, with Tree-sitter. No model.

`mentions(path, names)` returns (name, line) for every string literal or
identifier in the file whose text is exactly one of `names`. Comments are
skipped, which the old text scan could not do. Files with no grammar here
(config files, Elixir) return None, and the caller decides what that is worth.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

import tree_sitter as ts

GRAMMARS = {
    ".go": ("tree_sitter_go", "language"),
    ".cs": ("tree_sitter_c_sharp", "language"),
    ".py": ("tree_sitter_python", "language"),
    ".ts": ("tree_sitter_typescript", "language_typescript"),
    ".tsx": ("tree_sitter_typescript", "language_tsx"),
    ".js": ("tree_sitter_javascript", "language"),
    ".java": ("tree_sitter_java", "language"),
    ".kt": ("tree_sitter_kotlin", "language"),
    ".rs": ("tree_sitter_rust", "language"),
    ".rb": ("tree_sitter_ruby", "language"),
    ".php": ("tree_sitter_php", "language_php"),
    ".cpp": ("tree_sitter_cpp", "language"),
    ".h": ("tree_sitter_cpp", "language"),
}


@cache
def parser(suffix: str) -> ts.Parser | None:
    if suffix not in GRAMMARS:
        return None
    module, fn = GRAMMARS[suffix]
    mod = __import__(module)
    return ts.Parser(ts.Language(getattr(mod, fn)()))


def mentions(path: Path, names: set[str]) -> list[tuple[str, int]] | None:
    p = parser(path.suffix)
    if p is None:
        return None
    source = path.read_bytes()
    tree = p.parse(source)
    found: set[tuple[str, int]] = set()
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        kind = node.type
        if "comment" in kind:
            continue
        if node.child_count == 0 or "string" in kind:
            text = source[node.start_byte : node.end_byte].decode(errors="ignore").strip("\"'`@$")
            if text in names:
                found.add((text, node.start_point[0] + 1))
                continue
        stack.extend(node.children)
    return sorted(found, key=lambda x: (x[1], x[0]))
