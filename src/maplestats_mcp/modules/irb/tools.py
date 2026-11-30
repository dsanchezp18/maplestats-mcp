"""MCP tools for the IRB's Refugee Protection Division figures."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.irb import client
from maplestats_mcp.modules.irb.constants import ROWS_DEFAULT
from maplestats_mcp.modules.irb.schemas import RpdOutcomesResult, RpdQuartersResult, RpdTable

Lang = Literal["en", "fr"]


@tool
async def irb_list_quarters(lang: Lang = "en") -> RpdQuartersResult:
    """List the periods the Immigration and Refugee Board publishes for refugee claims.

    Use for: finding which calendar years have a Refugee Protection Division (RPD)
    claims table, how far the current year runs (year to date, with its last quarter
    and pending-as-of date), and which quarterly open-data snapshot files exist, with
    their file dates, languages, formats and links. Run it before
    irb_get_rpd_outcomes when the latest period matters. The files are cumulative
    since 2013 and carry the Open Government Licence - Canada; the yearly tables
    fall under the IRB's non-commercial terms. The French CSVs can be queried with
    the ckan_ DataStore tools.
    Keywords: IRB, Immigration and Refugee Board, Refugee Protection Division, RPD,
    refugee claims, asylum decisions, quarters, periods available, latest quarter,
    year to date, file dates, open data.
    Mots-clés : CISR, Commission de l'immigration et du statut de réfugié, Section de
    la protection des réfugiés, SPR, demandes d'asile, décisions, trimestres, périodes
    disponibles, dernier trimestre, année à ce jour, dates des fichiers, données
    ouvertes.
    """
    return await client.list_quarters(lang)


@tool
async def irb_get_rpd_outcomes(
    country: str | None = None,
    year: int | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    table: RpdTable = "claims",
    snapshot: str | None = None,
    limit: int = ROWS_DEFAULT,
    lang: Lang = "en",
) -> RpdOutcomesResult:
    """Get refugee claim outcomes at the Immigration and Refugee Board by country.

    Use for: Refugee Protection Division claims by country of alleged persecution and
    calendar year from 2013: referred, accepted, rejected, abandoned, withdrawn and
    other, total finalized, pending, and an acceptance rate labelled with its formula.
    The default table="claims" reads the IRB's web tables, the only source of those
    outcomes, under the IRB's non-commercial terms (commercial redistribution needs the
    Government of Canada's permission). table="decisions" reads the IRB's open-data
    files (positive, negative, other; Open Government Licence - Canada) as of
    `snapshot` ("2026Q2"). `country` is the published name in English or French or an
    ISO code ("Haiti", "Haïti", "HTI"); omit it for the national Total row, or "all"
    for every country. `year`, or `year_from`/`year_to`; default the latest year, which
    is a year to date and is named as partial. Totals say which quarters they cover.
    "--" is a number the IRB withheld, under 20 or one of 20 or more beside it: null
    with "--" in markers, never 0. For asylum claimants by month, see the ircc_monthly_
    tools.
    Keywords: refugee claims, asylum claims, acceptance rate, recognition rate,
    accepted, rejected, abandoned, withdrawn, pending claims, backlog, country of
    alleged persecution, IRB, RPD, refugee board decisions.
    Mots-clés : demandes d'asile, demandeurs d'asile, taux d'acceptation, accueillies,
    rejetées, désistements, retraits, demandes en instance, arriéré, pays de
    persécution, CISR, SPR, décisions sur le statut de réfugié, réfugiés.
    """
    return await client.get_rpd_outcomes(
        country, year, year_from, year_to, table, snapshot, limit, lang
    )
