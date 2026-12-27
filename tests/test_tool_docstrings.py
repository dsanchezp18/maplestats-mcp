"""Every @tool docstring and signature must follow AGENTS.md step 5.

BM25SearchTransform indexes tool docstrings, so a tool without a
`Use for:` line, 8+ `Keywords:` or 8+ `Mots-clés :` terms is harder
(or, for French queries, impossible) to discover. Every tool also takes
a `lang` parameter so callers can pass it uniformly.

The check parses each modules/**/tools.py with `ast` instead of importing
the server, so it runs fast and reports every offending tool at once.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

MODULES = Path(__file__).resolve().parent.parent / "src" / "maplestats_mcp" / "modules"


def _is_tool_decorator(node: ast.expr) -> bool:
    target = node.func if isinstance(node, ast.Call) else node
    if isinstance(target, ast.Name):
        return target.id == "tool"
    return isinstance(target, ast.Attribute) and target.attr == "tool"


def _tool_functions() -> list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    found = []
    for path in sorted(MODULES.rglob("tools.py")):
        rel = path.relative_to(MODULES)
        if "_example" in rel.parts or "__tests__" in rel.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                _is_tool_decorator(d) for d in node.decorator_list
            ):
                found.append((str(rel), node))
    return found


TOOLS = _tool_functions()


def _docstring(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    return inspect.cleandoc(ast.get_docstring(node) or "")


def test_tools_were_found() -> None:
    # Guards against the scan silently matching nothing (e.g. a renamed
    # decorator), which would make every other test here pass vacuously.
    assert len(TOOLS) > 100


def test_every_tool_has_use_for_line() -> None:
    missing = [f"{path}::{node.name}" for path, node in TOOLS if "Use for:" not in _docstring(node)]
    assert not missing, "Tools missing a `Use for:` line:\n" + "\n".join(missing)
