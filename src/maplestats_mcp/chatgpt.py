"""The ChatGPT profile: a short list of tools, each exposed under its own name.

OpenAI refused the full server for the ChatGPT directory on 2026-12-24. Guideline 6.2b
asks for every operation a model can call to be its own tool, and rules out finding
operations with one tool and running them with a generic executor, which is what
search_tools and call_tool do. This profile has neither. It lists `TOOLS`, and nothing
else can run through it: not by name, and not through reproduce_code, which runs the tool
it is given and so accepts only the listed ones.

It is served beside the full server, at /chatgpt/mcp (asgi.py). /mcp does not change.

What differs from the full server for a listed tool:

- the listing has no output schema: the schemas are most of a listing's size, and results
  are brief by default here, which the full schema does not describe;
- `detail` ("brief" or "full"), which call_tool takes on the full server, is an argument
  of the tool itself;
- descriptions and error messages do not send the model to a tool that is not listed.
  tests/test_chatgpt_profile.py fails when a description names one.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Sequence
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.server.transforms import GetToolNext, Transform
from fastmcp.tools import Tool
from fastmcp.utilities.versions import VersionSpec

from maplestats_mcp import server
from maplestats_mcp.catalogue import module_dirs, read_catalogue
from maplestats_mcp.shared.brief import exempt as brief_exempt
from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.response_budget import DETAIL_ARGUMENT, with_detail

PATH = "/chatgpt/mcp"

# Grouped by source. Adding one means a new review by OpenAI, so keep the list to what
# answers most questions; every description it adds is also read in every conversation.
TOOLS: tuple[str, ...] = (
    # Statistics Canada: headline figures, tables and series.
    "statcan_indicators_get_indicators",
    "wds_search_cubes",
    "wds_get_cube_metadata",
    "wds_query_table",
    "wds_query_series",
    "wds_get_data_from_vectors",
    "wds_get_data_from_cube_coord",
    "wds_get_full_table_download",
    # The Daily, definitions and survey methods.
    "statcan_daily_get_releases",
    "statcan_daily_get_article",
    "statcan_concepts_search",
    "statcan_concepts_get_definition",
    "statcan_surveys_search_surveys",
    "statcan_surveys_get_survey_metadata",
    # 2021 Census Profile. No public use microdata: the tools that find a file's address
    # are blocked by StatCan's bot check (0 of 129 searches had succeeded by 2026-12-24).
    "statcan_census_profile_search_geography",
    "statcan_census_profile_search_characteristic",
    "statcan_census_profile_get_data",
    # Bank of Canada and CMHC.
    "boc_search_series",
    "boc_get_series",
    "boc_get_observations",
    "cmhc_list_categories",
    "cmhc_list_metropolitan_areas",
    "cmhc_get_table_options",
    "cmhc_get_table_data",
    # Open-data portals: federal, provincial and city catalogues.
    "ckan_list_portals",
    "ckan_search_datasets",
    "ckan_get_dataset",
    "ckan_describe_resource",
    "ckan_read_resource",
    "ckan_datastore_search",
    "ckan_datastore_aggregate",
    "toronto_get_ward_profile",
    # Arithmetic with citations, a check of the figures cited, and code.
    "calc_ratio",
    "calc_rank",
    "calc_cagr",
    "check_answer",
    "reproduce_code",
)
_LISTED = frozenset(TOOLS)

# reproduce_code runs the tool it is given: these are the ones it may be given here.
REPRODUCIBLE: tuple[str, ...] = tuple(
    name
    for name in TOOLS
    if not name.startswith("calc_") and name not in {"check_answer", "reproduce_code"}
)

INSTRUCTIONS = """\
MapleStats reads official Canadian open data and returns each value with its citation.
Use it for a Canadian figure: Statistics Canada, the Bank of Canada, CMHC housing data,
the 2021 Census, and federal, provincial and city open-data portals.

Where to start:
- A headline figure (unemployment, CPI, GDP, population, retail trade) for Canada or a
  province: statcan_indicators_get_indicators.
