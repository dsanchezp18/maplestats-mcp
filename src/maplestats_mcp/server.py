"""The FastMCP server instance: module auto-registration + tool search.

One provider per modules/* subdirectory, which collects every
@tool/@resource/@prompt-decorated function in the module's tools.py,
resources.py and prompts.py files, sub-API folders included
(modules/statcan/{wds,sdmx,rdaas}/). Folders starting with "_" are
skipped, so modules/_example/ (the template new sources copy) never
registers its demo tools live.

A module in tool_catalogue.json gets a LazyModuleProvider, which lists
its tools from the catalogue and imports its code on first use (see
catalogue.py); a module missing from it gets a ModuleProvider, which
imports it at startup.

Only public fastmcp APIs are used here, plus the provider hooks fastmcp
documents for overriding (`_list_tools`, `_get_tool` and their resource
and prompt counterparts); tests/test_fastmcp_api.py checks both, so a
fastmcp upgrade that moves one fails there by name.
"""

from __future__ import annotations

import base64
import difflib
import hashlib
import importlib
import inspect
import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError
from fastmcp.prompts.base import Prompt
from fastmcp.resources.base import Resource
from fastmcp.resources.template import ResourceTemplate
from fastmcp.server.context import Context
from fastmcp.server.middleware import Middleware
from fastmcp.server.providers.local_provider import LocalProvider
from fastmcp.server.transforms import GetToolNext
from fastmcp.server.transforms.search import (
    BM25SearchTransform,
    SearchResultSerializer,
    serialize_tools_for_output_json,
)
from fastmcp.tools import Tool
from fastmcp.tools.base import ToolResult
from fastmcp.utilities.components import FastMCPComponent
from fastmcp.utilities.versions import VersionSpec
from mcp.types import Icon, ToolAnnotations

from maplestats_mcp import __version__, config, gis_profile
from maplestats_mcp.catalogue import (
    EXTRA_FILES,
    MODULES_ROOT,
    PROFILE_SWITCHES,
    TOOL_FILES,
    TOOL_SWITCHES,
    CatalogueTool,
    component_files,
    import_components,
    module_dirs,
    module_hidden,
    read_catalogue,
    tool_enabled,
)
from maplestats_mcp.shared import path_health, search, semantic
from maplestats_mcp.shared.argument_aliases import apply_aliases
from maplestats_mcp.shared.argument_forms import ArgumentFormMiddleware
from maplestats_mcp.shared.breaker import render_status
from maplestats_mcp.shared.dereference import CachedDereferenceMiddleware
from maplestats_mcp.shared.duck_worker import clean_error
from maplestats_mcp.shared.error_hints import ErrorHintMiddleware
from maplestats_mcp.shared.errors import InvalidInput, ModuleUnavailable
from maplestats_mcp.shared.i18n import call_lang, pick
from maplestats_mcp.shared.private_logs import configure_private_logs
from maplestats_mcp.shared.response_budget import (
    ResponseBudgetMiddleware,
    add_caveats,
    with_detail,
)
from maplestats_mcp.shared.timeouts import ToolTimeoutMiddleware
from maplestats_mcp.shared.usage import STATS, UsageMiddleware, normalized_tool_name
from maplestats_mcp.shared.validation import (
    CallLanguageMiddleware,
    InvalidArguments,
    ValidationErrorMiddleware,
)

# Data tools read public sources. The workbook export can save a local file;
# its own annotations and the call_tool wrapper describe that exception. Modules in
# _LOCAL_MODULES compute from bundled metadata without calling a source,
# so they are not open-world.
_LOCAL_MODULES = frozenset({"planner"})

_logger = logging.getLogger("maplestats_mcp.server")

# Listed directly, so search_tools never returns or indexes them.
SEARCH_ALWAYS_VISIBLE = ("search_tools", "plan_query")


def _read_only_annotations(open_world: bool) -> ToolAnnotations:
    return ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=open_world,
    )


def _export_annotations() -> ToolAnnotations:
    local_exports = config.local_exports_enabled()
    return ToolAnnotations(
        read_only_hint=not local_exports,
        destructive_hint=local_exports,
        idempotent_hint=not local_exports,
        open_world_hint=True,
    )


def _prepare(component: FastMCPComponent, annotations: ToolAnnotations) -> None:
    """Server-wide tool settings, the same for a catalogue entry and its real tool."""
    if not isinstance(component, Tool):
        return
    STATS.register_tools((component.name,))
    if component.name == "reproduce_workbook":
        component.annotations = _export_annotations()
    elif component.annotations is None:
        component.annotations = annotations
    # Directories such as Claude's require a human-readable title, and Claude's
    # reads it from annotations.title, not the tool's own title field.
    if component.title is None:
        component.title = component.name.replace("_", " ").capitalize()
    _title_annotations(component)


def _title_annotations(tool: Tool) -> None:
    """Copy the tool's title into its annotations (a copy: modules share one object)."""
    if tool.annotations is not None and tool.annotations.title is None:
        tool.annotations = tool.annotations.model_copy(update={"title": tool.title})


def _module_annotations(root: Path) -> ToolAnnotations:
    return _read_only_annotations(root.name not in _LOCAL_MODULES)


def _without_hidden_pointer(tool: Tool) -> Tool:
    """`tool`, or a copy whose description no longer points at a tool MAPLE_GIS=0 hides.

    A copy, never an edit: the module's own tool object is shared by every server built
    in the process, and the default profile must keep reading the whole description.
    """
    cuts = gis_profile.TOOL_DESCRIPTION_CUTS.get(tool.name)
    if not cuts or not tool.description:
        return tool
    description = gis_profile.cut_text(tool.description, cuts)
    return (
        tool
        if description == tool.description
        else tool.model_copy(update={"description": description})
    )


def _register(
    provider: LocalProvider, component: FastMCPComponent, annotations: ToolAnnotations
) -> None:
    if isinstance(component, Tool):
        component = _without_hidden_pointer(component)
    _prepare(component, annotations)
    if isinstance(component, Tool):
        provider.add_tool(component)
    elif isinstance(component, ResourceTemplate):
        provider.add_template(component)
    elif isinstance(component, Resource):
        provider.add_resource(component)
    elif isinstance(component, Prompt):
        provider.add_prompt(component)


class ModuleProvider(LocalProvider):
    """A module's tools.py, resources.py and prompts.py, imported at startup.

    LazyModuleProvider is the default whenever the catalogue lists the module.
    This used to be a FileSystemProvider with its private loader replaced; it
    needs nothing of that class but the import, which catalogue.py does.
    """

    def __init__(self, root: Path) -> None:
        super().__init__(on_duplicate="replace")
        # Resolved, as FileSystemProvider did: the import names modules relative to it.
        self._root = Path(root).resolve()
        annotations = _module_annotations(self._root)
        for component in import_components(self._root, component_files(self._root)):
            # The same switches the lazy listing honours, so the two stay equal.
            if isinstance(component, Tool) and not tool_enabled(component.name):
                continue
            _register(self, component, annotations)

    def __repr__(self) -> str:
        return f"ModuleProvider(root={self._root!r})"


