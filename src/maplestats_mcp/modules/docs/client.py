"""List and read the server's docs:// resources for a tool call.

The server is passed in (the tool's Context gives it), so these read exactly
what a client's resources/read would: the same providers, lazy module loading
included. Only docs:// pages are served; no other resource scheme is
registered live, and this tool is not a general resource proxy.
"""

from __future__ import annotations

import re
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError

from maplestats_mcp.catalogue import read_catalogue
from maplestats_mcp.modules.docs.schemas import (
    DataDocumentation,
    DocsPage,
    DocsPageList,
    DocsPageText,
    DocumentationRoute,
)
from maplestats_mcp.shared.documentation import routes_for
from maplestats_mcp.shared.envelope import make_provenance, raise_typed
from maplestats_mcp.shared.errors import InvalidInput, NotFound
from maplestats_mcp.shared.models import Provenance

SCHEME = "docs://"

# An English page's description names its French twin as "French version:
# docs://..." (tests/test_bilingual_docs.py keeps the twins in step).
_FRENCH_TWIN = re.compile(r"French version:\s*(docs://[a-z0-9/_-]+)")


def _provenance(uri: str, schema: str, lang: str) -> Provenance:
    return make_provenance(
        source="maplestats-docs",
        url=uri,
        cached=False,
        schema_name=schema,
        lang=lang,
    )


async def _pages(server: FastMCP) -> list[DocsPage]:
    resources = await server.list_resources()
    pages = {
        str(r.uri): DocsPage(uri=str(r.uri), description=(r.description or "").strip() or None)
        for r in resources
        if str(r.uri).startswith(SCHEME)
    }
    return [pages[uri] for uri in sorted(pages)]


def _twin(page: DocsPage) -> str | None:
    match = _FRENCH_TWIN.search(page.description or "")
    return match.group(1) if match else None


async def list_pages(server: FastMCP, lang: str = "en") -> DocsPageList:
    """Pages in the call's language: an English page is replaced by its French twin."""
    pages = await _pages(server)
    twins = {twin for page in pages if (twin := _twin(page))}
    if lang == "fr":
        uris = {page.uri for page in pages}
        pages = [page for page in pages if (_twin(page) or "") not in uris]
    else:
        pages = [page for page in pages if page.uri not in twins]
    return DocsPageList(
        pages=pages,
        total_count=len(pages),
        provenance=_provenance("docs://", "docs.DocsPageList", lang),
    )


async def read_page(server: FastMCP, uri: str, lang: str = "en") -> DocsPageText:
    uri = uri.strip()
    if not uri.startswith(SCHEME):
        raise_typed(
            InvalidInput,
            f"uri must start with {SCHEME} (got {uri!r}); docs_list_resources lists the pages."
            if lang != "fr"
            else f"l'uri doit commencer par {SCHEME} (reçu {uri!r}) ; "
            "docs_list_resources énumère les pages.",
            lang,
        )
    pages = {page.uri: page for page in await _pages(server)}
    if uri not in pages:
        nearby = sorted(u for u in pages if u.split("/")[2:3] == uri.split("/")[2:3])
        hint = ", ".join(nearby) if nearby else "docs_list_resources"
        raise_typed(
            NotFound,
            f"no page {uri!r}; try {hint}."
            if lang != "fr"
            else f"aucune page {uri!r} ; essayez {hint}.",
            lang,
        )
    twin = _twin(pages[uri])
    if lang == "fr" and twin is not None and twin in pages:
        uri = twin
    try:
        result = await server.read_resource(uri)
    except NotFoundError:
        raise_typed(NotFound, f"no page {uri!r}.", lang)
    text = "".join(
        c.content if isinstance(c.content, str) else c.content.decode("utf-8", "replace")
        for c in result.contents
    )
    return DocsPageText(
        uri=uri,
        text=text,
        provenance=_provenance(uri, "docs.DocsPageText", lang),
    )


# --- Where a source's documentation is (docs_find_data_documentation) -----------