- Any other Statistics Canada table: wds_search_cubes, then wds_get_cube_metadata, then
  wds_get_data_from_cube_coord, or wds_get_data_from_vectors for known vectors.
- A place in the 2021 Census: statcan_census_profile_search_geography and
  statcan_census_profile_search_characteristic, then statcan_census_profile_get_data.
- Interest and exchange rates: boc_search_series, then boc_get_observations.
- Rents, vacancy rates and housing starts: cmhc_get_table_options, then
  cmhc_get_table_data.
- City, provincial and other federal data: ckan_search_datasets with a portal, then
  ckan_get_dataset and ckan_read_resource or ckan_datastore_search.

For the latest figure ask for the latest periods (latest_n, recent), not a date range you
choose: your sense of today's date may be out of date. A table number is not an answer;
fetch the values. Cite every figure with its table or series, reference period and release
date. Keep quality flags (use with caution, too unreliable) with the value. For a monthly
Statistics Canada headline report the seasonally adjusted series unless asked otherwise,
and say which. Use the calc_ tools for ratios, rankings and compound growth. check_answer
re-reads the Statistics Canada and Bank of Canada figures an answer cites. reproduce_code
writes a script that fetches the same data from the publisher.

Results are brief by default; detail="full" returns every field. For a question in French
pass lang="fr". If a result names a tool that is not in your tool list, it is not available
here. If the data are not published, or no listed tool covers them, say so and do not
estimate them. This is information, not investment, tax or legal advice.
"""

# Sentences of a listed tool's description that send the reader to one that is not listed,
# and what replaces them. Exact text, spaces and line ends aside.
_DESCRIPTION_EDITS: dict[str, tuple[tuple[str, str], ...]] = {
    "wds_search_cubes": (
        ("; statcan_delta_list_real_time_tables pairs the 19 with their regular tables", ""),
    ),
    "statcan_daily_get_article": ((" or statcan_daily_search_archive", ""),),
    "statcan_surveys_search_surveys": (
        (
            (
                "Distinct from statcan_reference_search_documents/search_analysis "
                "(documents about surveys) and from"
            ),
            "Distinct from",
        ),
    ),
    "statcan_surveys_get_survey_metadata": (
        (
            "not here: read them with statcan_reference_get_section_text",
            "not here: look for the guide on Statistics Canada's site",
        ),
    ),
    "cmhc_list_categories": (
        (
            (
                "Read docs://cmhc/well-known-categories first - it already lists the common "
                "categories with their exact spelling. "
            ),
            "",
        ),
        (
            'pass geography_type="Province" with an id from cmhc_list_provinces,',
            'pass geography_type="Province" with the province\'s id,',
        ),
    ),
    "cmhc_list_metropolitan_areas": (
        ("(an id or name from cmhc_list_provinces)", "(an id or a name)"),
    ),
    "cmhc_get_table_data": (
        (
            (
                "; cmhc_get_methodology has the survey's timing, scope, definitions and "
                "CMHC's release rules"
            ),
            "",
        ),
    ),
}

# Error messages are written for the full server, in many modules. The phrases that name a
# gateway tool inside a sentence worth keeping are cut first; any sentence that still names
# one is dropped whole.
_GATEWAY = re.compile(r"\b(?:search_tools|plan_query|call_tool)\b")
_ERROR_CUTS = tuple(
    re.compile(pattern)
    for pattern in (
        r"\s*\([^()]*\b(?:search_tools|plan_query|call_tool)\b[^()]*\)",
        r" if search_tools or plan_query lists\s+one",
        r" si\s+search_tools ou plan_query en liste une",
        r" with\s+search_tools(?=[.,])",
        r" avec search_tools(?=[.,])",
    )
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _flexible(text: str) -> re.Pattern[str]:
    """`text` as a pattern that reads any run of spaces or line ends as one."""
    return re.compile(r"\s+".join(re.escape(word) for word in text.split(" ")))


def edit_description(name: str, description: str) -> str:
    for old, new in _DESCRIPTION_EDITS.get(name, ()):
        description = _flexible(old).sub(lambda _, new=new: new, description)
    return description


def without_gateway(message: str) -> str:
    """An error message less what it says about tools this profile does not have."""
    if not _GATEWAY.search(message):
        return message
    for cut in _ERROR_CUTS:
        message = cut.sub("", message)
    kept = [s for s in _SENTENCE_END.split(message) if not _GATEWAY.search(s)]
    return " ".join(kept) or "The call failed. Do not answer from memory."


def listed_tool(tool: Tool) -> Tool:
    """`tool` as this profile lists it: a copy, since the full server shares the original."""
    parameters: dict[str, Any] = copy.deepcopy(tool.parameters)
    properties = parameters.setdefault("properties", {})
    if not brief_exempt(tool.name):
        properties[DETAIL_ARGUMENT] = {
            "type": "string",
            "enum": ["brief", "full"],
            "default": "brief",
            "description": "'brief': values, units, citation, flags and caveats, long lists "
            "as CSV text. 'full': every field and the full provenance.",
        }
    if tool.name == "reproduce_code":
        properties["tool_name"] = {**properties["tool_name"], "enum": list(REPRODUCIBLE)}
    return tool.model_copy(
        update={
            "description": edit_description(tool.name, tool.description or ""),
            "parameters": parameters,
            "output_schema": None,
        }
    )


class ListedToolsTransform(Transform):
    """Show, and resolve, only the listed tools; no resources and no prompts."""

    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        by_name = {tool.name: tool for tool in tools}
        return [listed_tool(by_name[name]) for name in TOOLS if name in by_name]

    async def get_tool(
        self, name: str, call_next: GetToolNext, *, version: VersionSpec | None = None
    ) -> Tool | None:
        if name not in _LISTED:
            return None
        tool = await call_next(name, version=version)
        return None if tool is None else listed_tool(tool)

    # docs:// pages and prompts describe the full server and its gateway tools.
    async def list_resources(self, resources: Any) -> Any:
        return []

    async def get_resource(self, uri: str, call_next: Any, *, version: Any = None) -> None:
        return None

    async def list_resource_templates(self, templates: Any) -> Any:
        return []

    async def get_resource_template(self, uri: str, call_next: Any, *, version: Any = None) -> None:
        return None

    async def list_prompts(self, prompts: Any) -> Any:
        return []

    async def get_prompt(self, name: str, call_next: Any, *, version: Any = None) -> None:
        return None


class ProfileErrorMiddleware(Middleware):
    """Outermost: no error sends the model to a gateway tool."""

    async def on_call_tool(self, context: MiddlewareContext, call_next: CallNext) -> Any:
        try:
            return await call_next(context)
        except Exception as exc:
            message = str(exc)
            cleaned = without_gateway(message)
            if cleaned == message:
                raise
            raise ToolError(cleaned) from exc


class ProfileCallMiddleware(Middleware):
    """Brief results by default, and reproduce_code held to the listed tools."""

    async def on_call_tool(self, context: MiddlewareContext, call_next: CallNext) -> Any:
        message = context.message
        arguments = dict(getattr(message, "arguments", None) or {})
        if message.name == "reproduce_code":
            wanted = arguments.get("tool_name")
            if wanted is not None and wanted not in REPRODUCIBLE:
                raise InvalidInput(
                    "tool_name must be one of the data tools in your tool list. "
                    "Fix: pass the name of the tool whose result you want to reproduce."
                )
        updated = message.model_copy(update={"arguments": with_detail(arguments, None)})
        return await call_next(context.copy(message=updated))


def build_chatgpt_server() -> FastMCP:
    mcp = server.new_server("maplestats-chatgpt", INSTRUCTIONS)
    catalogue = read_catalogue() or {}
    for module_dir in module_dirs():
        entry = catalogue.get(module_dir.name)
        # Only the modules with a listed tool: the rest would be built to be hidden.
        if entry is not None and _LISTED.isdisjoint(item["name"] for item in entry["tools"]):
            continue
        server.add_module(mcp, module_dir, entry)
    mcp.add_middleware(ProfileErrorMiddleware())
    server.add_middleware(mcp, ProfileCallMiddleware())
    mcp.add_transform(ListedToolsTransform())
    return mcp