# Why each tool of a module that failed to import cannot run, by tool name: fastmcp
# logs a provider's error and answers as if the tool did not exist, which reached
# the caller as "Unknown tool: 'call_tool'" (a missing pypdf, locally, 2026-11-10).
_LOAD_ERRORS: dict[str, str] = {}


class LazyModuleProvider(LocalProvider):
    """A module whose tools are listed from the catalogue and imported on first use.

    Only the provider hooks FastMCP documents for overriding are replaced
    (`_list_tools`, `_get_tool` and their resource and prompt
    counterparts), the same ones FileSystemProvider overrides for its
    reload mode. Listing and search read catalogue entries; a call resolves
    its tool through `_get_tool`, which imports the module's tools.py files
    the first time. resources.py and prompts.py are imported apart, on the
    first resource or prompt request, so listing resources does not import
    every module's tools.
    """

    def __init__(self, root: Path, entry: dict[str, Any]) -> None:
        super().__init__(on_duplicate="replace")
        self._root = root
        self._annotations = _module_annotations(root)
        files = [root / name for name in entry["files"]]
        self._tool_files = [path for path in files if path.name in TOOL_FILES]
        self._extra_files = [path for path in files if path.name in EXTRA_FILES]
        self._tools_loaded = False
        self._extras_loaded = not self._extra_files
        # Why an import failed, once it has; later requests fail at once with it.
        self._tools_error: str | None = None
        self._extras_error: str | None = None
        self._listed: list[Tool] = []
        for item in entry["tools"]:
            if not tool_enabled(item["name"]):
                continue
            listed = _without_hidden_pointer(CatalogueTool.model_validate(item))
            _prepare(listed, self._annotations)
            self._listed.append(listed)
        self._names = frozenset(tool.name for tool in self._listed)

    def _import(self, files: list[Path]) -> None:
        for component in import_components(self._root, files):
            _register(self, component, self._annotations)

    def _failed(self, exc: Exception, part: str) -> str:
        """Log a failed import in full and return the path-free reason callers see."""
        _logger.error("the %s module's %s failed to import", self._root.name, part, exc_info=exc)
        # The raw text names files on the server ("cannot import name 'x' from 'y'
        # (/app/src/...)"); the log keeps it, the caller gets the type and no paths.
        detail = clean_error(f"{type(exc).__name__}: {exc}")
        return f"the {self._root.name} module failed to load ({detail})"

    def _load_tools(self) -> None:
        # Synchronous on purpose: no other request runs between the check and
        # the flag, so two first calls cannot import the module twice.
        if self._tools_error is not None:
            # Remembered, never retried: an import fails the same way until the
            # deployment is fixed and restarted, and each retry would re-run the
            # whole synchronous import on the event loop before failing again.
            raise ModuleUnavailable(self._tools_error)
        if not self._tools_loaded:
            try:
                self._import(self._tool_files)
            except Exception as exc:
                self._tools_error = self._failed(exc, "tools")
                _LOAD_ERRORS.update(dict.fromkeys(self._names, self._tools_error))
                raise ModuleUnavailable(self._tools_error) from exc
            self._tools_loaded = True

    def _load_extras(self) -> None:
        # Remembered and never retried, as in _load_tools.
        if self._extras_error is not None:
            raise ModuleUnavailable(self._extras_error)
        if not self._extras_loaded:
            try:
                self._import(self._extra_files)
            except Exception as exc:
                self._extras_error = self._failed(exc, "resources or prompts")
                # A tool whose module is already broken keeps the first reason.
                for name in self._names:
                    _LOAD_ERRORS.setdefault(name, self._extras_error)
                raise ModuleUnavailable(self._extras_error) from exc
            self._extras_loaded = True

    def load(self) -> None:
        """Import the module's tools, resources and prompts now (see `preload`)."""
        self._load_tools()
        self._load_extras()

    @property
    def loaded(self) -> bool:
        return self._tools_loaded and self._extras_loaded

    async def _list_tools(self) -> Sequence[Tool]:
        return list(self._listed)

    async def _get_tool(self, name: str, version: VersionSpec | None = None) -> Tool | None:
        # Every provider is asked for every name, so only this module's own
        # names may import it.
        if name not in self._names:
            return None
        self._load_tools()
        return await super()._get_tool(name, version)

    async def _list_resources(self) -> Sequence[Resource]:
        self._load_extras()
        return await super()._list_resources()

    async def _get_resource(self, uri: str, version: VersionSpec | None = None) -> Resource | None:
        self._load_extras()
        return await super()._get_resource(uri, version)

    async def _list_resource_templates(self) -> Sequence[ResourceTemplate]:
        self._load_extras()
        return await super()._list_resource_templates()

    async def _get_resource_template(
        self, uri: str, version: VersionSpec | None = None
    ) -> ResourceTemplate | None:
        self._load_extras()
        return await super()._get_resource_template(uri, version)

    async def _list_prompts(self) -> Sequence[Prompt]:
        self._load_extras()
        return await super()._list_prompts()

    async def _get_prompt(self, name: str, version: VersionSpec | None = None) -> Prompt | None:
        self._load_extras()
        return await super()._get_prompt(name, version)

    async def get_tasks(self) -> Sequence[FastMCPComponent]:
        # The server asks for task components when it starts serving; the
        # catalogue builder refuses task components, so there are none, and
        # answering from the default would import every module.
        return []

    def __repr__(self) -> str:
        return f"LazyModuleProvider(root={self._root!r})"


