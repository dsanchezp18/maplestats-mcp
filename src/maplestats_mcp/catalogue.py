"""The tool catalogue: what every module tool lists as, without importing it.

Importing every module's tools.py took about 11 of the 17 s the server
needed to import on 2026-10-22, and Render's free tier starts it cold after
each idle spell. tool_catalogue.json holds, per module, its component files
and each tool's listing (name, title, description, input and output schemas,
annotations, meta), so server.py lists and searches tools from it and imports
a module's code only when one of its tools is first resolved.

`uv run python scripts/build_tool_catalogue.py` regenerates the file;
tests/test_tool_catalogue.py fails when it no longer matches the code.

A schema definition that several tools carry word for word (`Provenance` is in
every output schema) is written once, under "defs", and each tool's `$defs`
points to it. That halved the file (3.6 MB to 1.7 MB on 2026-11-28).
read_catalogue puts the definitions back, so every reader sees whole schemas.
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from fastmcp.prompts.base import Prompt
from fastmcp.resources.base import Resource
from fastmcp.resources.template import ResourceTemplate
from fastmcp.server.providers.filesystem_discovery import (
    extract_components,
    import_module_from_file,
)
from fastmcp.tools import Tool
from fastmcp.tools.base import ToolResult
from fastmcp.utilities.components import FastMCPComponent
from pydantic import Field

from maplestats_mcp import config, gis_profile
from maplestats_mcp.retired import RETIRED_MODULES, is_retired

MODULES_ROOT = Path(__file__).parent / "modules"
CATALOGUE_PATH = Path(__file__).parent / "tool_catalogue.json"
CATALOGUE_FORMAT = 2

# Format 1 held every schema whole; format 2 stores repeated `$defs` entries once.
# scripts/check_tool_surface.py reads the file as it was at the merge base, so
# both are still read.
_READABLE_FORMATS = frozenset({1, 2})
_SCHEMA_KEYS = ("parameters", "output_schema")
_SHARED = "$shared"
TOOL_FILES = frozenset({"tools.py"})
EXTRA_FILES = frozenset({"resources.py", "prompts.py"})

# The Tool fields tools/list and search_tools show; the rest (the function,
# auth, task settings) stay behind until the module is imported.
_LISTED_FIELDS = {
    "name",
    "version",
    "title",
    "description",
    "icons",
    "tags",
    "meta",
    "parameters",
    "output_schema",
    "annotations",
    "timeout",
}

# Tools a setting can switch off. The first two a module defines only when its setting
# allows it; the PURE geospatial class (gis_profile.py) is always defined and hidden here,
# while MAPLE_GIS is off. The catalogue is built with every switch on and lists a tool only
# while its switch is.
# Retired 2026-12-30: StatCan blocks the pages they read (config.get_statcan_reference_enabled).
RETIRED_TOOLS: frozenset[str] = frozenset(
    f"statcan_reference_{name}"
    for name in (
        "search_documents",
        "search_analysis",
        "search_data",
        "get_publication",
        "get_section_text",
    )
)

TOOL_SWITCHES: dict[str, Callable[[], bool]] = {
    **dict.fromkeys(RETIRED_TOOLS, config.get_statcan_reference_enabled),
    "statcan_pumf_tabulate": config.get_pumf_tabulate_enabled,
    "wds_query_series": config.get_query_series_enabled,
    "wds_query_table": config.get_query_series_enabled,
    "eurostat_query_dataset": config.get_query_series_enabled,
    "oecd_query_dataset": config.get_query_series_enabled,
    **dict.fromkeys(gis_profile.PURE_GIS_TOOLS, config.get_gis_enabled),
}
_SWITCH_ENV = {
    "MAPLE_PUMF_TABULATE": "1",
    "MAPLE_QUERY_SERIES": "1",
    "MAPLE_GIS": "1",
    "MAPLE_STATCAN_REFERENCE": "1",
}

# Switches that are a profile, not a limit: while one is off its tool reads as an unknown
# name, where the others say they are switched off on this server (server.py's call_tool).
PROFILE_SWITCHES: frozenset[str] = gis_profile.PURE_GIS_TOOLS


def tool_enabled(name: str) -> bool:
    """False for a retired module's tool or one a setting switched off; True otherwise."""
    if is_retired(name):
        return False
    switch = TOOL_SWITCHES.get(name)
    return switch is None or switch()


