"""MCP tools for StatCan's official Indicators JSON feeds."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.statcan.indicators import client, constants
from maplestats_mcp.modules.statcan.indicators.schemas import IndicatorList
from maplestats_mcp.modules.statcan.lang import use_lang

Dataset = Literal["all", "economic", "homepage"]


@tool
async def statcan_indicators_get_indicators(
    dataset: Dataset = "all",
    query: str = "",
    geo_code: int | str | None = None,
    lang: Literal["en", "fr"] = "en",
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
) -> IndicatorList:
    """Get current StatCan indicators (population, CPI, GDP, trade, etc.) with growth rates.

    Use for: quick current-value lookups for named indicators (e.g.
    "population", "consumer price index", "GDP", "unemployment rate",
    employment level and jobs, average weekly earnings, the provisional
    poverty rate, median after-tax income, crime rates; the Labour Force
    Survey headline; checked in the live feed on 2026-11-20)
    -- the same feeds that power My StatCan, statcan.gc.ca's home
    page, and The Daily's own indicator widgets. dataset="economic"
    is a curated subset of major economic indicators; "homepage" is
    the subset shown on StatCan's own home page; "all" covers every
    tracked indicator (2,362 confirmed live). Each result carries its
    reference period, a growth-rate summary versus the prior period,
    and a link to the Daily article that released it. geo_code filters
    to one geography using the feed's own numbering: 0 Canada, 1 NL,
    2 PEI, 3 NS, 4 NB, 5 QC, 6 ON, 7 MB, 8 SK, 9 AB, 10 BC, 11 YT,
    12 NT, 13 NU; SGC codes (48), "AB" and "Alberta" are mapped.
    Keywords: StatCan, indicator, current value, latest statistics,
    growth rate, population, CPI, GDP, unemployment, headline, LFS, Labour
    Force Survey, employment, jobs, earnings, poverty rate, income.
    Mots-clés : Statistique Canada, indicateur, valeur actuelle, chiffre actuel,
    dernières statistiques, taux de croissance, population, IPC, PIB,
    taux de chômage au Québec et par province, emploi, nombre d'emplois, rémunération, taux de
    pauvreté, revenu, inflation, indice des prix à la consommation, EPA,
    Enquête sur la population active.
    """
    use_lang(lang)
    return await client.get_indicators(dataset, query, geo_code=geo_code, lang=lang, limit=limit)
