"""MCP tools for the Institut de la statistique du Québec's detailed tables."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.isq import client, constants
from maplestats_mcp.modules.isq.schemas import IsqSearchResult, IsqTable

Lang = Literal["en", "fr"]


@tool
async def isq_search_tables(
    query: str,
    lang: Literal["en", "fr", "all"] = "all",
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
) -> IsqSearchResult:
    """Search the Institut de la statistique du Québec's detailed tables.

    Use for: finding Québec statistics ISQ publishes and StatCan does not:
    regional and MRC or municipal data (population, disposable income),
    Québec health surveys (youth in secondary school, care experience),
    culture and communications (cinema attendance, performing arts, books,
    music, visual arts), arts council grants, investment and R&D surveys,
    agriculture, and ISQ tabulations of StatCan data for Québec. Matches
    every word of `query` (French or English, accents optional) against
    about 7,000 table page names. lang 'fr' or 'en' keeps one language's
    pages (many tables are French only); with 'all', a slug that has both a
    French and an English page is one hit (`languages` lists both). Pass a
    result's `table` to isq_get_table. For administrative regions, StatCan
    tables 17-10-0150 and 17-10-0151 also cover them.
    Keywords: Quebec statistics, ISQ, regional data, MRC, administrative
    region, health survey, culture statistics, cinema, disposable income,
    Québec tables.
    Mots-clés : statistiques du Québec, ISQ, Institut de la statistique du Québec,
    données régionales, MRC, région administrative, enquête de santé,
    statistiques de la culture, cinéma, revenu disponible, taux de chômage, tableaux statistiques.
    """
    return await client.search_tables(query, lang=lang, limit=limit)


@tool
async def isq_get_table(
    table: str,
    offset: int = 0,
    max_rows: int = constants.ROWS_DEFAULT,
    lang: Lang = "fr",
) -> IsqTable:
    """Read one Institut de la statistique du Québec table: metadata and data.

    Use for: getting the values of a table found with isq_search_tables.
    `table` is the page slug, the ISQ table number, or the page URL; lang
    picks which language's page a slug belongs to (French by default,
    since every table has a French page). Dynamic tables return `rows`,
    one dict per row keyed by column label (header levels joined with
    ' / ', e.g. '2025' or 'Moins de 1 verre / (%)'), numbers parsed from
    French format, and `flags` with ISQ's signs per value (r revised, p
    provisional, x confidential, F unreliable; see flag_legend), plus the
    table's notes and sources. A page's drop-down filters (region, sex, age
    group, year) are the first columns, and `rows` holds every choice, so
    keep the rows of the one you need. When a table states each row's unit, it is
    the 'Unité' column (e.g. '$/hab' or 'M$'). Static tables return `cells`
    (merged headings repeated over their columns) and an Excel link if any. Page through long tables with offset
    and max_rows. ISQ's data engine is French only: with lang 'en' the
    title follows the English page, but labels, units and notes stay French.
    Keywords: Quebec table data, ISQ values, time series, regional
    statistics, survey estimates, confidence interval, MRC data, Quebec
    statistics.
    Mots-clés : données du tableau, ISQ, valeurs, série chronologique,
    statistiques régionales, estimations d'enquête, intervalle de confiance,
    MRC.
    """
    return await client.get_table(table, offset=offset, max_rows=max_rows, lang=lang)