_IN_EVERY_RESULT_EN = [
    "provenance.source and provenance.url: the publisher and the exact address read.",
    "provenance.as_of and provenance.queried_at: the data's own date and when it was fetched.",
    "provenance.licence and provenance.commercial_use: the reuse terms and attribution.",
    "provenance.coverage, limits and caveats: what the result leaves out and cautions on use.",
    "reproduce_code (tool name and arguments): a script that fetches the same data again.",
]
_IN_EVERY_RESULT_FR = [
    "provenance.source et provenance.url : l'éditeur et l'adresse exacte lue.",
    "provenance.as_of et provenance.queried_at : la date des données et celle de la lecture.",
    "provenance.licence et provenance.commercial_use : conditions de réutilisation et source.",
    "provenance.coverage, limits et caveats : ce qui manque au résultat et les mises en garde.",
    "reproduce_code (nom de l'outil et arguments) : un script qui relit les mêmes données.",
]

_SUMMARY_MAX_CHARS = 200


def _summary(description: str) -> str:
    """A tool's title paragraph (the text before its first blank line), on one line."""
    paragraph = " ".join(description.strip().split("\n\n", 1)[0].split())
    if len(paragraph) <= _SUMMARY_MAX_CHARS:
        return paragraph
    return paragraph[:_SUMMARY_MAX_CHARS].rsplit(" ", 1)[0] + "..."


def _module_of(asked: str, modules: dict[str, Any]) -> str | None:
    """The module folder of a tool name, a module name, or a tool prefix ("toronto_")."""
    for module, entry in modules.items():
        if any(tool["name"] == asked for tool in entry["tools"]):
            return module
    if asked in modules:
        return asked
    prefix = asked if asked.endswith("_") else f"{asked}_"
    for module, entry in modules.items():
        if any(tool["name"].startswith(prefix) for tool in entry["tools"]):
            return module
    return None


async def find_data_documentation(
    server: FastMCP, tool: str, lang: str = "en"
) -> DataDocumentation:
    """The tools and pages that document the figures of one tool's source."""
    asked = tool.strip()
    modules: dict[str, Any] = read_catalogue() or {}
    module = _module_of(asked, modules) if asked else None
    if module is None:
        raise_typed(
            NotFound,
            f"no tool, module or tool prefix {asked!r}; pass the name of the tool that "
            "returned the figure (search_tools finds it)."
            if lang != "fr"
            else f"aucun outil, module ou préfixe d'outil {asked!r} ; passez le nom de l'outil "
            "qui a renvoyé le chiffre (search_tools le trouve).",
            lang,
        )
    summaries = {
        listed["name"]: _summary(listed.get("description") or "")
        for entry in modules.values()
        for listed in entry["tools"]
    }
    routes = [
        DocumentationRoute(
            kind=route.kind,
            tool=route.tool,
            summary=summaries[route.tool],
            arguments=dict(route.arguments),
        )
        for route in routes_for(module)
        if route.tool in summaries
    ]
    note = None
    if not routes:
        note = (
            "No documentation tool is recorded for this source: its results still carry "
            "the fields listed in in_every_result, and search_tools may find a describe or "
            "metadata tool by name."
            if lang != "fr"
            else "Aucun outil de documentation n'est répertorié pour cette source : ses "
            "résultats portent tout de même les champs de in_every_result, et search_tools "
            "peut trouver un outil de description ou de métadonnées par son nom."
        )
    listed = await list_pages(server, lang)
    pages = [page.uri for page in listed.pages if page.uri.split("/")[2:3] == [module]]
    return DataDocumentation(
        asked=asked,
        module=module,
        routes=routes,
        in_every_result=_IN_EVERY_RESULT_FR if lang == "fr" else _IN_EVERY_RESULT_EN,
        docs_pages=pages,
        note=note,
        provenance=_provenance(f"docs://documentation/{module}", "docs.DataDocumentation", lang),
    )
