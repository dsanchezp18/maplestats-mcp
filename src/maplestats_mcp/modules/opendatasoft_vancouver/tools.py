"""MCP tools for the City of Vancouver's Opendatasoft open-data portal."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.opendatasoft_vancouver import client
from maplestats_mcp.modules.opendatasoft_vancouver.constants import (
    RECORDS_LIMIT_DEFAULT,
    SEARCH_LIMIT_DEFAULT,
)
from maplestats_mcp.modules.opendatasoft_vancouver.schemas import (
    DatasetDetail,
    DatasetSearchResult,
    RecordQueryResult,
)

Lang = Literal["en", "fr"]


@tool
async def opendatasoft_vancouver_search_datasets(
    query: str = "",
    limit: int = SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> DatasetSearchResult:
    """Search Vancouver's Opendatasoft open-data catalogue.

    Use for: finding City of Vancouver datasets by topic or free-text
    query. Keywords: Vancouver, Opendatasoft, open data, dataset
    search, catalogue, government, municipal, British Columbia,
    discovery, building permits, business licences.
    Mots-clés : Ville de Vancouver, données ouvertes de Vancouver, recherche
    de jeux de données, catalogue de données, données municipales,
    Colombie-Britannique, Opendatasoft, arbres de rue, permis, découverte.
    """
    return await client.search_datasets(query, limit=limit, offset=offset, lang=lang)


@tool
async def opendatasoft_vancouver_get_dataset(dataset_id: str, lang: Lang = "en") -> DatasetDetail:
    """Get one Vancouver dataset's metadata, fields, and download links.

    Use for: inspecting a dataset found with
    opendatasoft_vancouver_search_datasets before querying its records
    or downloading it. Keywords: Vancouver, Opendatasoft, dataset
    detail, fields, metadata, licence, publisher, download, CSV, JSON,
    GeoJSON.
    Mots-clés : Ville de Vancouver, fiche du jeu de données, champs,
    métadonnées, licence, éditeur, liens de téléchargement, CSV, JSON,
    GeoJSON, Opendatasoft.
    """
    return await client.get_dataset(dataset_id, lang)


@tool
async def opendatasoft_vancouver_query_records(
    dataset_id: str,
    select: str | None = None,
    where: str | None = None,
    order_by: str | None = None,
    query: str | None = None,
    group_by: str | None = None,
    limit: int = RECORDS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> RecordQueryResult:
    """Query records from one Vancouver dataset with ODSQL filtering/sorting.

    Use for: reading actual data values (not just metadata) from a
    dataset found with opendatasoft_vancouver_search_datasets, filtering
    with a raw ODSQL `where` clause (e.g. "service_category_1 =
    'Housing'"), sorting with `order_by`, counting or summing with
    `select` and `group_by` (e.g. select="count(*)",
    group_by="localarea"), or a full-text `query` match
    within the dataset's own fields. Keywords: Vancouver, Opendatasoft,
    ODSQL, records, query, filter, rows, data, select, where, order,
    Explore API.
    Mots-clés : Ville de Vancouver, Opendatasoft, ODSQL, enregistrements,
    requête de données, filtrer les lignes, sélection de colonnes, tri,
    données municipales, Explore API.
    """
    return await client.query_records(
        dataset_id,
        select=select,
        where=where,
        order_by=order_by,
        query=query,
        group_by=group_by,
        limit=limit,
        offset=offset,
        lang=lang,
    )
