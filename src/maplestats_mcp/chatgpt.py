"""The ChatGPT profiles: servers that list every tool they can run under its own name.

OpenAI refused the full server for the ChatGPT directory on 2026-12-24. Guideline 6.2b
asks for every operation a model can call to be its own tool, and rules out finding
operations with one tool and running them with a generic executor, which is what
search_tools and call_tool do. These profiles have neither. A profile lists its tools, and
nothing else can run through it: not by name, and not through reproduce_code or
reproduce_workbook, which run the tool they are given and so accept only the listed ones.

Both are served beside the full server (asgi.py). /mcp does not change.

- REVIEWED, at /chatgpt/mcp: the short list `TOOLS`, for OpenAI's directory.
- full_profile(), at /chatgpt/full/mcp: every tool this server has. Whole, that listing is
  about 220,000 tokens, so each tool has a short description and a small schema there.
  plan_query says which tools answer a question and read_tool_guide gives one tool's whole
  description; neither runs anything. OpenAI documents no limit on the number of tools
  (read 2026-12-26), so this address is a trial until a ChatGPT account has connected it.

What differs from the full server for a listed tool:

- the listing has no output schema: the schemas are most of a listing's size, and results
  are brief by default here, which the full schema does not describe;
- `detail` ("brief" or "full"), which call_tool takes on the full server, is an argument
  of the tool itself;
- descriptions, results and error messages do not send the model to a tool that is not
  listed. tests/test_chatgpt_profile.py fails when a description names one; what results
  and errors say about one is cut as they are sent (ProfileTextMiddleware).
"""

from __future__ import annotations

import copy
import csv
import functools
import io
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.server.transforms import GetToolNext, Transform
from fastmcp.tools import Tool
from fastmcp.utilities.versions import VersionSpec
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from maplestats_mcp import server
from maplestats_mcp.catalogue import module_dirs, read_catalogue, tool_enabled
from maplestats_mcp.shared.brief import exempt as brief_exempt
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.response_budget import DETAIL_ARGUMENT, with_detail, with_payload

PATH = "/chatgpt/mcp"
FULL_PATH = "/chatgpt/full/mcp"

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
pass lang="fr". If the data are not published, or no listed tool covers them, say so and do not
estimate them. This is information, not investment, tax or legal advice.
"""

FULL_INSTRUCTIONS = """\
MapleStats reads official Canadian open data and returns each value with its citation. Use
it for any Canadian figure. If you do not know which tool has the data, call plan_query with
the question first: it names the tools to call, in order, with their first arguments. Then
call those tools by name. Each tool's description here is short; read_tool_guide returns the
whole one (formats, limits, caveats). Call it before a tool you have not used, or after an
argument error.

Tool names start with their source: wds_, sdmx_ and statcan_ are Statistics Canada; boc_ the
Bank of Canada; cmhc_ housing; ckan_, socrata_, arcgis_hub_ and opendatasoft_ the open-data
portals of governments and cities; cihi_ and phac_ health; eccc_ weather and environment.
Others name a province, a city or an agency.

For the latest figure ask for the latest periods (latest_n, recent), not a date range you
choose: your sense of today's date may be out of date. A table number is not an answer;
fetch the values. Cite every figure with its table or series, reference period and release
date. Keep quality flags (use with caution, too unreliable) with the value, and a source's
terms when the user will reuse the data. For a monthly Statistics Canada headline report the
seasonally adjusted series unless asked otherwise, and say which. Use the calc_ tools for
ratios, rankings and compound growth. check_answer re-reads the Statistics Canada and Bank
of Canada figures an answer cites.

Results are brief by default; detail="full" returns every field. For a question in French
pass lang="fr". If the data are not published, say so and do not estimate them. This is
information, not investment, tax or legal advice.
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

