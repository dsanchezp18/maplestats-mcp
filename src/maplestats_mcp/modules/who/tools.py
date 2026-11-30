"""MCP tools for the WHO Global Health Observatory (international health indicators).

who_search_indicators finds an indicator code; who_get_indicator reads its values for one
country, WHO region, income group or the world (Canada by default); who_compare_countries
ranks countries on it in one reference year; who_list_dimensions looks up the breakdown
dimensions (sex, age group and others). WHO's labels and comments are English only; with
lang="fr" the notes, errors and terms are in French. WHO's data terms (public health
purposes, not commercial) are in every result's provenance.licence.
"""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.who import client
from maplestats_mcp.modules.who.schemas import (
    CountryComparison,
    DimensionList,
    IndicatorSearchResult,
    IndicatorSeries,
    Order,
)

Lang = Literal["en", "fr"]
Sex = Literal["both", "male", "female"]


@tool
async def who_search_indicators(
    query: str, limit: int = 25, lang: Lang = "en"
) -> IndicatorSearchResult:
    """Find a WHO Global Health Observatory indicator code by words, for international health data.

    Use for: finding the code of a World Health Organization indicator (3,000 of them:
    mortality, risk factors, immunisation, health workforce, air pollution) before
    fetching values for countries. `query` words are matched against indicator names and
    codes (every word must appear; a word found in no name is ignored and reported). Then
    call who_get_indicator or who_compare_countries with the code. For a country's own
    domestic statistics use the phac_infobase_, cihi_ and wds_ tools.
    Terms: WHO's data terms: public health purposes only, not commercial; WHO may withdraw
    access (provenance.licence).
    Keywords: WHO, World Health Organization, Global Health Observatory, GHO, health
    indicator, indicator code, international health statistics, search indicators,
    GHO indicator list.
    Mots-clés : OMS, Organisation mondiale de la santé, Observatoire mondial de la santé,
    indicateur de santé, code d'indicateur, statistiques de santé internationales,
    rechercher des indicateurs, liste des indicateurs de l'OMS.
    """
    return await client.search_indicators(query, limit=limit, lang=lang)


@tool
async def who_get_indicator(
    indicator: str,
    country: str = "CAN",
    start_year: int | None = None,
    end_year: int | None = None,
    most_recent: int | None = None,
    sex: Sex | None = None,
    breakdown: dict[str, str] | None = None,
    include_projections: bool = False,
    lang: Lang = "en",
) -> IndicatorSeries:
    """Get one WHO Global Health Observatory indicator's values for a country, region or the world.

    Use for: the yearly values of a WHO health indicator (code from who_search_indicators,
    e.g. WHOSIS_000001 life expectancy at birth) for `country` (default CAN; ISO3 code or
    name), WHO region (AFR, AMR, EMR, EUR, SEAR, WPR), income group (WB_HI, WB_UMI, WB_LMI,
    WB_LI) or GLOBAL. Years: `start_year`/`end_year`, or `most_recent` (observed years;
    `include_projections` adds WHO's projections). `sex` and `breakdown` (e.g. {"AGEGROUP":
    "18+"}) choose breakdowns. Rows carry estimate bounds (low, high), published text (a Yes
    or No answer is value_text), comment, data source and a projection flag. For domestic
    statistics use the phac_infobase_, cihi_ and wds_ tools.
    Terms: WHO's data terms: public health purposes only, not commercial; WHO may withdraw
    access (provenance.licence).
    Keywords: WHO, World Health Organization, Global Health Observatory, GHO, health
    indicator values, by sex, age-standardized, WHO region, income group, estimate bounds,
    country health data.
    Mots-clés : OMS, Organisation mondiale de la santé, Observatoire mondial de la santé,
    valeurs d'un indicateur de santé, par sexe, standardisé selon l'âge, région de l'OMS,
    groupe de revenu, bornes d'estimation, données de santé par pays.
    """
    return await client.get_indicator(
        indicator,
        country=country,
        start_year=start_year,
        end_year=end_year,
        most_recent=most_recent,
        sex=sex,
        breakdown=breakdown,
        include_projections=include_projections,
        lang=lang,
    )


@tool
async def who_compare_countries(
    indicator: str,
    countries: list[str] | None = None,
    year: int | None = None,
    sex: Sex | None = None,
    breakdown: dict[str, str] | None = None,
    order: Order = "desc",
    lang: Lang = "en",
) -> CountryComparison:
    """Compare countries on one WHO health indicator in one year, ranked, with peers.

    Use for: how Canada ranks internationally on a WHO health indicator (code from
    who_search_indicators, e.g. WHOSIS_000001 life expectancy at birth). Compares CAN with
    `countries` (ISO3 codes, names, or the groups G7, OECD, PEERS; default G7 plus six
    peers; at most 40) in one `year` (default: the latest year most of them have an observed
    value), highest value first or, with `order` asc, lowest first (rank 1 is not the
    best), flagging projections and saying which countries lack a value. `sex` and
    `breakdown` choose the breakdown; a total is used when there is one, otherwise the call
    lists the choices. For domestic statistics use the phac_infobase_, cihi_ and wds_ tools.
    Terms: WHO's data terms: public health purposes only, not commercial; WHO may withdraw
    access (provenance.licence).
    Keywords: WHO, World Health Organization, Global Health Observatory, international
    comparison, country ranking, peer countries, G7, OECD, same year, health indicator.
    Mots-clés : OMS, Organisation mondiale de la santé, Observatoire mondial de la santé,
    comparaison internationale, classement des pays, pays comparables, G7, OCDE, même
    année, indicateur de santé.
    """
    return await client.compare_countries(
        indicator,
        countries=countries,
        year=year,
        sex=sex,
        breakdown=breakdown,
        order=order,
        lang=lang,
    )


@tool
async def who_list_dimensions(
    indicator: str | None = None,
    dimension: str | None = None,
    query: str | None = None,
    limit: int = 50,
    lang: Lang = "en",
) -> DimensionList:
    """List the WHO Global Health Observatory breakdown dimensions and their values.

    Use for: looking up the codes behind a breakdown before filtering: with no argument,
    every dimension type (sex, age group, residence area, wealth quintile, cause of death,
    data source); with `indicator`, the breakdowns that one indicator has; with
    `dimension` (code such as AGEGROUP or SEX, or its name), that dimension's values and
    codes, narrowed by `query` words and cut at `limit`. The codes go in the `breakdown`
    argument of who_get_indicator and who_compare_countries. The country list is dimension
    COUNTRY.
    Terms: WHO's data terms: public health purposes only, not commercial; WHO may withdraw
    access (provenance.licence).
    Keywords: WHO, Global Health Observatory, GHO, dimensions, breakdowns, dimension values,
    age group, sex, wealth quintile, cause of death, code list, disaggregation.
    Mots-clés : OMS, Observatoire mondial de la santé, dimensions, ventilations, valeurs
    d'une dimension, groupe d'âge, sexe, quintile de richesse, cause de décès, liste de
    codes, désagrégation.
    """
    return await client.list_dimensions(
        indicator=indicator, dimension=dimension, query=query, limit=limit, lang=lang
    )