class AnnotatedBM25SearchTransform(BM25SearchTransform):
    """search_tools and call_tool, built here from public fastmcp APIs only.

    Until 2026-10 this overrode BM25SearchTransform's private `_search`,
    `_make_search_tool` and `_make_call_tool`, which capped fastmcp below 4.2.
    It now overrides only the public Transform hooks (`transform_tools`,
    `get_tool`) and reads the catalogue through CatalogTransform's public
    `get_tool_catalog`; nothing of BM25SearchTransform runs. It stays a
    subclass so `isinstance(t, BM25SearchTransform)` still finds it
    (scripts/build_site.py does), and keeps the attributes that script reads
    (`_index.k1`, `_index.b`, `_max_results`, `_always_visible`) as its own.

    The ranking is fastmcp's BM25 with shared/search.py's tokenizer, rebuilt
    on a catalogue change the same way, with two additions measured in
    tests/discovery_benchmark/phase2.md: exact identifiers (a tool name, a
    StatCan table or vector number) lift the tools that take them, and
    MAPLE_SEARCH=hybrid fuses BM25 with the optional semantic index. The
    synthetic tools' schemas and search_tools' output keep fastmcp's format.
    """

    def __init__(
        self,
        *,
        max_results: int = 5,
        always_visible: list[str] | None = None,
        search_tool_name: str = "search_tools",
        call_tool_name: str = "call_tool",
        search_result_serializer: SearchResultSerializer | None = None,
        full_result_serializer: SearchResultSerializer | None = None,
        mode: str | None = None,
    ) -> None:
        # The base's own settings are never read; ours are set below.
        super().__init__()
        self._max_results = max_results
        self._always_visible = set(always_visible or [])
        self._search_tool_name = search_tool_name
        self._call_tool_name = call_tool_name
        self._serializer: SearchResultSerializer = (
            search_result_serializer or serialize_tools_for_output_json
        )
        # search_tools(detail="full"): every description and input schema.
        self._full_serializer: SearchResultSerializer = (
            full_result_serializer or search_result_serializer or serialize_tools_for_output_json
        )
        self._index = search.ScoredBM25Index()
        self._indexed: list[Tool] = []
        self._last_hash = ""
        self._mode = mode or semantic.search_mode()
        self._semantic: semantic.SemanticIndex | None = None
        self._semantic_tried = False
        self._semantic_rows: list[int | None] = []

    # The two Transform hooks fastmcp calls: list the pinned and synthetic
    # tools, and resolve the synthetic names (every other name goes on).

    async def transform_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        pinned = [t for t in tools if t.name in self._always_visible]
        return [*pinned, self._make_search_tool(), self._make_call_tool()]

    async def get_tool(
        self, name: str, call_next: GetToolNext, *, version: VersionSpec | None = None
    ) -> Tool | None:
        if name == self._search_tool_name:
            return self._make_search_tool()
        if name == self._call_tool_name:
            return self._make_call_tool()
        return await call_next(name, version=version)

    async def searchable_tools(self, ctx: Context) -> list[Tool]:
        """The catalogue search_tools ranks: every tool the caller may see, less the pinned."""
        tools = await self.get_tool_catalog(ctx)
        return [t for t in tools if t.name not in self._always_visible]

    def _load_semantic(self) -> None:
        # Loaded on the first search, not at startup: the model costs about two
        # seconds and 220 MB, which a bm25 server, or one never searched, never pays.
        self._semantic_tried = True
        try:
            self._semantic = semantic.SemanticIndex.load(semantic.index_dir())
        except (semantic.SemanticUnavailable, OSError, ValueError, KeyError) as exc:
            _logger.warning("MAPLE_SEARCH=hybrid, but searching by BM25 only: %s", exc)

    async def _search(self, tools: Sequence[Tool], query: str) -> Sequence[Tool]:
        texts = [search.searchable_text(t) for t in tools]
        current_hash = hashlib.sha256(json.dumps(sorted(texts)).encode()).hexdigest()
        if current_hash != self._last_hash:
            index = search.ScoredBM25Index(self._index.k1, self._index.b)
            index.build(texts)
            self._index, self._indexed, self._last_hash = index, list(tools), current_hash
            self._semantic_rows = []
        scores = self._index.scores(query)
        boosts = search.identifier_boosts(query, self._indexed)
        # An embedding does not read identifiers (phase2.md: alone, it finds the
        # vector tools for one vector query in four), so a query that names a
        # tool, table or vector is ranked by BM25 and the boosts, as in bm25 mode.
        if self._mode == "hybrid" and not boosts:
            if not self._semantic_tried:
                self._load_semantic()
            if self._semantic is not None:
                if not self._semantic_rows:
                    self._semantic_rows = self._semantic.rows(
                        [(t.name, t.description or "") for t in self._indexed]
                    )
                    stale = self._semantic_rows.count(None)
                    if stale:
                        _logger.warning(
                            "semantic index lacks %d of %d tools (new or changed since the "
                            "build); they are ranked by BM25 only",
                            stale,
                            len(self._indexed),
                        )
                ranking = self._semantic.ranking(query, self._semantic_rows, semantic.FUSION_DEPTH)
                scores = semantic.fuse(scores, ranking)
        scores = search.apply_boosts(scores, boosts)
        # A tool for another province, city or country than the query names ranks lower.
        scores = search.apply_place_factors(
            scores, search.place_factors(query, [t.name for t in self._indexed])
        )
        # The catalog is deduplicated by name; resolve the current version's schema.
        by_name = {t.name: t for t in tools}
        top = [
            by_name[self._indexed[i].name] for i in search.top_indices(scores, self._max_results)
        ]
        # StatCan's bot check met a path lately (shared/path_health.py): the same tools, the
        # ones that cannot answer behind the ones that can (search_tools marks them and names
        # the working route), so the set and the number of results are what they were.
        challenged = path_health.challenged_now()
        if not challenged:
            return top
        stuck = [t for t in top if path_health.dependency_blocking(t.name, challenged)]
        return [*(t for t in top if t not in stuck), *stuck]

    def _make_search_tool(self) -> Tool:
        transform = self

        # The parameter and return annotations are fastmcp's, so the input and
        # output schemas clients already know stay the same.
        async def search_tools(
            query: Annotated[
                str,
                "What you need, in plain English or French, e.g. 'Calgary rent "
                "index' or 'taux de chômage Québec'. Topic words work better "
                "than tool names.",
            ],
            detail: Annotated[
                Literal["brief", "full"] | None,
                "'brief' (the default): each tool's name, one-line description and "
                "argument signature. 'full': the whole description and input schema.",
            ] = None,
            ctx: Context = None,  # type: ignore[assignment]  # fastmcp injects it
        ) -> str | list[dict[str, Any]]:
            # A query is a few words; a long one is cut rather than scored in full.
            query = query[:_MAX_QUERY_CHARS]
            results = await transform._search(await transform.searchable_tools(ctx), query)
            if not results:
                # An empty list reached the client as no content at all (live 2026-11-03),
                # which a client reading the first block, and the model, could not use.
                return (
                    "No tools matched. Try topic words (for example 'rent Calgary' or "
                    "'taux de chômage Québec') rather than tool names, or call plan_query "
                    "with the question."
                )
            serializer = transform._full_serializer if detail == "full" else transform._serializer
            rendered = serializer(results)
            rendered = await rendered if inspect.isawaitable(rendered) else rendered
            return path_health.mark_results(rendered, path_health.challenged_now())

        tool = Tool.from_function(
            fn=search_tools,
            name=self._search_tool_name,
            title="Search Canadian data tools",
            description=_SEARCH_TOOLS_DESCRIPTION,
            annotations=_read_only_annotations(open_world=False),
        )
        _title_annotations(tool)
        return tool

    def _make_call_tool(self) -> Tool:
        transform = self

        async def call_tool(
            name: Annotated[
                str,
                "Exact tool name as returned by search_tools or plan_query, "
                "e.g. 'boc_get_observations'.",
            ],
            arguments: Annotated[
                dict[str, Any] | None,
                "Object matching that tool's arguments from search_tools. "
                "Omit or pass {} for a tool with no required parameters.",
            ] = None,
            detail: Annotated[
                Literal["brief", "full"] | None,
                "'brief' (the default): values, units, citation, caveats and limits, long "
                "row lists as CSV. 'full': every field and the full provenance.",
            ] = None,
            ctx: Context = None,  # type: ignore[assignment]  # fastmcp injects it
        ) -> ToolResult:
            if name in {transform._call_tool_name, transform._search_tool_name}:
                raise InvalidInput(
                    pick(
                        call_lang(),
                        f"'{name}' is called directly, not through call_tool; pass the name of a "
                        "data tool that search_tools returned.",
                        f"'{name}' s'appelle directement, et non par call_tool ; passez le nom "
                        "d'un outil de données renvoyé par search_tools.",
                    )
                )
            # As fastmcp's proxy does: the name comes from the model, so it may
            # reach only what the model could have found through search_tools.
            tools = {t.name: t for t in await transform.get_tool_catalog(ctx)}
            catalog = list(tools)
            if name not in catalog:
                resolved = _resolve_tool_name(name, catalog)
                if resolved is not None:
                    return await _call_with_schema(ctx, tools[resolved], arguments, detail)
                # A name MAPLE_GIS has hidden is an unknown name, as for any other caller;
                # the other switches are limits, and say so. Looked up as _resolve_tool_name
                # reads the name: "maplestats.wds_query_series" is that tool, switched off.
                switched = normalized_tool_name(name) if len(name) <= 200 else name
                switch = TOOL_SWITCHES.get(switched)
                if switch is not None and not switch() and switched not in PROFILE_SWITCHES:
                    raise InvalidInput(_switched_off(switched))
                # A name is echoed back, so a 100,000-character one is cut (live 2026-11-03).
                shown = name if len(name) <= 100 else name[:100] + "..."
                close = _close_tool_names(name, catalog)
                hint = f" Did you mean {', '.join(close)}?" if close else ""
                hint_fr = f" Vouliez-vous dire {', '.join(close)} ?" if close else ""
                raise NotFoundError(
                    pick(
                        call_lang(),
                        f"Unknown tool: {shown!r}.{hint}",
                        f"Outil inconnu : {shown!r}.{hint_fr}",
                    )
                )
            return await _call_with_schema(ctx, tools[name], arguments, detail)

        tool = Tool.from_function(
            fn=call_tool,
            name=self._call_tool_name,
            title="Run a Canadian data tool",
            description=_CALL_TOOL_DESCRIPTION,
            annotations=_export_annotations(),
        )
        _title_annotations(tool)
        return tool


