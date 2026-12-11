"""MCP tools for provincial public-sector salary disclosures (BC first)."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.salary_disclosure import client, constants
from maplestats_mcp.modules.salary_disclosure.categories import InferredCategory
from maplestats_mcp.modules.salary_disclosure.constants import JurisdictionKey
from maplestats_mcp.modules.salary_disclosure.schemas import (
    GroupBy,
    SalaryDisclosureList,
    SalarySearchResult,
    SalarySummary,
    SortOrder,
)

Lang = Literal["en", "fr"]


@tool
async def salary_list_disclosures(
    jurisdiction: JurisdictionKey | None = None,
    lang: Lang = "en",
) -> SalaryDisclosureList:
    """List the public-sector salary disclosure files: jurisdictions, fiscal years, licence.

    Use for: which provincial pay disclosures exist and which fiscal years
    each covers, before searching or summarizing: the dataset page and
    licence to cite, the listing threshold ($75,000 for BC, nominal and never
    indexed), each year's file link, size and last update, whether the year
    has position titles, the row count once the file has been read, and the
    role categories MapleStats infers from titles. A fiscal year FYE N runs
    April 1, N-1 to March 31, N. jurisdiction: 'bc' (omit for all).
    Keywords: salary disclosure, public sector salaries, public service pay,
    $75,000 list, fiscal years, public accounts, salary files, government
    employees, sunshine list, licence.
    Mots-clés : divulgation des salaires, salaires du secteur public,
    rémunération de la fonction publique, liste des 75 000 $, exercices
    financiers, comptes publics, fichiers de salaires, fonctionnaires,
    traitements, licence.
    """
    return await client.list_disclosures(jurisdiction, lang=lang)


@tool
async def salary_search(
    jurisdiction: JurisdictionKey = "bc",
    fiscal_year: int | None = None,
    fiscal_year_from: int | None = None,
    fiscal_year_to: int | None = None,
    name: str | None = None,
    position_title: str | None = None,
    inferred_category: InferredCategory | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    sort: SortOrder = "amount_desc",
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    include_names: bool = True,
    lang: Lang = "en",
) -> SalarySearchResult:
    """Search BC public service salaries over $75,000 by name, position title, year and pay.

    Use for: who in the BC public service is paid $75,000 or more and how
    much: a person by name (words in any order, as published 'Last, First'),
    a job by words of its position title ('Crown Counsel', 'Deputy
    Minister', 'nurse'), an inferred_category (MapleStats' grouping from
    title keywords, not published by BC), a pay range (min_amount,
    max_amount, CAD) and fiscal years (fiscal_year, or fiscal_year_from and
    fiscal_year_to, as the year end: 2025 is April 2024 to March 2025;
    default every year from 2007). Each row: fiscal year, name, title,
    inferred category, gross salary. Sort by amount (default, highest
    first), name or year; limit up to 100, page with offset;
    include_names=false leaves names out (null). No ministry field;
    FYE2007-2008 have no titles. Counts and medians by year:
    salary_summarize.
    Keywords: public service salaries, government employee pay, salary
    disclosure, highest paid, earnings over $75,000, public servants,
    position title, deputy minister salary, BC government wages.
    Mots-clés : salaires de la fonction publique, rémunération des
    fonctionnaires, divulgation des salaires, mieux payés, plus de 75 000 $,
    titre de poste, salaire de sous-ministre, employés de l'État, paie du
    gouvernement de la C.-B.
    """
    return await client.search(
        jurisdiction,
        fiscal_year=fiscal_year,
        fiscal_year_from=fiscal_year_from,
        fiscal_year_to=fiscal_year_to,
        name=name,
        position_title=position_title,
        inferred_category=inferred_category,
        min_amount=min_amount,
        max_amount=max_amount,
        sort=sort,
        limit=limit,
        offset=offset,
        include_names=include_names,
        lang=lang,
    )


@tool
async def salary_summarize(
    jurisdiction: JurisdictionKey = "bc",
    group_by: GroupBy = "fiscal_year",
    fiscal_year: int | None = None,
    fiscal_year_from: int | None = None,
    fiscal_year_to: int | None = None,
    position_title: str | None = None,
    inferred_category: InferredCategory | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    band_width: int = constants.BAND_WIDTH_DEFAULT,
    lang: Lang = "en",
) -> SalarySummary:
    """Summarize BC public service salaries over $75,000 by year, role or salary band.

    Use for: how many BC public servants are paid $75,000 or more and what
    they earn: per group the count, total, median, mean, minimum and maximum
    gross salary, by fiscal_year (default: every year from FYE2007, one row
    per year), by inferred_category (MapleStats' grouping of position titles
    by keywords, not published by BC), fiscal_year_and_category, or the pay
    distribution: salary_band (or fiscal_year_and_salary_band), bands of
    band_width dollars (default 10000) from band_from up to band_to.
    Filter by title words, category, pay range and fiscal years (year end:
    2025 is April 2024 to March 2025). The $75,000 bar is nominal and never indexed, so part of
    the growth in headcount is wage inflation: deflate with CPI from wds_
    (table 18-10-0005-01) before comparing years. No ministry field;
    FYE2007-2008 have no titles. Rows behind a figure: salary_search.
    Keywords: public sector salary trends, number of employees over
    $75,000, median salary, average pay, salary distribution, histogram,
    salary bands, salary by occupation, public service compensation, BC
    government wages.
    Mots-clés : évolution des salaires du secteur public, nombre d'employés
    au-dessus de 75 000 $, salaire médian, salaire moyen, répartition des
    salaires, histogramme, tranches de salaire, salaires par profession,
    rémunération de la fonction publique, fonctionnaires de la C.-B.
    """
    return await client.summarize(
        jurisdiction,
        group_by=group_by,
        fiscal_year=fiscal_year,
        fiscal_year_from=fiscal_year_from,
        fiscal_year_to=fiscal_year_to,
        position_title=position_title,
        inferred_category=inferred_category,
        min_amount=min_amount,
        max_amount=max_amount,
        band_width=band_width,
        lang=lang,
    )