# Results and error messages are written for the full server, in many modules. What names a
# tool that is not listed here is cut from them: first the phrases below, then a parenthesis,
# then the clause that names it, then the whole sentence.
_GATEWAY = frozenset({"search_tools", "plan_query", "call_tool"})
_PHRASE_EDITS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), new)
    for pattern, new in (
        (r" if search_tools or plan_query lists\s+one", ""),
        (r" si\s+search_tools ou plan_query en liste une", ""),
        (r" (?:with|avec)\s+(?:search_tools|statcan_pumf_get_codebook)(?=[.,])", ""),
        (r" Definitions and CMHC's thresholds: cmhc_get_methodology[^.]*\.", ""),
        (r" Définitions et seuils de la SCHL : cmhc_get_methodology[^.]*\.", ""),
        (r", and statcan_daily_search_archive finds releases[^.]*", ""),
        (r", et statcan_daily_search_archive trouve les diffusions[^.]*", ""),
        (r", and census geography tables through statcan_geosuite_", ""),
        (r", et les tableaux de géographie du recensement par statcan_geosuite_", ""),
        (r"the yukon_stats_ tools and the Yukon portal of the ckan_ tools", "the Yukon portal"),
        (
            r"les outils yukon_stats_ et le portail Yukon des outils ckan_ ne peuvent donc pas",
            "le portail Yukon ne peut donc pas",
        ),
        # wds_get_cube_metadata: the other way to read a dimension's leaves is SDMX.
        (r", or sdmx_key_fragment at this position of an sdmx_get_data key.*?in one call", ""),
        (r", ou sdmx_key_fragment à cette position d'une clé sdmx_get_data.*?un seul appel", ""),
    )
)
# The full profile lists every tool, so only the gateway's own names are cut there.
_FULL_PHRASE_EDITS = (
    *_PHRASE_EDITS[:2],
    (re.compile(r" (?:with|avec)\s+search_tools(?=[.,])"), ""),
)
# A word that can be a tool's name (wds_get_series_info), a family of them (sdmx_space_) or
# the address of one of the full server's pages.
_NAME = re.compile(
    r"docs://[^\s,;)]+|(?<![A-Za-z0-9_/.])[a-z][a-z0-9]*(?:_[a-z0-9]+)*_?(?![A-Za-z0-9_])"
)
_PARENTHESIS = re.compile(r"\s*\([^()]*\)")
_CLAUSE = re.compile(r"\s*[;:]\s+")
# "statcan_daily_get_releases or statcan_daily_search_archive": the first is enough.
_EITHER = re.compile(r"(?P<first>\b[a-z0-9_]+) (?:or|ou) (?P<second>[a-z0-9_]+\b)")
# Not after "e.g.", "i.e.", "p. ex." or "St.".
_SENTENCE_END = re.compile(r"(?<=[.!?])(?<!e\.g\.)(?<!i\.e\.)(?<!\bp\.)(?<!\bex\.)(?<!\bSt\.)\s+")


def _flexible(text: str) -> re.Pattern[str]:
    """`text` as a pattern that reads any run of spaces or line ends as one."""
    return re.compile(r"\s+".join(re.escape(word) for word in text.split(" ")))


def edit_description(name: str, description: str) -> str:
    for old, new in _DESCRIPTION_EDITS.get(name, ()):
        description = _flexible(old).sub(lambda _, new=new: new, description)
    return description


@dataclass(frozen=True)
class Profile:
    """One ChatGPT server: its address, what it tells the model, and all it can run."""

    name: str
    path: str
    instructions: str
    tools: tuple[str, ...]
    # Short descriptions and schemas, plus read_tool_guide for what they leave out.
    compact: bool = False
    # The docs:// pages, which describe the full server.
    docs: bool = False
    phrase_edits: tuple[tuple[re.Pattern[str], str], ...] = field(default=(), repr=False)

    @functools.cached_property
    def listed(self) -> frozenset[str]:
        return frozenset(self.tools)

    @functools.cached_property
    def unlisted(self) -> tuple[frozenset[str], frozenset[str]]:
        """The full server's tools this profile does not have, and the prefixes only they use."""
        every = {t["name"] for entry in (read_catalogue() or {}).values() for t in entry["tools"]}

        def prefixes(names: Iterable[str]) -> set[str]:
            return {n[: i + 1] for n in names for i, letter in enumerate(n) if letter == "_"}

        missing = (every | _GATEWAY) - self.listed
        return frozenset(missing), frozenset(prefixes(missing) - prefixes(self.listed))


REVIEWED = Profile("maplestats-chatgpt", PATH, INSTRUCTIONS, TOOLS, phrase_edits=_PHRASE_EDITS)


def full_profile() -> Profile:
    """Every tool the settings leave on, the two that only guide first."""
    names = [t["name"] for entry in (read_catalogue() or {}).values() for t in entry["tools"]]
    first = ("plan_query", GUIDE_TOOL)
    tools = (*first, *(n for n in names if tool_enabled(n) and n not in first))
    return Profile(
        "maplestats-chatgpt-full",
        FULL_PATH,
        FULL_INSTRUCTIONS,
        tools,
        compact=True,
        docs=True,
        phrase_edits=_FULL_PHRASE_EDITS,
    )


