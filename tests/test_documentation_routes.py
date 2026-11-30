"""shared/documentation.py's routes name real tools, and docs_find_data_documentation
serves them for a tool, a module or a prefix."""

from __future__ import annotations

import json
from typing import Any

from fastmcp import Client
from mcp.types import TextContent

from maplestats_mcp.catalogue import read_catalogue
from maplestats_mcp.modules.docs.client import _summary
from maplestats_mcp.server import mcp
from maplestats_mcp.shared.documentation import ROUTES


def _text(content: list[Any]) -> str:
    return "".join(c.text for c in content if isinstance(c, TextContent))


async def _find(client: Client, tool: str, lang: str = "en") -> dict:
    result = await client.call_tool(
        "call_tool",
        {
            "name": "docs_find_data_documentation",
            "arguments": {"tool": tool, "lang": lang},
            "detail": "full",
        },
    )
    return json.loads(_text(result.content))


def test_every_route_names_a_module_and_a_tool_that_exist():
    modules = read_catalogue() or {}
    assert modules, "tool_catalogue.json is missing"
    schemas = {
        tool["name"]: tool.get("parameters") or {}
        for entry in modules.values()
        for tool in entry["tools"]
    }
    for module, routes in ROUTES.items():
        assert module in modules, f"{module} is not a module folder"
        assert routes, module
        for route in routes:
            assert route.tool in schemas, f"{module}: {route.tool} is not a tool"
            properties = schemas[route.tool].get("properties", {})
            for argument in route.arguments:
                assert argument in properties, f"{route.tool} has no argument {argument}"


def test_summary_is_the_title_paragraph_on_one_line():
    assert _summary("Get a table:\n    columns and units.\n\n    Use for: more.") == (
        "Get a table: columns and units."
    )
    assert len(_summary("word " * 100)) <= 203 and _summary("word " * 100).endswith("...")


async def test_a_toronto_tool_is_sent_to_the_city_record_and_statcan_definitions():
    async with Client(mcp) as client:
        data = await _find(client, "toronto_get_neighbourhood_profile")
    assert data["module"] == "toronto"
    routes = {(r["kind"], r["tool"]): r for r in data["routes"]}
    assert routes[("dataset_record", "ckan_get_dataset")]["arguments"] == {"portal": "toronto"}
    assert ("definition", "statcan_concepts_search") in routes
    assert routes[("method", "statcan_surveys_get_survey_metadata")]["arguments"] == {
        "survey_id": 3901
    }
    assert all(r["summary"] for r in data["routes"])
    assert any("provenance.licence" in line for line in data["in_every_result"])


async def test_a_module_or_a_prefix_resolves_and_docs_pages_follow_the_language():
    async with Client(mcp) as client:
        by_tool = await _find(client, "wds_get_data_from_vectors")
        by_prefix = await _find(client, "boc_")
        by_module = await _find(client, "cmhc", lang="fr")
    assert by_tool["module"] == "statcan"
    assert "docs://statcan/gotchas" in by_tool["docs_pages"]
    assert not any("/fr/" in uri for uri in by_tool["docs_pages"])
    assert by_prefix["module"] == "boc"
    assert [r["tool"] for r in by_module["routes"]] == ["cmhc_get_methodology"]
    assert "docs://cmhc/fr/methodologie-ell" in by_module["docs_pages"]
    assert by_module["in_every_result"][0].startswith("provenance.source et")


async def test_a_source_without_routes_says_so_and_an_unknown_name_is_an_error():
    async with Client(mcp) as client:
        none = await _find(client, "pbo")
        assert none["routes"] == [] and "No documentation tool" in none["note"]
        missing = await client.call_tool(
            "call_tool",
            {"name": "docs_find_data_documentation", "arguments": {"tool": "nope"}},
            raise_on_error=False,
        )
    assert missing.is_error
    assert "search_tools" in _text(missing.content)


async def test_search_tools_finds_the_definition_and_documentation_tools():
    async with Client(mcp) as client:
        for query, expected in (
            ("definition of core housing need", "statcan_concepts_search"),
            ("définition officielle d'une variable du recensement", "statcan_concepts_"),
            ("what documents this figure, its methodology and data dictionary", "docs_find_"),
        ):
            result = await client.call_tool("search_tools", {"query": query})
            names = [tool["name"] for tool in json.loads(_text(result.content))]
            assert any(name.startswith(expected) for name in names[:3]), (query, names)
