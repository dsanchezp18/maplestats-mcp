"""MCP tools for Canada's Socrata (SODA) open-data portals.

One tool family serves every portal via a `portal` key; see
modules/arcgis_hub/tools.py for why per-portal tool families were
collapsed. One portal is foreign (`bts`, a United States federal agency):
the docstrings name it in one clause each and point to this country's own
tools by prefix (AGENTS.md, "Style"), so its words do not pull questions
about Canadian figures here.
"""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.socrata import client
from maplestats_mcp.modules.socrata.constants import ROWS_LIMIT_DEFAULT, SEARCH_LIMIT_DEFAULT
from maplestats_mcp.modules.socrata.schemas import (
    CategoryList,
    DatasetDetail,
    DatasetSearchResult,
    PortalKey,
    PortalList,
    RowQueryResult,
    TagList,
)

Lang = Literal["en", "fr"]


@tool
async def socrata_list_portals(lang: Lang = "en") -> PortalList:
    """List every Socrata open-data portal and its portal key.

    Use for: finding the `portal` key other socrata_ tools need — Nova
    Scotia (ns), New Brunswick (nb), Calgary, Edmonton, Winnipeg — and
    portal-specific caveats. One United States portal (bts) is kept for
    cross-border comparison.
    Keywords: Socrata, SODA, list portals, portal key, which catalogues,
    available portals, portal directory, coverage.
    Mots-clés : Socrata, SODA, liste des portails, clé de portail,
    catalogues offerts, portails disponibles, répertoire des portails,
    couverture.
    """
    return client.list_portals(lang)


@tool
async def socrata_search_datasets(
    portal: PortalKey,
    query: str = "",
    category: str | None = None,
    tag: str | None = None,
    limit: int = SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> DatasetSearchResult:
    """Search a Socrata open-data catalogue (Nova Scotia, New Brunswick, Calgary, Edmonton, Winnipeg).

    Use for: finding datasets by topic, category, tag, or free-text
    query. portal="bts" is the U.S. Bureau of Transportation Statistics,
    a United States comparator (crossings into the U.S. at the land
    border by port and month); for this country's own border counts
    use the wds_ and cbsa_ tools. Keywords: Nova Scotia, New Brunswick,
    Calgary, Edmonton, Winnipeg, open data, Socrata, dataset search,
    catalogue, government, province, city, category, tags, building
    permits, business licences, development permits.
    Mots-clés : Nouvelle-Écosse, Nouveau-Brunswick, Calgary, Edmonton,
    Winnipeg, données ouvertes, Socrata, recherche de jeux de données,
    catalogue, gouvernement, province, ville, catégorie, étiquettes, permis
    d'affaires, permis d'aménagement.
    """
    return await client.search_datasets(
        portal, query, category=category, tag=tag, limit=limit, offset=offset, lang=lang
    )


@tool
async def socrata_get_dataset(
    portal: PortalKey, dataset_id: str, lang: Lang = "en"
) -> DatasetDetail:
    """Get one Socrata dataset's metadata, columns, and download links.

    Use for: inspecting a dataset found with socrata_search_datasets
    (same `portal`) before querying its rows. Keywords: Socrata,
    dataset detail, columns, metadata, licence, publisher, download,
    CSV, views, Nova Scotia, New Brunswick, Calgary, Edmonton, Winnipeg.
    Mots-clés : Socrata, détail du jeu de données, colonnes,
    métadonnées, licence, éditeur, téléchargement, CSV, vues,
    Nouvelle-Écosse, Nouveau-Brunswick, Calgary, Edmonton, Winnipeg.
    """
    return await client.get_dataset(portal, dataset_id, lang)


@tool
async def socrata_query_dataset_rows(
    portal: PortalKey,
    dataset_id: str,
    select: str | None = None,
    where: str | None = None,
    order: str | None = None,
    group: str | None = None,
    having: str | None = None,
    q: str | None = None,
    limit: int = ROWS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> RowQueryResult:
    """Query rows from one Socrata dataset with SoQL clauses, including GROUP BY counts and sums.

    Use for: reading actual data values (not just metadata) from a
    dataset found with socrata_search_datasets, filtering with a SoQL
    $where clause, sorting, full-text search within the dataset, or
    counting and summing by category server-side. `group` is SoQL's
    $group and `having` its $having: with an aggregate in `select`,
    list every other selected column in `group`, e.g.
    select="permittype, count(*) AS n", group="permittype",
    where="issueddate between '2025-01-01' and '2025-12-31T23:59:59'",
    order="n DESC". Column names are the field_name values from
    socrata_get_dataset.
    Keywords: Socrata, SODA, SoQL, rows, query, filter, data, select,
    where, order, group by, count, sum, aggregate, having, resource API.
    Mots-clés : Socrata, SODA, SoQL, lignes, requête, filtrer, données,
    sélection, tri, regrouper, compter, somme, agrégation, total par
    catégorie, recherche dans les données.
    """
    return await client.query_dataset_rows(
        portal,
        dataset_id,
        select=select,
        where=where,
        order=order,
        group=group,
        having=having,
        q=q,
        limit=limit,
        offset=offset,
        lang=lang,
    )


@tool
async def socrata_list_categories(portal: PortalKey, lang: Lang = "en") -> CategoryList:
    """List one Socrata portal's dataset categories and how many datasets each has.

    Use for: discovering topic categories before filtering search.
    Keywords: Socrata, categories, domain_category, catalogue, open data,
    topics, classification, themes.
    Mots-clés : Socrata, catégories, catalogue, données ouvertes,
    sujets, classification, thèmes, thématiques, catégories de jeux de
    données.
    """
    return await client.list_categories(portal, lang)


@tool
async def socrata_list_tags(portal: PortalKey, lang: Lang = "en") -> TagList:
    """List one Socrata portal's free-text dataset tags and how many datasets each has.

    Use for: discovering exact tag values for the search tag filter.
    Keywords: Socrata, tags, domain_tags, keywords, vocabulary,
    catalogue, search, discover.
    Mots-clés : Socrata, étiquettes, mots-clés, vocabulaire, catalogue,
    recherche, terminologie, étiquettes de jeux de données, données
    ouvertes.
    """
    return await client.list_tags(portal, lang)
