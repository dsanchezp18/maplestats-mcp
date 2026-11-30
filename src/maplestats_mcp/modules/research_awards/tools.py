"""Research-council award tools (NSERC, SSHRC, CIHR open-data files)."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.research_awards import client, constants
from maplestats_mcp.modules.research_awards.constants import Council
from maplestats_mcp.modules.research_awards.schemas import (
    FilesResult,
    GroupBy,
    SearchResult,
    SummaryResult,
)

Lang = Literal["en", "fr"]


@tool
async def research_awards_list_files(
    council: Council | None = None,
    fiscal_year: int | None = None,
    lang: Lang = "en",
) -> FilesResult:
    """List the open-data files of NSERC, SSHRC and CIHR awards: years, kinds, sizes, dates.

    Use for: which fiscal years each granting council has published, and the
    files behind research_awards_search: awards (payments), co-applicants and
    partners as CSV for NSERC (1991 on) and SSHRC (1998 on), one XLSX workbook
    per year for CIHR (2000 on, plus a quarterly in-year workbook), and the
    column dictionaries. fiscal_year is the starting year (2025 is April 2025
    to March 2026); with it, NSERC and SSHRC sizes and dates are read from the
    councils' servers. Each row gives the download link and whether the search
    reads it. Open Government Licence - Canada.
    Keywords: research funding data files, NSERC open data, SSHRC open data,
    CIHR open data, granting councils, tri-agency, fiscal years available,
    award files, download links, data dictionary.
    Mots-clés : fichiers de données ouvertes, CRSNG, CRSH, IRSC, conseils
    subventionnaires, trois organismes, exercices disponibles, fichiers
    d'octrois, liens de téléchargement, dictionnaire de données.
    """
    return await client.list_files(council=council, fiscal_year=fiscal_year, lang=lang)


@tool
async def research_awards_search(
    councils: list[Council] | None = None,
    fiscal_year: int | None = None,
    fiscal_year_to: int | None = None,
    query: str | None = None,
    recipient: str | None = None,
    institution: str | None = None,
    province: str | None = None,
    program: str | None = None,
    discipline: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    award_id: str | None = None,
    include_team: bool = False,
    include_summary: bool = False,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> SearchResult:
    """Search NSERC, SSHRC and CIHR research grants and scholarships by researcher, topic, university.

    Use for: who received federal research funding: words of the
    project title or keywords (query), a researcher (recipient), a
    university (institution), province, program (name or code), research
    area (discipline), amount range, or one award_id. Without fiscal_year each
    council's latest full year is read; fiscal_year is the starting year (2024
    is April 2024 to March 2025), with fiscal_year_to for a range, at most 6
    council-year files a call; a large NSERC year may need a repeat call (it
    says so). One row per payment in a fiscal year: the amount is that year's
    instalment in nominal dollars, never the award's total, and a multi-year
    award recurs each year under its award_id (SSHRC before 2020 has only a
    key, `cle`, that can change). include_team adds
    co-applicants and partner organizations; include_summary the project
    summary (limit 10). Text filters match whole words, accents and case
    ignored. For grants and contributions of every federal department use
    disclosure_.
    Keywords: research grants, NSERC, SSHRC, CIHR, Discovery Grant, Insight
    Grant, Project Grant, scholarships, fellowships, principal investigator,
    professor funding, university research funding, co-applicants, partners.
    Mots-clés : subventions de recherche, CRSNG, CRSH, IRSC, subvention à la
    découverte, bourses d'études supérieures, chercheur principal,
    professeur, financement de la recherche universitaire, cocandidats,
    partenaires, octrois.
    """
    return await client.search(
        councils=councils,
        fiscal_year=fiscal_year,
        fiscal_year_to=fiscal_year_to,
        query=query,
        recipient=recipient,
        institution=institution,
        province=province,
        program=program,
        discipline=discipline,
        min_amount=min_amount,
        max_amount=max_amount,
        award_id=award_id,
        include_team=include_team,
        include_summary=include_summary,
        limit=limit,
        offset=offset,
        lang=lang,
    )


@tool
async def research_awards_summarize(
    group_by: GroupBy = "council",
    councils: list[Council] | None = None,
    fiscal_year: int | None = None,
    fiscal_year_to: int | None = None,
    query: str | None = None,
    recipient: str | None = None,
    institution: str | None = None,
    province: str | None = None,
    program: str | None = None,
    discipline: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    top_n: int = constants.GROUPS_DEFAULT,
    lang: Lang = "en",
) -> SummaryResult:
    """Total NSERC, SSHRC and CIHR research funding paid, by university, province, program or year.

    Use for: how much the granting councils paid and for how many awards,
    grouped by council, institution, province, program, research_area or
    fiscal_year, under the same filters as research_awards_search (title
    words, recipient, institution, province, program, discipline, amount
    range). Each group gives amount_paid (sum of the payments made in the
    fiscal years read, nominal dollars; instalments, never award totals),
    payment_rows and distinct_awards (award ids counted once across years;
    SSHRC before 2020 may count one twice). Without fiscal_year each council's
    latest full year is read; fiscal_year is the starting year; at most 6
    council-year files a call (a large NSERC year may need a repeat call).
    Programs and research areas are each council's own lists and are not
    merged. Groups are ranked by amount; top_n up to 200. For all federal
    grants and contributions use disclosure_.
    Keywords: research funding totals, top universities by research funding,
    NSERC funding by province, SSHRC funding by program, CIHR funding by
    institute, granting councils spending, awards count, tri-council
    funding, research dollars, ranking.
    Mots-clés : total du financement de la recherche, universités les plus
    financées, CRSNG par province, CRSH par programme, IRSC par institut,
    dépenses des conseils subventionnaires, nombre d'octrois, classement,
    fonds de recherche, trois conseils.
    """
    return await client.summarize(
        group_by=group_by,
        councils=councils,
        fiscal_year=fiscal_year,
        fiscal_year_to=fiscal_year_to,
        query=query,
        recipient=recipient,
        institution=institution,
        province=province,
        program=program,
        discipline=discipline,
        min_amount=min_amount,
        max_amount=max_amount,
        top_n=top_n,
        lang=lang,
    )
