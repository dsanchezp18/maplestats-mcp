"""MCP tools for Global Affairs Canada's international assistance projects (IATI files)."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.gac_aid import client, constants
from maplestats_mcp.modules.gac_aid.schemas import GacAidProject, GacAidSearchResult, GacAidSummary

Lang = Literal["en", "fr"]
Status = Literal["implementation", "finalisation", "closed"]
DateBasis = Literal["active", "started", "ended"]
YearBasis = Literal["fiscal", "calendar"]


@tool
async def gac_aid_search_projects(
    query: str | None = None,
    country: str | None = None,
    region: str | None = None,
    sector: str | None = None,
    status: Status | None = None,
    partner: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    date_basis: DateBasis = "active",
    sort: Literal["newest", "commitment", "disbursement"] = "newest",
    limit: int = constants.SEARCH_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> GacAidSearchResult:
    """Search Canada's international assistance (foreign aid) projects in Global Affairs
    Canada's Project Browser: about 8,900 projects, each with its executing partner,
    recipient countries, sectors, dates, total commitment and total disbursement in
    Canadian dollars (two separate figures, never added).

    query: whole words of the title or description, English or French. country: a name
    or ISO code ("Haiti", "HT"); region: a DAC region ("Africa, regional"); both together
    keep projects that list either. sector: a DAC purpose code (12220), a three-digit
    category (122) or words of its name. partner: words of the executing partner's name
    ("UNICEF"). start_year/end_year: calendar years the project was active in
    (date_basis 'started' or 'ended' for its start or end date). Under a country, region
    or sector filter each row adds the amount attributed to it: the project amount times
    the reported percentage. Page with offset (50 at most); totals cover every match.
    Use for: aid projects in a country or sector, what a partner runs, and a project
    number for gac_aid_get_project.
    Keywords: Global Affairs Canada, GAC, foreign aid, international assistance,
    development projects, Project Browser, IATI, humanitarian aid, recipient country,
    executing partner, ODA, official development assistance, CIDA.
    Mots-clés : Affaires mondiales Canada, AMC, aide internationale, aide au
    développement, aide étrangère, Banque de projets, IITA, aide humanitaire, pays
    bénéficiaire, partenaire d'exécution, APD, ACDI, projets de développement.
    """
    return await client.search_projects(
        query=query,
        country=country,
        region=region,
        sector=sector,
        status=status,
        partner=partner,
        start_year=start_year,
        end_year=end_year,
        date_basis=date_basis,
        sort=sort,
        limit=limit,
        offset=offset,
        lang=lang,
    )


@tool
async def gac_aid_get_project(
    project_id: str, year_basis: YearBasis = "fiscal", lang: Lang = "en"
) -> GacAidProject:
    """Get one Global Affairs Canada international assistance project by project number
    ("P006742001") or IATI identifier ("CA-3-P006742001"): title, description, status,
    dates, funding and executing organisations, recipient countries, regions and sectors
    with their percentages, policy markers, results, budgets and transactions by year.

    Commitments (IATI transaction type 2) and disbursements (type 3) are listed
    separately for each year, in Canadian dollars, with the value dates summed;
    disbursements are net of refunds. year_basis 'fiscal' (default) groups them by the
    April-to-March fiscal year, 'calendar' by calendar year. The amount beside a country,
    region or sector is the project amount times its percentage. Budgets and planned
    disbursements are plans, not money paid. Pipeline, cancelled and suspended projects
    are not published.
    Use for: what one aid project committed and paid out each year, who implements it,
    and how it is split among countries and sectors.
    Keywords: Global Affairs Canada, GAC, aid project, project number, Project Browser,
    IATI identifier, disbursements by year, commitment, executing agency, recipient
    country, sector percentage, project budget, results achieved, foreign aid.
    Mots-clés : Affaires mondiales Canada, AMC, projet d'aide, numéro de projet, Banque
    de projets, identifiant IITA, décaissements par année, engagement, agence
    d'exécution, pays bénéficiaire, budget du projet, résultats atteints, aide
    internationale.
    """
    return await client.get_project(project_id, year_basis=year_basis, lang=lang)


@tool
async def gac_aid_summarize(
    group_by: Literal["country", "sector", "year", "partner", "status"] = "country",
    query: str | None = None,
    country: str | None = None,
    region: str | None = None,
    sector: str | None = None,
    status: Status | None = None,
    partner: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    date_basis: DateBasis = "active",
    year_from: int | None = None,
    year_to: int | None = None,
    year_basis: YearBasis = "fiscal",
    sort: Literal["disbursement", "commitment", "projects"] = "disbursement",
    limit: int = constants.SUMMARY_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> GacAidSummary:
    """Total Canada's international assistance (Global Affairs Canada projects) by
    recipient country, sector, year, executing partner or status: for each row the sum
    of commitments and the sum of disbursements in Canadian dollars, two columns that
    are never added, and the number of projects.

    Filters are those of gac_aid_search_projects. year_from/year_to keep transactions
    dated in those years, and the projects that have one: fiscal years by default (2023
    is April 2023 to March 2024), calendar years with year_basis='calendar'. By country
    or sector, and under a country or sector filter, each project's amount is multiplied
    by the percentage reported for it, so rows add up to the total (to attributed_* under
    a filter) and nothing is counted twice; `measure` states exactly what was summed.
    Region rows are the part assigned to no single country.
    These are GAC's project files, not all official development assistance.
    Use for: aid to a country by year or sector, top recipient countries, largest
    partners, spending on a sector.
    Keywords: Global Affairs Canada, foreign aid by country, international assistance
    totals, aid spending, disbursements, commitments, top recipients, aid by sector,
    fiscal year, development assistance, ODA, humanitarian funding.
    Mots-clés : Affaires mondiales Canada, aide internationale par pays, total de
    l'aide, dépenses d'aide, décaissements, engagements, principaux bénéficiaires, aide
    par secteur, exercice financier, aide au développement, APD, financement
    humanitaire.
    """
    return await client.summarize(
        group_by=group_by,
        query=query,
        country=country,
        region=region,
        sector=sector,
        status=status,
        partner=partner,
        start_year=start_year,
        end_year=end_year,
        date_basis=date_basis,
        year_from=year_from,
        year_to=year_to,
        year_basis=year_basis,
        sort=sort,
        limit=limit,
        offset=offset,
        lang=lang,
    )