# The tool that reads the same source without SQL, by the prefix of a switched-off one.
_WITHOUT_SQL = {
    "eurostat_": ("Eurostat", "eurostat_get_data"),
    "oecd_": ("OECD", "oecd_get_data"),
}


def _switched_off(name: str) -> str:
    """What to do about a tool this server has switched off, in the call's language."""
    source, instead = next(
        (found for prefix, found in _WITHOUT_SQL.items() if name.startswith(prefix)),
        ("StatCan", "wds_get_data_from_vectors or wds_get_full_table_download"),
    )
    source_fr = {"OECD": "de l'OCDE", "StatCan": "de Statistique Canada"}.get(source, f"d'{source}")
    return pick(
        call_lang(),
        f"{name} is switched off on this server (it runs code or files the hosted server does "
        f"not allow). Fix: for {source} series use {instead} instead.",
        f"{name} est désactivé sur ce serveur (il exécute du code ou des fichiers que le serveur "
        f"hébergé n'autorise pas). Solution : pour les séries {source_fr}, utilisez plutôt "
        f"{instead.replace(' or ', ' ou ')}.",
    )


async def _call_with_schema(
    ctx: Context, tool: Tool, arguments: dict[str, Any] | None, detail: str | None
) -> ToolResult:
    """Run `tool` through the server; on invalid arguments, say its full input schema.

    search_tools answers with a one-line signature per tool (long enums cut to a
    count), so a call can miss a value it did not show. The schema in the error
    lets the next call be right without another search.

    Before that, a few argument names models commonly guess for this tool are read
    as the real ones (shared/argument_aliases.py), and the result says so in its
    provenance caveats.
    """
    arguments, mapped = apply_aliases(tool.name, tool.parameters.get("properties", {}), arguments)
    try:
        result = await ctx.fastmcp.call_tool(tool.name, with_detail(arguments, detail))
    except InvalidArguments as exc:
        message = str(exc)
    except NotFoundError:
        if tool.name not in _LOAD_ERRORS:
            raise
        # `from None`: the "Unknown tool" error is not this one's cause.
        reason = _LOAD_ERRORS[tool.name]
        raise ModuleUnavailable(
            pick(
                call_lang(),
                f"{tool.name} cannot run on this server: {reason}. Fix: this is "
                "a fault of the server, not of the arguments; use another tool for the same data "
                "(search_tools), or say the server needs fixing. Do not answer from memory.",
                f"{tool.name} ne peut pas fonctionner sur ce serveur : {reason}. Solution : c'est "
                "un défaut du serveur, et non des arguments ; utilisez un autre outil pour les "
                "mêmes données (search_tools), ou dites que le serveur doit être réparé. Ne "
                "répondez pas de mémoire.",
            )
        ) from None
    else:
        lang = str((arguments or {}).get("lang", "en"))
        return add_caveats(result, [m.note(lang) for m in mapped])
    schema = search.serialize_tools_compact([tool])[0].get("inputSchema") or {}
    lang = str((arguments or {}).get("lang", "en"))
    label = (
        f"Schéma d'entrée complet de {tool.name} : "
        if lang == "fr"
        else f"Full input schema of {tool.name}: "
    )
    text = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
    # Raised outside the except block, so the new error has no __context__: the
    # validation middleware around call_tool would find the pydantic error there and
    # write its own message again, without the schema.
    raise InvalidArguments(f"{message} {label}{text}")


def _resolve_tool_name(name: str, catalog: list[str]) -> str | None:
    """The catalogue name `name` spells with only a namespace, case or separator changed.

    Some clients prefix a server's tools ("maplestats.wds_get_data_from_vectors") or
    change their case; the live /stats showed an unknown-name call on 2026-11-06.
    Only an exact match after normalizing runs; a misspelling is suggested instead,
    never run, since a near name can be a different tool.
    """
    if len(name) > 200:
        return None
    wanted = normalized_tool_name(name)
    return next((tool for tool in catalog if tool == wanted), None)


def _close_tool_names(name: str, catalog: list[str]) -> list[str]:
    """Up to five catalogue names to suggest for an unknown one, the same source first.

    A guessed name usually keeps the source's prefix and gets the rest wrong
    ("wds_get_table_data", "statcan_indicators_latest"). Spelling alone offered the
    first a CMHC tool and the second nothing, so the names sharing the prefix and the
    most words come before the names that are only spelled alike.
    """
    if len(name) > 200:
        return []
    wanted = normalized_tool_name(name)
    source, *words = wanted.split("_")

    def rank(tool: str) -> tuple[int, float]:
        shared = len(set(words) & set(tool.split("_")[1:]))
        return shared, difflib.SequenceMatcher(None, wanted, tool).ratio()

    same = [t for t in catalog if t.split("_")[0] == source and rank(t)[0]]
    spelled = difflib.get_close_matches(wanted, catalog, n=3, cutoff=0.8)
    near = [t for t in spelled if t.split("_")[0] == source]
    same = sorted(same, key=rank, reverse=True)[:4]
    return list(dict.fromkeys([*near, *same, *spelled]))[:5]


