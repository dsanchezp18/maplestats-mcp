"""tool_catalogue.json stores a repeated schema definition once, and reads back whole.

`Provenance` was in the output schema of every tool, 1.8 MB of the 3.6 MB file
(2026-11-28). The file now holds each definition that two or more schemas carry
word for word once, under "defs"; read_catalogue puts them back, so the server,
search_tools and every other reader see the schemas they saw before.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

from maplestats_mcp import catalogue
from maplestats_mcp.catalogue import CATALOGUE_PATH, expand_catalogue, read_catalogue

ROOT = Path(__file__).resolve().parents[1]


def _raw() -> dict:
    return json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))


def _tool(name: str, defs: dict, key: str = "output_schema") -> dict:
    return {"name": name, key: {"type": "object", "$defs": defs}}


def test_the_file_holds_each_shared_definition_once():
    raw = _raw()
    assert raw["format"] == catalogue.CATALOGUE_FORMAT == 2
    uses: dict[str, int] = {}
    for module in raw["modules"].values():
        for tool in module["tools"]:
            for key in ("parameters", "output_schema"):
                for body in (tool.get(key) or {}).get("$defs", {}).values():
                    if set(body) == {"$shared"}:
                        uses[body["$shared"]] = uses.get(body["$shared"], 0) + 1
    assert set(uses) == set(raw["defs"]), "a shared definition nothing points to, or a lost one"
    assert all(count > 1 for count in uses.values()), "a definition used once is not shared"
    assert uses["Provenance"] > 400
    assert CATALOGUE_PATH.stat().st_size < 2_500_000, "the definitions are inline again"


def test_reading_gives_whole_schemas_with_no_pointer_left():
    modules = read_catalogue()
    assert modules is not None
    text = json.dumps(modules)
    assert '"$shared"' not in text
    wds = {t["name"]: t for t in modules["statcan"]["tools"]}
    provenance = wds["wds_get_cube_metadata"]["output_schema"]["$defs"]["Provenance"]
    assert provenance["type"] == "object" and "source" in provenance["properties"]


def test_sharing_and_expanding_gives_back_the_same_schemas_in_the_same_order():
    provenance = {"type": "object", "properties": {"source": {"type": "string"}}}
    row_a = {"type": "object", "properties": {"a": {"type": "integer"}}}
    row_b = {"type": "object", "properties": {"b": {"type": "integer"}}}
    tools = [
        _tool("one", {"Row": row_a, "Provenance": provenance}),
        _tool("two", {"Provenance": provenance, "Row": row_b}),
        _tool("three", {"Row": row_b, "Only": {"type": "string"}}),
        _tool("four", {"Row": row_b}, key="parameters"),
        _tool("five", {"Row": row_a}),
    ]
    before = copy.deepcopy(tools)

    shared = catalogue._share_definitions(tools)

    # The more common body of a name keeps the name; a definition one schema has stays inline.
    assert shared == {"Provenance": provenance, "Row": row_b, "Row~2": row_a}
    assert tools[0]["output_schema"]["$defs"] == {
        "Row": {"$shared": "Row~2"},
        "Provenance": {"$shared": "Provenance"},
    }
    assert tools[2]["output_schema"]["$defs"]["Only"] == {"type": "string"}

    data = {"format": 2, "defs": shared, "modules": {"m": {"files": [], "tools": tools}}}
    expanded = expand_catalogue(json.loads(json.dumps(data)))
    assert expanded is not None
    assert json.dumps(expanded["m"]["tools"]) == json.dumps(before)


def test_each_tool_gets_its_own_copy_of_a_shared_definition():
    body = {"type": "object", "properties": {"x": {"type": "string"}}}
    tools = [_tool("one", {"P": copy.deepcopy(body)}), _tool("two", {"P": copy.deepcopy(body)})]
    shared = catalogue._share_definitions(tools)
    expanded = expand_catalogue(
        {"format": 2, "defs": shared, "modules": {"m": {"files": [], "tools": tools}}}
    )
    assert expanded is not None
    one, two = (t["output_schema"]["$defs"]["P"] for t in expanded["m"]["tools"])
    one["properties"]["x"]["type"] = "integer"
    assert two == body


def test_the_earlier_format_is_still_read():
    """scripts/check_tool_surface.py reads the catalogue as it was at the merge base."""
    old = {"format": 1, "modules": {"m": {"files": [], "tools": [_tool("one", {"P": {}})]}}}
    assert expand_catalogue(copy.deepcopy(old)) == old["modules"]
    assert expand_catalogue({"format": 0, "modules": {}}) is None


def test_the_surface_script_expands_as_the_server_does():
    """The script keeps its own few lines of expansion, so it runs without the package."""
    spec = importlib.util.spec_from_file_location(
        "check_tool_surface_for_defs", ROOT / "scripts" / "check_tool_surface.py"
    )
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = script
    spec.loader.exec_module(script)

    assert script.expand(_raw())["modules"] == read_catalogue()
    old = {"format": 1, "modules": {"m": {"files": [], "tools": [_tool("one", {"P": {}})]}}}
    assert script.expand(copy.deepcopy(old)) == old
