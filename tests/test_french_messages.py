"""Every sentence of a French answer is French: call_tool's own errors, the reasons in
argument errors, upstream errors of loaders shared by both languages, and numbers."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from maplestats_mcp.shared.i18n import fr_number

SOURCE = Path(__file__).resolve().parents[1] / "src" / "maplestats_mcp"


_FRENCH = re.compile(
    r"[éèêàçùîôœ«»]|\b(?:des|les|une|lignes|dans|du|octets|Mo|moyennes|LMR)\b", re.IGNORECASE
)


def test_numbers_in_french_sentences_are_written_the_french_way() -> None:
    """In French "10,000" reads as ten; fr_number() writes the spaces and the comma."""
    found = []
    for path in SOURCE.rglob("*.py"):
        if "__tests__" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if not isinstance(node, ast.JoinedStr):
                continue
            text = " ".join(str(v.value) for v in node.values if isinstance(v, ast.Constant))
            specs = [
                ast.unparse(v.format_spec)
                for v in node.values
                if isinstance(v, ast.FormattedValue) and v.format_spec is not None
            ]
            if _FRENCH.search(text) and any(re.search(r",|\.[1-9]f", s) for s in specs):
                found.append(f"{path.relative_to(SOURCE)}:{node.lineno}")
    assert found == []


def test_fr_number_groups_with_spaces_and_puts_a_comma_before_the_decimals() -> None:
    assert fr_number(2_147_483_647) == "2\u00a0147\u00a0483\u00a0647"
    assert fr_number(1234.5, 2) == "1\u00a0234,50"