async def searchable_tools(server: FastMCP) -> list[Tool]:
    """Every tool `server`'s search_tools ranks, read the way search_tools reads them."""
    transform = next(t for t in server.transforms if isinstance(t, AnnotatedBM25SearchTransform))
    async with Context(fastmcp=server) as ctx:
        return await transform.searchable_tools(ctx)


# Glama and similar registries grade these two synthetic tools on their
# descriptions alone; FastMCP's defaults say what they do but not when to
# pick each one, or what happens on a bad name.
# search_tools reads at most this much of a query (a 200,000-character one was scored in
# full, live 2026-11-03).
_MAX_QUERY_CHARS = 500

_SEARCH_TOOLS_DESCRIPTION = """\
Search Canadian official data: Statistics Canada, Bank of Canada, CMHC,
provincial statistics agencies, federal departments and city portals.

Use for: any question needing a Canadian figure (jobs, prices, rents,
GDP, population, trade, interest rates, a province or city); these
tools return the official values with citations. Finds the tool for one
specific need by plain-language search (a StatCan table, a Bank of
Canada series, a city's open data). Then fetch the values with
call_tool: a table number alone is not an answer. Returns up to five
tools, best match first, each with its name, a one-line description and its
arguments as one line ({name: type, optional?: type}; a long list of
accepted values is cut to its first values and a count), plus
annotations for a tool that is not read-only. detail="full" returns each
tool's whole description and input schema; a call_tool with invalid
arguments also returns that tool's full input schema. These tools are not
in your tool list: run one with call_tool(name, arguments); calling it by
its own name fails. Read-only; it searches this server's catalogue only
and calls no external API.
Use plan_query instead when a question may span several sources or you
do not know where to start; use call_tool to run a tool once you have
its name. Queries in English or French both work. An empty result
means no tool matched: rephrase with topic words (e.g. 'housing
starts' rather than 'CMHC table').
"""

_CALL_TOOL_DESCRIPTION = """\
Run one Canadian data tool (Statistics Canada, Bank of Canada, CMHC,
provincial and city sources) found through search_tools or plan_query.

Use for: executing a tool by exact name with arguments that match the
arguments search_tools returned for it. Data tools read public sources
(StatCan, Bank of Canada, open-data portals). reproduce_workbook can save
an Excel file on a local stdio server; hosted exports return base64. Returns that
tool's result. `detail` is "brief" by default: values, periods, units and
scale, members, the citation, status flags, caveats and limits, with a
list of six or more rows written as CSV text ({"format": "csv", "csv": ...}),
and provenance cut to source, URL, licence and caveats. Pass
detail="full" for every field and the full provenance block (query time,
freshness, schema), with rows as JSON objects.
Errors come back as MCP tool errors, not as data: an unknown or
misspelled name raises 'Unknown tool' (search again for the exact
name), invalid arguments raise a validation error naming the field
and giving the tool's full input schema, and upstream outages or empty matches raise a typed error explaining
what to change. search_tools, call_tool and plan_query cannot be called
through it; call them directly. Tool calls are subject to the server's
timeout (MAPLE_TOOL_TIMEOUT_SECONDS, default 120).
"""