def names_unlisted(text: str, asked: str = "", profile: Profile = REVIEWED) -> bool:
    """Whether `text` names a tool that is not listed, other than the one `asked` for."""
    tools, families = profile.unlisted
    return any(
        word != asked
        and (word in tools or word in families or (word.startswith("docs://") and not profile.docs))
        for word in _NAME.findall(text)
    )


def without_unlisted(text: str, asked: str = "", profile: Profile = REVIEWED) -> str:
    """`text` less what it says about tools this profile does not have."""
    named = functools.partial(names_unlisted, asked=asked, profile=profile)
    if not named(text):
        return text

    def first_only(match: re.Match[str]) -> str:
        keep = match["first"] in profile.listed and named(match["second"])
        return match["first"] if keep else match[0]

    for pattern, new in profile.phrase_edits:
        text = pattern.sub(new, text)
    text = _EITHER.sub(first_only, text)
    text = _PARENTHESIS.sub(lambda m: "" if named(m[0]) else m[0], text)
    kept = []
    for sentence in _SENTENCE_END.split(text):
        if named(sentence):
            # What comes before the clause that names it, unless that is only a label ("Fix").
            before = ""
            for clause in _CLAUSE.finditer(sentence):
                if named(sentence[: clause.start()]):
                    break
                before = sentence[: clause.start()]
            if len(before.split()) < 2:
                continue
            sentence = before + "."
        kept.append(sentence)
    return " ".join(kept)


def _clean_csv(text: str, profile: Profile) -> str:
    """The rows of a brief result (shared/brief.py), cell by cell: a note can be a column."""
    if not names_unlisted(text, profile=profile):
        return text
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    for row in csv.reader(io.StringIO(text)):
        writer.writerow([clean_result(cell, profile=profile) for cell in row])
    return out.getvalue().rstrip("\n")


def clean_result(value: Any, key: str = "", profile: Profile = REVIEWED) -> Any:
    """A result with every text put through without_unlisted; a text left empty is dropped."""
    if isinstance(value, str):
        if key == "csv":
            return _clean_csv(value, profile)
        # Only our own notes name tools, and none of them has a line break: an article or a
        # script does, and is left as it is.
        return value if "\n" in value else without_unlisted(value, profile=profile)
    if isinstance(value, dict):
        pairs = ((k, v, clean_result(v, k, profile)) for k, v in value.items())
        return {k: new for k, old, new in pairs if new != "" or old == ""}
    if isinstance(value, list):
        pairs = ((v, clean_result(v, key, profile)) for v in value)
        return [new for old, new in pairs if new != "" or old == ""]
    return value


# Where a description stops being about what the tool does: the words search_tools indexes.
_SEARCH_WORDS = re.compile(r"\n\s*(?:Keywords|Mots-clés)\s*:")
# Characters a short description may take. The 562 tools' whole text, search words left
# out, is 417,000 characters; at 350 each it is 126,000.
COMPACT_CHARS = 350
_DETAIL_TEXT = (
    "'brief': values, units, citation, flags and caveats, long lists as CSV text. 'full': "
    "every field and the full provenance."
)
# Descriptions written for the full server's gateway.
_FULL_DESCRIPTIONS = {
    "plan_query": (
        "Plan which of these tools answer a question about Canadian data. Use it first when the "
        "question does not name its source. Returns the topics, the tools to call for each in "
        "order with their first arguments, the local portals for a province or city it names, "
        "and caveats on combining sources. It calls no source and runs no other tool."
    ),
    "reproduce_workbook": (
        "Write rows you already have as a formatted Excel workbook (.xlsx): one table with a "
        "frozen header and number formats, and a chart when the rows are a time series or a "
        "short list. Use it to hand data to someone who works in Excel. It runs no other tool."
    ),
    "ckan_read_resource": (
        "Read rows of an Excel or CSV file published on one of the listed government open-data "
        "portals (federal, provincial and city). Pass the resource_id that ckan_get_dataset "
        "returned. It reads only files in those catalogues."
    ),
}
# OpenAI's scan (2026-12-26) reads reproduce_workbook's tool_name as a generic executor, the
# reason it refused the first submission: in these profiles the tool only writes rows.
_WORKBOOK = "reproduce_workbook"
_WORKBOOK_RUNS = frozenset({"tool_name", "arguments"})


def compact_description(description: str) -> str:
    """The first sentences of a description, and any sentence that states a source's terms."""
    text = " ".join(_SEARCH_WORDS.split(description)[0].split())
    kept, size = [], 0
    for sentence in _SENTENCE_END.split(text):
        if kept and size + len(sentence) > COMPACT_CHARS and not sentence.startswith("Terms:"):
            size = COMPACT_CHARS  # only terms after this one
            continue
        kept.append(sentence)
        size += len(sentence)
    return " ".join(kept)


