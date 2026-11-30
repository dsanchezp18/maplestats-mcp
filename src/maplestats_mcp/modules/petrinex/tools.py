"""MCP tools for Petrinex's Alberta and Saskatchewan public oil and gas data."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.petrinex import client, constants
from maplestats_mcp.modules.petrinex.schemas import (
    FacilityList,
    PetrinexFileList,
    ProductionSummary,
    VolumesResult,
    WellList,
)

Lang = Literal["en", "fr"]


@tool
async def petrinex_list_files(
    jurisdiction: Literal["AB", "SK", "both"] = "both", lang: Lang = "en"
) -> PetrinexFileList:
    """List Petrinex's public-data files: the monthly volumetric files (first and latest
    month found live, URL pattern) and the facility, well and licence registers (which tool
    reads each, rows and sizes).

    Volumetric files cover the current production year and the four before it. Registers
    are rebuilt nightly. Terms: Government of Alberta material, free for non-commercial use
    with Crown copyright acknowledged; commercial use needs its consent.
    Use for: knowing which months Petrinex publishes and which files exist before reading
    volumes.
    Keywords: Petrinex, public data, oil and gas, volumetrics, available months, latest
    month, file list, infrastructure registers, data download, production data.
    Mots-clés : Petrinex, données publiques, pétrole et gaz, volumétrie, mois disponibles,
    dernier mois, liste des fichiers, registres d'infrastructure, téléchargement de
    données, données de production.
    """
    return await client.list_files(jurisdiction=jurisdiction, lang=lang)


@tool
async def petrinex_get_volumes(
    jurisdiction: Literal["AB", "SK"] = "AB",
    from_month: str | None = None,
    to_month: str | None = None,
    facility_id: str | None = None,
    facility_name: str | None = None,
    facility_type: str | None = None,
    operator: str | None = None,
    product: str | None = None,
    activity: str | None = None,
    well: str | None = None,
    location: str | None = None,
    include_proration: bool = False,
    limit: int = constants.ROWS_DEFAULT,
    lang: Lang = "en",
) -> VolumesResult:
    """Read Petrinex monthly oil and gas volumes by facility, activity, product and well,
    for Alberta or Saskatchewan: rows plus totals by product (gas e3m3, liquids m3).

    Filter by facility (ID or name), operator (ID or name), product (oil, gas, water,
    condensate or a code), activity (PROD, REC, DISP...), well (UWI) or legal location.
    from_month to to_month is up to three months, the latest published by default. Rows carry
    masked (***) and blank volumes and submission dates: no month is final.
    Terms: non-commercial use, Crown copyright acknowledged; commercial use needs the
    Government of Alberta's consent.
    Use for: a facility's, operator's or well's monthly volumes.
    Keywords: Petrinex, volumetrics, well production, battery, gas plant, oil production,
    gas production, water, condensate, operator, UWI, Alberta, Saskatchewan.
    Mots-clés : Petrinex, volumétrie, production de puits, batterie, usine de traitement du gaz,
    production de pétrole, production de gaz, eau, condensat, exploitant, UWI, Alberta,
    Saskatchewan.
    """
    return await client.get_volumes(
        jurisdiction=jurisdiction,
        from_month=from_month,
        to_month=to_month,
        facility_id=facility_id,
        facility_name=facility_name,
        facility_type=facility_type,
        operator=operator,
        product=product,
        activity=activity,
        well=well,
        location=location,
        include_proration=include_proration,
        limit=limit,
        lang=lang,
    )


@tool
async def petrinex_summarize_production(
    jurisdiction: Literal["AB", "SK"] = "AB",
    from_month: str | None = None,
    to_month: str | None = None,
    group_by: Literal["product", "operator", "facility", "facility_type", "activity"] = "product",
    activity: str | None = "PROD",
    facility_id: str | None = None,
    facility_name: str | None = None,
    facility_type: str | None = None,
    operator: str | None = None,
    product: str | None = None,
    well: str | None = None,
    location: str | None = None,
    limit: int = constants.GROUPS_DEFAULT,
    lang: Lang = "en",
) -> ProductionSummary:
    """Sum Petrinex monthly production for Alberta or Saskatchewan by product, operator,
    facility, facility type or activity, largest first, with totals by product.

    Defaults to activity PROD (production at batteries and gathering systems); other
    activities describe volumes moving between facilities. Public files only: oil sands
    plants, waste plants and protected facilities are not in them, so totals are not
    provincial production. Up to three months per call; amendments continue after a month
    is first reported.
    Terms: non-commercial use, Crown copyright acknowledged; commercial use needs the
    Government of Alberta's consent.
    Use for: top operators or facilities by oil or gas production in a month.
    Keywords: Petrinex, production summary, oil production, gas production, top operators,
    ranking, by operator, by product, monthly totals, Alberta, Saskatchewan, producers.
    Mots-clés : Petrinex, sommaire de production, production de pétrole, production de
    gaz, principaux exploitants, classement, par exploitant, par produit, totaux
    mensuels, Alberta, Saskatchewan, producteurs.
    """
    return await client.summarize_production(
        jurisdiction=jurisdiction,
        from_month=from_month,
        to_month=to_month,
        group_by=group_by,
        activity=activity,
        facility_id=facility_id,
        facility_name=facility_name,
        facility_type=facility_type,
        operator=operator,
        product=product,
        well=well,
        location=location,
        limit=limit,
        lang=lang,
    )


@tool
async def petrinex_search_facilities(
    jurisdiction: Literal["AB", "SK", "both"] = "both",
    query: str | None = None,
    facility_id: str | None = None,
    facility_type: str | None = None,
    operator: str | None = None,
    status: str | None = None,
    location: str | None = None,
    limit: int = constants.SEARCH_DEFAULT,
    lang: Lang = "en",
) -> FacilityList:
    """Search Petrinex's register of oil and gas facilities in Alberta and Saskatchewan
    (about 163,000: batteries, gas plants, compressor stations, injection and disposal
    sites, terminals...) by name, ID, type, operator, status or legal location, with
    licence, licensee and operator.

    The register is rebuilt nightly. Alberta rows add orphan well flag, TIER aggregate and
    approved gas plant rates.
    Terms: non-commercial use, Crown copyright acknowledged; commercial use needs the
    Government of Alberta's consent.
    Use for: finding a facility's ID, operator or status before reading its volumes.
    Keywords: Petrinex, facility, battery, gas plant, compressor station, operator,
    licensee, licence, operational status, facility ID, Alberta, Saskatchewan, register.
    Mots-clés : Petrinex, installation, batterie, usine de traitement du gaz, station de compression,
    exploitant, titulaire, licence, statut opérationnel, identifiant d'installation,
    Alberta, Saskatchewan, registre.
    """
    return await client.search_facilities(
        jurisdiction=jurisdiction,
        query=query,
        facility_id=facility_id,
        facility_type=facility_type,
        operator=operator,
        status=status,
        location=location,
        limit=limit,
        lang=lang,
    )


@tool
async def petrinex_search_wells(
    jurisdiction: Literal["AB", "SK", "both"] = "both",
    well: str | None = None,
    query: str | None = None,
    facility_id: str | None = None,
    operator: str | None = None,
    status_fluid: str | None = None,
    status_mode: str | None = None,
    limit: int = constants.SEARCH_DEFAULT,
    lang: Lang = "en",
) -> WellList:
    """Search Petrinex's register of wells in Alberta and Saskatchewan (about 315,000
    well-to-facility links) by UWI, name, linked facility, operator or status (fluid,
    mode), with the facility each well reports to.

    well takes a UWI such as 100/01-01-008-16W4/00 or its start. Names exist for Alberta
    only. Fuller well fields (spud date, depth, pool) are not read.
    Terms: non-commercial use, Crown copyright acknowledged; commercial use needs the
    Government of Alberta's consent.
    Use for: finding a well's UWI, status, battery and operator, or a battery's wells.
    Keywords: Petrinex, well, UWI, well status, active well, suspended well, oil well, gas
    well, operator, battery, linked facility, Alberta, Saskatchewan.
    Mots-clés : Petrinex, puits, UWI, statut du puits, puits actif, puits suspendu, puits
    de pétrole, puits de gaz, exploitant, batterie, installation liée, Alberta,
    Saskatchewan.
    """
    return await client.search_wells(
        jurisdiction=jurisdiction,
        well=well,
        query=query,
        facility_id=facility_id,
        operator=operator,
        status_fluid=status_fluid,
        status_mode=status_mode,
        limit=limit,
        lang=lang,
    )