# Sent to every client on initialize, so it stays a short routing index
# (it used to be ~32 KB of per-source detail, re-read by the model on
# every session and repeatedly out of date). Per-source quirks live in
# each module's tool docstrings, its MODULE_DESCRIPTION (surfaced by
# docs://catalogue, which is generated and cannot drift), and its
# docs:// resources.
SERVER_INSTRUCTIONS = """
MapleStats MCP -- one server for Canadian open data. Use it for any
Canadian figure: it returns official values with citations. Fetch the
values here too: a table number found here is not an answer. For the
latest figure, ask for the latest periods (latest_n,
recent, last_n_observations), not a date range you choose: your sense
of today's date may be out of date.

How to use it: for a question that may need several sources, call
plan_query first; it returns the tools to call across agencies, in order,
with caveats on combining them. To find one tool, call search_tools with a
plain-language query (English or French), then run it with call_tool
(name, arguments): the tools search_tools and plan_query name are not in
your tool list, so calling one by its own name fails.
Results are brief by default: values, units, the citation, caveats and
limits, with six or more rows as CSV text. Pass detail='full' to call_tool
for every field and the full provenance.
For a French question, pass lang='fr' to plan_query and every tool.
For a handful of series use the vector tools (every observation inline);
for averages, sums or rankings over a few series, wds_query_series (where the
server offers it; off over HTTP by default) runs SQL server-side, as
eurostat_query_dataset and oecd_query_dataset do over those sources. For hundreds of
series, batch the vector or coordinate tools (up to 300 per call). For a whole
StatCan table, wds_get_full_table_download gives the file link and a Python
script that rebuilds the same CSV through WDS, for networks where StatCan's
captcha blocks the file; reproduce_code's scripts try the file first. Offer a
script and run it only if the user agrees.
Cite every figure you report: a StatCan series carries context.citation
(table, vector, release date) to quote with each value's reference period;
other results name their source in provenance. Keep StatCan quality flags
(use with caution, too unreliable) with the value, and pass on the licence
when the user will reuse the data.
For a monthly StatCan headline (jobs, trade, permits, sales), report the
seasonally adjusted series unless the question asks otherwise, and say which.
After fetching data, offer reproduce_code (R, Python, Stata, Julia, SAS, Excel
Power Query that re-fetch the same data) and reproduce_workbook (the rows as
an Excel workbook). docs://catalogue describes every module in one bilingual line.
check_answer re-reads the StatCan and Bank of Canada figures an answer
cites and returns only the problems, each with a fix.
For ratios, rankings across places, compound annual growth or counts of
changes (rate moves) across StatCan and Bank of Canada series, use calc_
(the formula and citations come back); do not do that arithmetic yourself.
Inflation for renters, owners or the user's own spending: cpi_ (an estimate).
Not published? Say so, give the closest published figure labelled, then public
microdata (statcan_pumf_, own estimate), else a custom tabulation, RTRA or an
RDC (approval or fee; MapleStats cannot run them).
MapleStats returns official data for information only: when an answer touches
investing, tax, legal or financial decisions, say it is not advice.

Sources, by tool-name prefix:
- Statistics Canada: wds_ (tables/cubes, vectors, revision history), sdmx_
  (filtered series), sdmx_space_ (extra SDMX spaces: CCEI energy with ECCC
  emissions and NRCan indicators; the shared space: interprovincial trade,
  rural, education (PCEIP), Quality of Life), rdaas_ (classifications and
  concordances, e.g. NAICS), statcan_census_profile_ (2021),
  statcan_census_profile_archive_ (2001-2016 bulk links),
  statcan_geosuite_ (census geography tables 1996-2021, re-hosted),
  statcan_daily_ (The Daily, release calendar), statcan_check_access (which
  StatCan services answer scripts now), statcan_indicators_
  (latest headline figures with growth rates),
  statcan_delta_ (daily bulk-update files, vintage tables),
  statcan_reference_ (guides, methods, analysis), statcan_concepts_
  (official definitions of variables and classifications), statcan_surveys_
  (survey directory, IMDB metadata, RDC/RTRA holdings), statcan_geo_
  (census boundaries; spatial layers: deprivation, housing need, roads),
  statcan_sdg_ (SDG hub), statcan_pumf_ (public use microdata: find,
  codebooks, weighted tables), statcan_lode_ (open databases:
  healthcare, schools, buildings, addresses, proximity), cimt_ (trade by
  HS commodity, partner, province, monthly from 1988).
  Since November 2026 StatCan answers some automated requests (SDMX, CIMT
  trade, catalogue and search pages, possibly full-table files) with a
  captcha only a person in a browser can pass. An error or note naming it
  is StatCan's block, not a MapleStats outage: tell the user so, and use
  the route it names; wds_ still answers.
- Provincial and territorial statistics agencies: bc_stats_ (BC Stats
  Excel tables), isq_ (Institut de la statistique du Quebec), nl_stats_
  (NL Statistics Agency workbooks), yukon_stats_ (Yukon Bureau of
  Statistics tables), nwt_stats_ (NWT Bureau of Statistics workbooks),
  ab_economic_ (Alberta Economic Dashboard), ab_opendata_ (Open Alberta
  Excel and CSV files; Alberta Activity Index, population projections,
  budget fiscal plan and economic outlook tables), mb_stats_ (Manitoba
  Bureau of Statistics indicators and tables), sk_stats_ (Saskatchewan
  Bureau of Statistics Excel tables and reports), on_finance_ (Ontario
  Ministry of Finance population projections).
- Borealis (Canadian Dataverse): borealis_ (Beyond 20/20 tables from
  university libraries; ODESI DDI metadata, public files only).
- Bank of Canada Valet: boc_ (also business and consumer survey results,
  Monetary Policy Report and staff projections). CMHC housing: cmhc_ (HMIP
  tables), cmhc_dt_ (Excel data tables). CREA MLS Home Price Index: crea_ (links, terms and
  attribution only, no values). ECCC weather, climate, hydrometric: eccc_;
  gridded climate projections (CMIP6/CMIP5, SSP/RCP): eccc_coverages_;
  Data Catalogue files (browse, search, read CSV/Excel; NPRI and GHGRP
  facility lookups): eccc_datamart_.
- World Bank WDI, Canada and G7/OECD peers: worldbank_. BIS (policy rates,
  debt service ratios, credit, house prices, banking and payment
  statistics), Canada and peers: bis_. OECD Data Explorer (Economic Outlook
  projections, productivity, unit labour costs, PPPs, tax revenue, house
  prices, leading indicators), Canada and peers: oecd_.
  Eurostat (EU, euro area, member states): eurostat_. ILOSTAT (ILO labour
  statistics: unemployment, participation, hours, earnings), Canada and
  peers: ilo_. Australian Bureau of Statistics (inflation, labour force, GDP,
  wages): abs_. UK Office for National Statistics (inflation, GDP, labour
  market): ons_. US Federal Reserve Board releases (fed funds, Treasury
  yields, USD/CAD, industrial production): fed_. European Central Bank (key
  rates, euro exchange rates incl. EUR/CAD, HICP, money and credit): ecb_.
  International Monetary Fund (consumer prices, exchange rates, balance of payments,
  WEO; the IMF's figures, never StatCan's): imf_. WHO Global Health
  Observatory (life expectancy, mortality, risk factors; WHO's own
  non-commercial terms), Canada and peers: who_. US Federal Register (US
  proclamations, orders and notices on tariffs and trade; documents, not
  duty rates): us_register_.
- Company identifiers (LEI) with parents and subsidiaries: gleif_.
- ISED: ised_corporations_, ised_spectrum_, ised_cipo_ (trademarks),
  ised_ip_horizons_ (patents, bulk IP files), ised_clean_growth_.
- Federal agencies: finance_frt_ (Fiscal Reference Tables: federal and
  provincial revenue, spending, deficits, debt), finance_fiscal_monitor_
  (monthly federal results), competition_bureau_ (merger reviews), fcac_
  (credit card and bank account comparisons), pbo_ (Parliamentary Budget
  Officer publications and tables), pmprb_ (patented medicine prices),
  telecom_ (CRTC mobile and Internet plan prices, market indicators),
  pmra_ (pesticide products, residue limits), Health Canada: hc_drug_
  (Drug Product Database, DIN lookup), hc_nhp_ (natural health products),
  hc_device_ (medical device licences), hc_vigilance_ (adverse reaction
  reports); ircc_ (Express Entry rounds), ircc_monthly_ (monthly
  immigration counts), ircc_processing_ (current processing times),
  ircc_backlog_ (backlog percentages, actual and projected),
  jobbank_ (Job Bank wages by occupation and region, ESDC),
  minimum_wage_ (every province's minimum wage since 1965),
  cra_digital_economy_registry_, cra_charities_ (registered charities, directors),
  cra_tax_stats_ (T1 income tax statistics by year, province, income class, age;
  by postal FSA),
  gc_infobase_ (federal spending, FTEs), disclosure_ (proactive disclosure:
  contracts over $10,000, grants and contributions, ministers' and senior
  officials' travel and hospitality; search and totals),
  gac_aid_ (Global Affairs international assistance projects, IATI),
  gac_sanctions_ (autonomous sanctions list: people, entities, ships),
  research_awards_ (NSERC, SSHRC and CIHR grants and awards),
  irb_ (refugee claim outcomes by country, IRB),
  cihi_ (health-system indicators), cihi_workforce_ (CIHI health workforce
  tables: physicians, nurses, pharmacists, therapists), phac_infobase_
  (surveillance files),
  nrcan_geo_ (geocoding, place names), nrcan_energy_use_, nrcan_fuel_prices_
  (retail gasoline and diesel prices by city), nrcan_minerals_ (annual mineral production by
  province), cer_ (Canada Energy Regulator), cgc_ (Canadian Grain
  Commission), cdc_ (Canadian Dairy Commission), cfia_ (reportable animal
  diseases), tc_recalls_ (vehicle recalls), tc_cadors_ (civil aviation
  occurrence reports), recalls_ (all recalls and
  safety alerts), cbsa_ (current border wait times), cbsa_tariff_
  (Customs Tariff duty rates by tariff item), gazette_ (Canada Gazette),
  earthquakes_, dfo_iwls_ (tides, water levels), dfo_landings_ (commercial
  fisheries landings by province and species), nfd_ (National Forestry
  Database), cwfis_ (wildfire hotspots, fire weather), isc_ (First Nation
  profiles, registered population, drinking water advisories).
- Elections and Parliament: elections_results_ (federal results by
  riding), elections_financial_returns_ (candidate returns, contributions),
  elections_provincial_ (QC, AB, BC, SK, MB results), ourcommons_ (official
  House of Commons MPs, roles, party standings, MPs' expenses, recorded
  votes), senate_ (Senate votes),
  represent_ (who represents a postal code; unofficial Open North).
- Provincial and municipal sources: aer_ (Alberta Energy Regulator),
  bcer_ (BC Energy Regulator wells, monthly production, drilling and facility files),
  petrinex_ (Alberta and Saskatchewan well and facility volumes; non-commercial),
  ab_wildfire_ (Alberta wildfire status), bc_env_ (BC air quality,
  AQHI, snow, groundwater wells, provincial streamflow), bcgw_ (BC Geographic
  Warehouse), bc_lobbyists_ (BC Registrar of Lobbyists), salary_
  (provincial public-sector salary disclosures: BC employees paid $75,000 or
  more, by name, title and year), drivebc_ (BC
  highway road events and closures), nl_opendata_,
  opendatasoft_vancouver_, calgary_ (Calgary building permits, civic census
  community populations), eps_ (Edmonton police occurrences), ets_
  (Edmonton real-time transit), bc_transit_ (BC Transit real-time:
  Victoria, Kelowna and ten more systems), transit_rt_ (real-time
  delays, alerts and vehicles: Calgary, Grand River, Durham, Halifax,
  Kingston), epcor_ (Edmonton water quality),
  toronto_ (City of Toronto: councillors, wards and their neighbourhoods,
  neighbourhood profiles, RentSafeTO building scores, short-term rentals,
  DineSafe),
  electricity_ontario_ (IESO), electricity_quebec_ (Hydro-Quebec, including
  water flows at its dams), electricity_alberta_ (AESO pool price, load,
  generation by fuel; non-commercial use only), oeb_ (Ontario Energy Board: utility RRR
  filings, reliability, rates), on_fir_ (Ontario municipal Financial
  Information Return: revenue, expenses, taxes, reserves, debt by
  municipality, 2000 on).
- Portal families, each with a `portal` argument and a list_portals tool:
  ckan_ (open.canada.ca, provincial and city CKAN catalogues;
  ckan_datastore_search for rows, ckan_describe_resource and
  ckan_read_resource for Excel and CSV files), arcgis_hub_ (provincial,
  city and regional ArcGIS Hub portals), socrata_ (Nova Scotia, New
  Brunswick, Calgary, Edmonton, Winnipeg; U.S. BTS border crossings).
- Static transit timetables: transit_, with an `agency` argument --
  transit_list_agencies (including exo, RTC, STL, STS and STQ ferries in
  Quebec), and transit_list_national_agencies for about 100 more from
  StatCan's snapshot.

Routing hints: many federal administrative series (IRCC permits beyond
ircc_monthly_, CRA tax statistics and charities, OSFI bank returns, ISED
insolvency data, AAFC market prices, CFIA food testing) are ordinary
open.canada.ca datasets -- use ckan_search_datasets with portal="federal"
and fq="organization:<org>" (cic, cra-arc, osfi-bsif, ic, aafc-aac,
cfia-acia).

Language: every tool accepts lang "en"|"fr"; on single-language or
already-bilingual sources it is a documented no-op. Read
docs://statcan/addressing and docs://statcan/gotchas before StatCan work,
and the docs://boc/, docs://eccc/ and docs://cmhc/ resources for those
sources. No resources in your client? docs_ tools read any docs:// page
through call_tool (docs_read_resource with its uri).
To say what a figure means or how it was made, docs_find_data_documentation
(tool=<the tool that returned it>) names the definition, method and data
dictionary tools of that source.

Every result carries a provenance block (source URL, query time,
freshness, limits, caveats). Cite the source it names and follow its
licence, which gives the attribution to use; never present adapted or
summarised data as endorsed by the publisher. Failures are raised as
errors, never returned as empty successes.

If a tool misbehaves (an error that looks like a server fault, data that
contradicts its provenance or the source, a response that does not match
its description), tell the user and offer to draft a report for the
maintainers, who appreciate them; the user need not write or file it: you
can submit it to GitHub once they have read and approved the exact text.
feedback_draft_issue writes it (version filled in, private details removed)
with a prefilled GitHub link; docs://report-issue has the rules.
Never file anything before the user approves the final text.
""".strip()