def module_hidden(entry: dict[str, Any]) -> bool:
    """Whether switches hide every tool of a catalogued module, and it has nothing else.

    Such a module is not registered at all (preload would import it to list nothing), and
    docs://catalogue leaves it out. A module with resources or prompts stays: those are
    served whatever its tools do.
    """
    tools = entry["tools"]
    if not tools or any(Path(name).name in EXTRA_FILES for name in entry["files"]):
        return False
    return not any(tool_enabled(tool["name"]) for tool in tools)


class CatalogueTool(Tool):
    """A tool as listed in the catalogue, with no function behind it.

    Listing and search use it; a call resolves the tool by name, which
    imports the module and runs the real one instead.
    """

    module: str = Field(exclude=True)

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        raise RuntimeError(f"{self.name} is a catalogue entry; resolve it with get_tool to run it")


def module_dirs() -> list[Path]:
    """Module folders the server registers, less the retired ones; _example/ is the template."""
    return [
        path
        for path in sorted(MODULES_ROOT.iterdir())
        if path.is_dir() and not path.name.startswith("_") and path.name not in RETIRED_MODULES
    ]


def component_files(root: Path) -> list[Path]:
    """A module's tools.py, resources.py and prompts.py files, sub-APIs included.

    Every other file stays unimported: FileSystemProvider's own scan also
    imported each module's __tests__/ (and so pytest) and client helpers,
    250 files and about 6 s of startup on 2026-09-24.
    """
    return sorted(
        path
        for path in root.rglob("*.py")
        if path.name in TOOL_FILES | EXTRA_FILES
        and "__pycache__" not in path.parts
        and "__tests__" not in path.parts
    )


def import_components(root: Path, files: Iterable[Path]) -> list[FastMCPComponent]:
    """Import the files as FileSystemProvider does and collect their components.

    An import failure is raised: FileSystemProvider only logs it, so a broken
    module silently disappeared.
    """
    components: list[FastMCPComponent] = []
    for file_path in files:
        module = import_module_from_file(file_path, provider_root=root)
        components.extend(extract_components(module))
    return components


def tool_module(tool: Tool) -> str:
    """The module a tool's function is defined in, as the server imports it.

    The provider imports a module folder as its own package, so the names
    are short: "boc.tools", "statcan.wds.tools".
    """
    if isinstance(tool, CatalogueTool):
        return tool.module
    return getattr(getattr(tool, "fn", None), "__module__", "") or ""


def _tool_entry(tool: Tool) -> dict[str, Any]:
    entry = {
        "module": tool_module(tool),
        **tool.model_dump(mode="json", include=_LISTED_FIELDS, exclude_defaults=True),
    }

    # A set dumps in hash order, which would change the file between runs.
    if tool.tags:
        entry["tags"] = sorted(tool.tags)
    return entry


def _check_component(component: FastMCPComponent, file_path: Path) -> None:
    """Refuse what the catalogue cannot carry or would load from the wrong file."""
    place = f"{component.name} in {file_path}"
    if isinstance(component, Tool) != (file_path.name in TOOL_FILES):
        raise ValueError(f"{place}: tools belong in tools.py, resources and prompts outside it")
    if component.task_config.supports_tasks():
        raise ValueError(f"{place}: background tasks are not supported by the lazy loader")
    if isinstance(component, Tool) and (component.auth is not None or component.execution):
        raise ValueError(f"{place}: per-tool auth and execution are not in the catalogue")
    if not isinstance(component, Tool | Resource | ResourceTemplate | Prompt):
        raise TypeError(f"{place}: unknown component type {type(component).__name__}")


