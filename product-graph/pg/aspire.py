"""Read a .NET Aspire AppHost with Tree-sitter: the deploy manifest of an Aspire app.

`read_apphost(path)` returns {resource name: {"kind", "path", "references"}},
where references lists (resource name, how) for every `.WithReference(x)` and
`.WaitFor(x)` on the resource's builder chain. A resource is a project
(`AddDotnetProject`, `AddProject`), a container resource (`AddRedis`,
`AddRabbitMQ`, `AddPostgres`, a database added to one) or a proxy (`AddYarp`).
"""

from __future__ import annotations

from pathlib import Path

import tree_sitter as ts
import tree_sitter_c_sharp

PARSER = ts.Parser(ts.Language(tree_sitter_c_sharp.language()))

RESOURCE_KINDS = {
    "AddDotnetProject": "application",
    "AddProject": "application",
    "AddYarp": "infrastructure",
    "AddRedis": "datastore",
    "AddPostgres": "datastore",
    "AddDatabase": "datastore",
    "AddRabbitMQ": "broker",
    "AddKafka": "broker",
}


def text(src: bytes, node) -> str:
    return src[node.start_byte : node.end_byte].decode()


def calls_in_chain(src: bytes, node):
    """Yield (method name, argument nodes) for each call in a fluent chain, innermost first."""
    chain = []
    while node is not None and node.type == "invocation_expression":
        fn = node.child_by_field_name("function")
        args = node.child_by_field_name("arguments")
        if fn is not None and fn.type == "member_access_expression":
            name = text(src, fn.child_by_field_name("name"))
            chain.append((name, [a for a in args.named_children] if args else [], fn))
            node = fn.child_by_field_name("expression")
        else:
            break
    yield from reversed(chain)
    yield ("__receiver__", [node], None)


def string_arg(src: bytes, arg) -> str | None:
    for n in [arg] + list(arg.named_children):
        if n.type == "string_literal":
            return text(src, n).strip('"')
    return None


def read_apphost(path: Path) -> dict[str, dict]:
    src = path.read_bytes()
    tree = PARSER.parse(src)
    resources: dict[str, dict] = {}
    by_var: dict[str, str] = {}

    def handle(expr, var: str | None):
        chain = list(calls_in_chain(src, expr))
        receiver = chain[-1][1][0]
        name = None
        for method, args, _ in chain[:-1]:
            if method in RESOURCE_KINDS and name is None and args:
                name = string_arg(src, args[0])
                entry = {
                    "kind": RESOURCE_KINDS[method],
                    "references": [],
                    "line": expr.start_point[0] + 1,
                }
                if method in ("AddDotnetProject", "AddProject") and len(args) > 1:
                    entry["path"] = string_arg(src, args[1])
                if (
                    method == "AddDatabase"
                    and receiver is not None
                    and text(src, receiver) in by_var
                ):
                    entry["parent"] = by_var[text(src, receiver)]
                resources[name] = entry
            elif method in ("WithReference", "WaitFor") and args:
                ref = text(src, args[0])
                target = by_var.get(ref)
                owner = name or by_var.get(text(src, receiver)) if receiver is not None else name
                if target and owner:
                    resources[owner]["references"].append((target, method, expr.start_point[0] + 1))
        if name is None and receiver is not None and text(src, receiver) in by_var:
            name = by_var[text(src, receiver)]
        if var and name:
            by_var[var] = name

    stack = [tree.root_node]
    while stack:
        node = stack.pop()  # depth first, in source order: a variable is defined before it is used
        if node.type == "variable_declarator":
            value = node.named_children[-1] if node.named_children else None
            if value is not None and value.type == "invocation_expression":
                handle(value, text(src, node.child_by_field_name("name") or node.named_children[0]))
                continue
        if (
            node.type == "expression_statement"
            and node.named_children
            and node.named_children[0].type == "invocation_expression"
        ):
            handle(node.named_children[0], None)
            continue
        stack.extend(reversed(node.named_children))
    return resources