REPORT_ISSUE_TEMPLATE = """\
# Reporting a MapleStats MCP issue

Offer this when something looks wrong: an error that looks like a server
fault rather than bad input, data that contradicts its provenance block or
the source itself, a response shape that does not match the tool's
description, or a source that appears to have moved or changed. Do not offer
it for the user's own typos, empty results that are correct, or a source that
is temporarily down and returned the typed upstream-unavailable error.

Ask once, in a sentence: "That looks like a bug in the server. Want me to
report it to the maintainers? You won't need to write or file anything
yourself; I'll draft it, show you the exact text, and submit it to GitHub
only after you approve it." On a yes, call feedback_draft_issue (through
call_tool) with what you know about the failed call: it fills in the template
below, adds the server version and removes keys, tokens, email addresses and
home-folder paths. Without it, fill in the template yourself. The conversation may hold personal details,
file paths or keys: leave out anything the report does not need.

Then show the complete final title and body in one short block and STOP.
Do not file in the same turn. Wait for the user's next message: it must
approve that exact text (or ask for changes). If they ask for edits, redraft,
show the whole report again, and wait again. File only after an explicit
approval of the text as last shown. A yes to the question above is not
approval of the text.

1. If a GitHub tool or the `gh` CLI is available and signed in, create the
   issue in dsanchezp18/maplestats-mcp with the label `bug` (for `gh`:
   `gh issue create --repo dsanchezp18/maplestats-mcp --label bug --title
   "<tool name>: <short symptom>" --body-file <file>`). Search open issues
   first (`gh issue list --search "<tool name>"`) and comment on a matching
   one instead of opening a duplicate. File the approved text unchanged.
2. Otherwise give the user feedback_draft_issue's `issue_url`, which opens the
   bug form with the approved text filled in (when `prefilled` is false it
   fills in the title only: give the body to paste). Without that tool, give
   https://github.com/dsanchezp18/maplestats-mcp/issues/new?template=bug_report.yml&title=<url-encoded title>
   and the body text to paste.
3. Return the issue link. If filing fails, say so and fall back to step 2.

The user's approval covers this one report only. Never file, comment or post
anything without it, and never as a side effect of another task.

## Template

**Tool name:** <exact tool name, e.g. statcan_get_data_from_vectors>

**Arguments and result:**
- Arguments (as passed to call_tool): <JSON>
- What came back: <the error text, or a short snippet of the response>

**What you expected:** <one or two sentences, with the source's own figure or
page if it was checked>

**Why it looks wrong:** <the evidence: provenance as-of date versus the
source, a field that is null or missing, a count that does not match>

**Version:** <feedback_draft_issue fills it in; otherwise the output of
`uvx maplestats-mcp --version`>

## Before sending

- Keep only the tool call and the response. Strip personal identifiers, file
  paths, keys and the rest of the conversation.
- Say what was already tried (a retry, different arguments, `lang`).
- One issue per report.
"""