def build_catalogue() -> str:
    """Import every module and render the catalogue file's text.

    One line per tool, so a change to a tool shows as a one-line diff.
    """
    saved = {name: os.environ.get(name) for name in _SWITCH_ENV}
    os.environ.update(_SWITCH_ENV)
    try:
        modules = []
        for root in module_dirs():
            files = component_files(root)
            tools = []
            for file_path in files:
                for component in import_components(root, [file_path]):
                    _check_component(component, file_path)
                    if isinstance(component, Tool):
                        tools.append(_tool_entry(component))
            relative = [path.relative_to(root).as_posix() for path in files]
            modules.append((root.name, relative, sorted(tools, key=lambda t: t["name"])))
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    shared = _share_definitions([tool for _, _, tools in modules for tool in tools])
    lines = [f'{{"format": {CATALOGUE_FORMAT}, "defs": {{']
    lines.append(
        ",\n".join(
            json.dumps(key) + ": " + json.dumps(body, ensure_ascii=False)
            for key, body in shared.items()
        )
    )
    lines.append('}, "modules": {')
    for index, (name, files, tools) in enumerate(modules):
        head = json.dumps(name) + ': {"files": ' + json.dumps(files) + ', "tools": ['
        body = ",\n".join(json.dumps(tool, ensure_ascii=False) for tool in tools)
        tail = "]}" + ("," if index < len(modules) - 1 else "")
        lines.append(head + ("\n" + body + "\n" if body else "") + tail)
    lines.append("}}")
    return "\n".join(lines) + "\n"


def _definitions(tool: dict[str, Any]) -> Iterable[dict[str, Any]]:
    """The `$defs` tables of a tool entry's input and output schemas."""
    for key in _SCHEMA_KEYS:
        schema = tool.get(key)
        if isinstance(schema, dict) and isinstance(schema.get("$defs"), dict):
            yield schema["$defs"]


def _share_definitions(tools: list[dict[str, Any]]) -> dict[str, Any]:
    """Move each definition two or more schemas carry word for word into one table.

    The tool entries are changed in place: a shared definition becomes
    {"$shared": key}, in the same position, so expanding gives back the same
    schema, key order included. Two different definitions of one name (models
    of the same name in two modules) get the keys "Name" and "Name~2", the more
    common one first, so the keys do not depend on the order of the modules.
    """
    counts: dict[str, dict[str, int]] = {}
    for tool in tools:
        for defs in _definitions(tool):
            for name, body in defs.items():
                text = json.dumps(body, ensure_ascii=False)
                by_text = counts.setdefault(name, {})
                by_text[text] = by_text.get(text, 0) + 1

    keys: dict[tuple[str, str], str] = {}
    shared: dict[str, Any] = {}
    for name in sorted(counts):
        repeated = [(n, text) for text, n in counts[name].items() if n > 1]
        for position, (_, text) in enumerate(sorted(repeated, key=lambda r: (-r[0], r[1]))):
            key = name if position == 0 else f"{name}~{position + 1}"
            keys[name, text] = key
            shared[key] = json.loads(text)

    for tool in tools:
        for defs in _definitions(tool):
            for name, body in defs.items():
                key = keys.get((name, json.dumps(body, ensure_ascii=False)))
                if key is not None:
                    defs[name] = {_SHARED: key}
    return shared


def expand_catalogue(data: dict[str, Any]) -> dict[str, Any] | None:
    """A parsed catalogue file's modules with every schema whole, or None for a format
    this code does not read.

    Each use of a shared definition gets its own copy: a caller that edits one
    tool's schema must not change another's.
    """
    if data.get("format") not in _READABLE_FORMATS:
        return None
    modules = data["modules"]
    shared = data.get("defs") or {}
    if not shared:
        return modules
    for module in modules.values():
        for tool in module["tools"]:
            for defs in _definitions(tool):
                for name, body in defs.items():
                    if isinstance(body, dict) and set(body) == {_SHARED}:
                        defs[name] = copy.deepcopy(shared[body[_SHARED]])
    return modules


def write_catalogue(path: Path = CATALOGUE_PATH) -> None:
    path.write_text(build_catalogue(), encoding="utf-8", newline="\n")


def read_catalogue(path: Path = CATALOGUE_PATH) -> dict[str, Any] | None:
    """The catalogue's modules by folder name, or None to load every module eagerly."""
    if not path.is_file():
        return None
    return expand_catalogue(json.loads(path.read_text(encoding="utf-8")))