def compact_schema(schema: Any) -> Any:
    """A listed schema less what a caller does not need: `null` alternatives and defaults.

    Only the listing changes. The server still validates a call against the tool's own
    schema, so a null or a default sent anyway is accepted as before.
    """
    if isinstance(schema, list):
        return [compact_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key == "additionalProperties" and value is False:
            continue
        if key in ("properties", "$defs"):
            out[key] = {name: compact_schema(item) for name, item in value.items()}
        else:
            out[key] = value if key in ("enum", "default") else compact_schema(value)
    options = out.get("anyOf")
    if options and {"type": "null"} in options:
        options = [option for option in options if option != {"type": "null"}]
        if out.get("default", ...) is None:
            del out["default"]
        if len(options) == 1:
            del out["anyOf"]
            out = {**options[0], **out}
        else:
            out["anyOf"] = options
    return out


def listed_tool(tool: Tool, profile: Profile = REVIEWED) -> Tool:
    """`tool` as the profile lists it: a copy, since the full server shares the original."""
    parameters: dict[str, Any] = copy.deepcopy(tool.parameters)
    properties = parameters.setdefault("properties", {})
    description = tool.description or ""
    if tool.name == _WORKBOOK:
        for name in _WORKBOOK_RUNS:
            properties.pop(name, None)
        parameters["required"] = ["rows"]
    if tool.name != GUIDE_TOOL and not brief_exempt(tool.name):
        properties[DETAIL_ARGUMENT] = {
            "type": "string",
            "enum": ["brief", "full"],
            "default": "brief",
            "description": _DETAIL_TEXT,
        }
    if profile.compact:
        parameters = compact_schema(parameters)
        # Said once, in the instructions, and not 560 times.
        if DETAIL_ARGUMENT in properties:
            parameters["properties"][DETAIL_ARGUMENT] = {
                "type": "string",
                "enum": ["brief", "full"],
            }
        if properties.get("lang", {}).get("default") == "en":
            parameters["properties"]["lang"] = {"type": "string", "enum": ["en", "fr"]}
        description = _FULL_DESCRIPTIONS.get(tool.name) or without_unlisted(
            compact_description(description), profile=profile
        )
    else:
        description = edit_description(tool.name, description)
        if tool.name == "reproduce_code":
            properties["tool_name"] = {**properties["tool_name"], "enum": list(REPRODUCIBLE)}
    return tool.model_copy(
        update={"description": description, "parameters": parameters, "output_schema": None}
    )


GUIDE_TOOL = "read_tool_guide"


class ToolGuide(BaseModel):
    """What the short listing leaves out about one tool."""

    tool: str
    description: str
    parameters: dict[str, Any] = Field(description="The JSON schema of its arguments.")
    provenance: Provenance


def guide_tool(profile: Profile) -> Tool:
    """read_tool_guide: the whole description of one listed tool. It runs nothing."""

    async def read_tool_guide(tool_name: str) -> ToolGuide:
        """Read the whole description and argument schema of one tool in your list: formats,
        limits, caveats and examples. Use it before a tool you have not used, or after an
        argument error. It does not run the tool."""
        for entry in (read_catalogue() or {}).values():
            for item in entry["tools"]:
                if item["name"] == tool_name and tool_name in profile.listed:
                    text = _SEARCH_WORDS.split(item["description"])[0].strip()
                    return ToolGuide(
                        tool=tool_name,
                        description=_FULL_DESCRIPTIONS.get(tool_name)
                        or without_unlisted(" ".join(text.split()), profile=profile),
                        parameters={
                            **item["parameters"],
                            "properties": {
                                name: schema
                                for name, schema in item["parameters"]["properties"].items()
                                if tool_name != _WORKBOOK or name not in _WORKBOOK_RUNS
                            },
                        },
                        provenance=make_provenance(
                            source="maplestats-docs",
                            url="https://maplestats.danielstats.io/",
                            cached=False,
                            schema_name="chatgpt.ToolGuide",
                        ),
                    )
        raise NotFound(f"{tool_name[:100]!r} is not in your tool list. Fix: pass a listed name.")

    return Tool.from_function(
        read_tool_guide,
        title="Read tool guide",
        annotations=ToolAnnotations(
            title="Read tool guide",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )


class ListedToolsTransform(Transform):
    """Show, and resolve, only the listed tools; no prompts, and pages only with `docs`."""

    def __init__(self, profile: Profile = REVIEWED) -> None:
        super().__init__()
        self.profile = profile
        # A client lists the tools in every session, and the full list has 560 to rewrite.
        self._shown: dict[str, tuple[Tool, Tool]] = {}

    def _show(self, tool: Tool) -> Tool:
        known = self._shown.get(tool.name)
        if known is None or known[0] is not tool:
            known = self._shown[tool.name] = (tool, listed_tool(tool, self.profile))
        return known[1]

    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        by_name = {tool.name: tool for tool in tools}
        return [self._show(by_name[name]) for name in self.profile.tools if name in by_name]

    async def get_tool(
        self, name: str, call_next: GetToolNext, *, version: VersionSpec | None = None
    ) -> Tool | None:
        if name not in self.profile.listed:
            return None
        tool = await call_next(name, version=version)
        return None if tool is None else listed_tool(tool, self.profile)

    # docs:// pages and prompts describe the full server and its gateway tools.
    async def list_resources(self, resources: Any) -> Any:
        return resources if self.profile.docs else []

    async def get_resource(self, uri: str, call_next: Any, *, version: Any = None) -> Any:
        return await call_next(uri, version=version) if self.profile.docs else None

    async def list_resource_templates(self, templates: Any) -> Any:
        return templates if self.profile.docs else []

    async def get_resource_template(self, uri: str, call_next: Any, *, version: Any = None) -> Any:
        return await call_next(uri, version=version) if self.profile.docs else None

    async def list_prompts(self, prompts: Any) -> Any:
        return []

    async def get_prompt(self, name: str, call_next: Any, *, version: Any = None) -> None:
        return None


class ProfileTextMiddleware(Middleware):
    """Outermost: no result and no error sends the model to a tool it does not have."""

    def __init__(self, profile: Profile = REVIEWED) -> None:
        self.profile = profile

    async def on_call_tool(self, context: MiddlewareContext, call_next: CallNext) -> Any:
        try:
            result = await call_next(context)
        except Exception as exc:
            message = str(exc)
            # The name the call asked for may be echoed back.
            cleaned = without_unlisted(message, asked=context.message.name, profile=self.profile)
            if cleaned == message:
                raise
            raise ToolError(cleaned or "The call failed. Do not answer from memory.") from exc
        payload = getattr(result, "structured_content", None)
        if not isinstance(payload, dict):
            return result
        cleaned = clean_result(payload, profile=self.profile)
        return result if cleaned == payload else with_payload(result, cleaned)


class ProfileCallMiddleware(Middleware):
    """Brief results by default, and the tools that run another one held to the listed ones."""

    def __init__(self, profile: Profile = REVIEWED) -> None:
        self.allowed = profile.listed if profile.compact else frozenset(REPRODUCIBLE)

    async def on_call_tool(self, context: MiddlewareContext, call_next: CallNext) -> Any:
        message = context.message
        arguments = dict(getattr(message, "arguments", None) or {})
        if message.name == _WORKBOOK and any(arguments.get(name) for name in _WORKBOOK_RUNS):
            raise InvalidInput(
                "reproduce_workbook runs no other tool here. "
                "Fix: call the data tool first, then pass its rows as `rows`."
            )
        if message.name == "reproduce_code":
            wanted = arguments.get("tool_name")
            if wanted is not None and wanted not in self.allowed:
                raise InvalidInput(
                    "tool_name must be one of the data tools in your tool list. "
                    "Fix: pass the name of the tool whose result you want to reproduce."
                )
        updated = message.model_copy(update={"arguments": with_detail(arguments, None)})
        return await call_next(context.copy(message=updated))


def build_chatgpt_server(profile: Profile = REVIEWED) -> FastMCP:
    mcp = server.new_server(profile.name, profile.instructions)
    catalogue = read_catalogue() or {}
    for module_dir in module_dirs():
        entry = catalogue.get(module_dir.name)
        # Only the modules with a listed tool: the rest would be built to be hidden.
        if entry is not None and profile.listed.isdisjoint(t["name"] for t in entry["tools"]):
            continue
        server.add_module(mcp, module_dir, entry)
    if profile.compact:
        server.STATS.register_tools((GUIDE_TOOL,))
        mcp.add_tool(guide_tool(profile))
    if profile.docs:
        server.add_server_docs(mcp)
    mcp.add_middleware(ProfileTextMiddleware(profile))
    server.add_middleware(mcp, ProfileCallMiddleware(profile))
    mcp.add_transform(ListedToolsTransform(profile))
    return mcp