async def preload(server: FastMCP) -> None:
    """Import every lazy module and build the search index, before serving.

    The lazy providers import a module on the event loop the first time one of
    its tools is called, which holds every other request meanwhile: on a laptop
    the first StatCan call after a start took 12.7 s (7.45 s importing) against
    0.09 s after, and the first search_tools 2.3 s against 0.05 s (2026-11-09).
    The hosted app (asgi.py) runs this before the port opens, when
    MAPLE_PRELOAD allows; stdio stays lazy so desktop clients start fast.
    """
    for provider in server.providers:
        if isinstance(provider, LazyModuleProvider):
            # One broken module must not leave the rest lazy and the index unbuilt;
            # its failure is logged and remembered, and its tools say so when called.
            try:
                provider.load()
            except ModuleUnavailable:
                _logger.warning("preload: skipped %r, which failed to load", provider)
    # A search builds the BM25 index over the catalogue, which later searches
    # reuse while the catalogue is unchanged; the query itself does not matter.
    # The ChatGPT profile (chatgpt.py) has no search.
    transform = next(
        (t for t in server.transforms if isinstance(t, AnnotatedBM25SearchTransform)), None
    )
    if transform is None:
        return
    await transform._search(await searchable_tools(server), "preload")


def _build_module_catalogue() -> str:
    """Render every module's MODULE_DESCRIPTION/MODULE_DESCRIPTION_FR pair
    as one bilingual reference doc — the only place those constants are
    actually surfaced (each module's own __init__.py declares them, but
    FileSystemProvider never reads them, so without this they'd be dead)."""
    lines = ["# MapleStats MCP — module catalogue / catalogue des modules", ""]
    catalogue = read_catalogue() or {}
    for module_dir in sorted(MODULES_ROOT.iterdir()):
        if not module_dir.is_dir() or module_dir.name.startswith("_"):
            continue
        # A module MAPLE_GIS=0 hides whole is not registered, so it is not described.
        entry = catalogue.get(module_dir.name)
        if entry is not None and module_hidden(entry):
            continue
        module = importlib.import_module(f"maplestats_mcp.modules.{module_dir.name}")
        name = getattr(module, "MODULE_NAME", module_dir.name)
        description_en = gis_profile.cut_text(
            getattr(module, "MODULE_DESCRIPTION", ""),
            gis_profile.DESCRIPTION_CUTS.get((module_dir.name, "en"), ()),
        )
        description_fr = gis_profile.cut_text(
            getattr(module, "MODULE_DESCRIPTION_FR", ""),
            gis_profile.DESCRIPTION_CUTS.get((module_dir.name, "fr"), ()),
        )
        lines.append(f"## {name}")
        lines.append(f"EN: {description_en}")
        lines.append(f"FR: {description_fr}")
        lines.append("")
    return "\n".join(lines)


def new_server(name: str, instructions: str) -> FastMCP:
    """An empty server with this project's version, icon and schema handling."""
    configure_private_logs()
    icon_png = (Path(__file__).parent / "assets" / "favicon.png").read_bytes()
    icon = Icon(
        src="data:image/png;base64," + base64.b64encode(icon_png).decode("ascii"),
        mime_type="image/png",
        sizes=["256x256"],
    )
    mcp = FastMCP(
        name,
        version=__version__,
        instructions=instructions,
        website_url="https://maplestats.danielstats.io/",
        icons=[icon],
        # Replaced by CachedDereferenceMiddleware below: same output, but each
        # schema is dereferenced once instead of on every search_tools/call_tool.
        dereference_schemas=False,
    )
    mcp.add_middleware(CachedDereferenceMiddleware())
    return mcp


def add_module(mcp: FastMCP, module_dir: Path, entry: dict[str, Any] | None) -> None:
    """Register one modules/* folder, from its catalogue entry when it has one."""
    # A module the catalogue does not list yet (a new one) loads eagerly.
    if entry is None:
        mcp.add_provider(ModuleProvider(root=module_dir))
    # MAPLE_GIS=0 hides bcgw and nrcan_geo whole: no provider, so no
    # tools, and preload has nothing of theirs to import.
    elif not module_hidden(entry):
        mcp.add_provider(LazyModuleProvider(module_dir, entry))


def add_middleware(mcp: FastMCP, *profile: Middleware) -> None:
    """The middleware every server runs its tools through, outermost first.

    `profile` goes inside the error hints, so a refusal of its own gets a code, and
    outside usage counting, so /stats sees the arguments it sets.
    """
    # Outside the validation middleware, so its one-line argument errors get a fix too.
    mcp.add_middleware(ErrorHintMiddleware())
    mcp.add_middleware(ValidationErrorMiddleware())
    mcp.add_middleware(CallLanguageMiddleware())
    mcp.add_middleware(ArgumentFormMiddleware())
    for middleware in profile:
        mcp.add_middleware(middleware)
    # Usage counting goes outside the timeout: a timeout cancels the call
    # beneath it, which an inner counter never sees as an error, so a call
    # that timed out would be missing from /stats. It goes outside the budget
    # too, so the result size it records is the one the client reads.
    if config.get_usage_stats_enabled():
        mcp.add_middleware(UsageMiddleware(STATS))
    # One byte budget for every tool's result, the fitness-for-use caveats in its
    # provenance, and the brief or full shape (`detail`); inside the language
    # middleware so its notes follow lang.
    mcp.add_middleware(ResponseBudgetMiddleware())
    mcp.add_middleware(ToolTimeoutMiddleware(config.get_tool_timeout_seconds()))


def add_server_docs(mcp: FastMCP) -> None:
    """The docs:// pages about the server itself; the modules bring their own."""

    @mcp.resource("docs://catalogue")
    def module_catalogue_doc() -> str:
        """Bilingual (EN/FR) directory of every module this server exposes,
        by name and description — use this to see what a source covers in
        French before deciding which tools to call."""
        return _build_module_catalogue()

    @mcp.resource("docs://report-issue")
    def report_issue_doc() -> str:
        """When and how to offer the user a bug report for this server, with
        the template to fill in. Read it when a tool misbehaves."""
        return REPORT_ISSUE_TEMPLATE

    @mcp.resource("docs://status")
    def upstream_status_doc() -> str:
        """Upstream hosts MapleStats has paused after repeated failures (EN/FR),
        with when each is tried again. Read it when tools for one source keep
        failing with UpstreamUnavailable."""
        return render_status()


def build_server() -> FastMCP:
    STATS.register_tools(("search_tools", "call_tool", "plan_query"))
    mcp = new_server(
        "maplestats-mcp",
        gis_profile.cut_text(SERVER_INSTRUCTIONS, gis_profile.INSTRUCTION_CUTS),
    )
    catalogue = read_catalogue() or {}
    for module_dir in module_dirs():
        add_module(mcp, module_dir, catalogue.get(module_dir.name))
    add_middleware(mcp)
    mcp.add_transform(
        AnnotatedBM25SearchTransform(
            max_results=5,
            always_visible=list(SEARCH_ALWAYS_VISIBLE),
            search_tool_name="search_tools",
            call_tool_name="call_tool",
            search_result_serializer=search.serialize_tools_brief,
            full_result_serializer=search.serialize_tools_compact,
        )
    )

    add_server_docs(mcp)
    return mcp


mcp = build_server()
