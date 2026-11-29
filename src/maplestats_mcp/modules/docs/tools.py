"""docs_list_resources and docs_read_resource: the docs:// pages as tools."""

from __future__ import annotations

from typing import Literal

from fastmcp import Context
from fastmcp.tools import tool

from maplestats_mcp.modules.docs import client
from maplestats_mcp.modules.docs.schemas import DataDocumentation, DocsPageList, DocsPageText

Lang = Literal["en", "fr"]


@tool
async def docs_read_resource(uri: str, ctx: Context, lang: Lang = "en") -> DocsPageText:
    """Read one of this server's docs:// pages as text, e.g.
    docs://cmhc/gotchas, docs://cmhc/rms-methodology, docs://statcan/addressing
    or docs://catalogue.

    Use for: opening a docs:// page a tool description or result tells you
    to read, when your client does not offer MCP resources. With
    lang="fr" an English page that has a French version returns that
    version. docs_list_resources lists every page.
    Keywords: docs, documentation, read resource, gotchas, methodology,
    guide, help page, catalogue, reference, known quirks, how to use.
    Mots-clés : documentation, lire une ressource, pièges, méthodologie,
    guide, page d'aide, catalogue, référence, particularités, mode d'emploi.
    """
    return await client.read_page(ctx.fastmcp, uri, lang)


@tool
async def docs_list_resources(ctx: Context, lang: Lang = "en") -> DocsPageList:
    """List this server's docs:// pages, each with a one-line description
    (the French versions with lang="fr").

    Use for: finding the documentation page for a source (gotchas,
    well-known series or categories, survey methodology, addressing
    rules, the module catalogue) before reading it with
    docs_read_resource, when your client does not offer MCP resources.
    Keywords: docs, documentation, list resources, pages, gotchas,
    methodology, guide, help, catalogue, reference.
    Mots-clés : documentation, liste des ressources, pages, pièges,
    méthodologie, guide, aide, catalogue, référence, mode d'emploi.
    """
    return await client.list_pages(ctx.fastmcp, lang)


@tool
async def docs_find_data_documentation(
    tool: str, ctx: Context, lang: Lang = "en"
) -> DataDocumentation:
    """Find what documents a figure: the definitions, methods, data dictionary
    and dataset record of the source behind any tool on this server.

    Use for: after a tool returns a figure, finding the publisher's own
    wording of what it measures and how it was made, to quote with the
    value. tool is the name of the tool that returned it
    ("wds_get_data_from_vectors", "toronto_get_neighbourhood_profile",
    "ckan_datastore_search"), a module ("cmhc") or a prefix ("boc_"). The
    result lists the tools to call, by kind: definition (a concept's
    official wording), method (collection, estimation, revisions),
    data_dictionary (columns, dimensions, codes, units) and dataset_record
    (licence, update cycle, dates), with the arguments that are fixed for
    that source, the docs:// pages on it, and what every result already
    carries (source, address, dates, licence, caveats, a script to re-run
    it). A source with no documentation tool says so.
    Keywords: documentation, definition, methodology, metadata, data
    dictionary, what does this figure mean, how is it measured, source
    notes, citation, provenance, licence, codebook.
    Mots-clés : documentation, définition, méthodologie, métadonnées,
    dictionnaire de données, que signifie ce chiffre, comment est-il mesuré,
    notes de source, citation, provenance, licence, guide de codes.
    """
    return await client.find_data_documentation(ctx.fastmcp, tool, lang)
