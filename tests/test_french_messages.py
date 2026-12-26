"""Every sentence of a French answer is French: call_tool's own errors, the reasons in
argument errors, upstream errors of loaders shared by both languages, and numbers."""

from __future__ import annotations

import ast
import asyncio
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client
from mcp.types import TextContent

from maplestats_mcp.server import mcp
from maplestats_mcp.shared.i18n import fr_number

SOURCE = Path(__file__).resolve().parents[1] / "src" / "maplestats_mcp"


async def _error(name: str, arguments: dict[str, Any], lang: str = "fr") -> str:
    async with Client(mcp) as client:
        result = await client.call_tool(
            "call_tool",
            {"name": name, "arguments": {**arguments, "lang": lang}},
            raise_on_error=False,
        )
    assert result.is_error
    first = result.content[0]
    assert isinstance(first, TextContent)
    return first.text.replace("\u00a0", " ")


@pytest.mark.parametrize(
    ("name", "arguments", "english", "french"),
    [
        ("salary_disclosure_search", {}, "Unknown tool", "Outil inconnu : "),
        ("wds_get_data_from_vector", {}, "Did you mean", "Vouliez-vous dire wds_get_data"),
        ("call_tool", {}, "is called directly", "s'appelle directement"),
        (
            "gleif_search_entities",
            {"name": "x", "limit": -1},
            "limit must be 1 or more",
            "limit doit être 1 ou plus (reçu -1)",
        ),
        (
            "gleif_search_entities",
            {"name": "x", "limit": 1000},
            "limit must be 50 or less",
            "limit doit être 50 ou moins (reçu 1000)",
        ),
        (
            "calc_cagr",
            {"series": {"vectr": 1}},
            "series: unknown key vectr; a series is vector_id",
            "series : clé inconnue vectr ; une série est vector_id",
        ),
        (
            "check_answer",
            {"question": "q", "figures": ["zzz"]},
            "figures.0 must be an object",
            "figures.0 doit être un objet",
        ),
        (
            "check_answer",
            {"question": "q", "figures": 3},
            "figures must be a list",
            "figures doit être une liste",
        ),
    ],
)
async def test_the_reason_of_an_error_is_in_the_language_of_the_call(
    name: str, arguments: dict[str, Any], english: str, french: str
) -> None:
    text = await _error(name, arguments)
    assert french in text
    assert english not in text
    assert "Input should be" not in text
    assert "Value error" not in text
    text = await _error(name, arguments, "en")
    assert english in text
    assert french not in text


@pytest.mark.parametrize(
    ("name", "instead"),
    [
        ("oecd_query_dataset", "oecd_get_data"),
        ("eurostat_query_dataset", "eurostat_get_data"),
        ("wds_query_table", "wds_get_data_from_vectors"),
    ],
)
async def test_a_switched_off_tool_names_the_tool_of_its_own_source(
    name: str, instead: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from maplestats_mcp import server

    monkeypatch.setattr(server, "_resolve_tool_name", lambda *_: None)
    english = await _error(name, {}, "en")
    assert f"{name} is switched off on this server" in english
    assert instead in english
    french = await _error(name, {})
    assert f"{name} est désactivé sur ce serveur" in french
    assert instead in french
    assert "switched off" not in french
    # The message carries its own fix, so no general hint follows it.
    assert english.count("Fix:") == 1
    assert french.count("Solution :") == 1


async def test_a_french_fix_is_marked_once() -> None:
    # "Correctif :" is not a marker error_hints knows, so a second, general fix followed.
    text = await _error(
        "calc_ratio",
        {"numerator": {"vector_id": 1}, "denominator": {"vector_id": 2}, "period": "soon"},
    )
    assert text.count("Solution :") == 1
    left = [p for p in SOURCE.rglob("*.py") if "Correctif :" in p.read_text("utf-8")]
    assert left == []


@pytest.mark.parametrize(
    ("name", "arguments", "english"),
    [
        ("imf_search_datasets", {"query": "inflation"}, "did not answer"),
        ("oecd_search_datasets", {"query": "inflation"}, "did not answer"),
        ("oeb_describe_dataset", {"dataset": "yearbook"}, "did not answer"),
        ("eccc_coverages_search", {"query": "température"}, "did not respond"),
        ("elections_contributions_search", {"party": "liberal"}, "did not answer"),
        ("sdmx_get_vector_data", {"vector_id": 0}, "Vector ids are positive"),
        ("wds_get_series_info", {}, "pass exactly one of"),
        ("wds_get_series_as_of", {"as_of": "2024-01-01"}, "pass exactly one of"),
        ("wds_get_changed_series_data", {}, "pass exactly one of"),
    ],
)
async def test_a_source_that_does_not_answer_is_reported_in_french(
    name: str, arguments: dict[str, Any], english: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(self: httpx.AsyncClient, request: httpx.Request, **_: Any) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    async def no_wait(_: float) -> None:
        return None

    monkeypatch.setattr(httpx.AsyncClient, "send", down)
    monkeypatch.setattr(asyncio, "sleep", no_wait)
    assert english in await _error(name, arguments, "en")
    assert english not in await _error(name, arguments)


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
