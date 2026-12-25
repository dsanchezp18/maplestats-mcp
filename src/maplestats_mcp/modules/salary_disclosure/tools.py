"""MCP tools for provincial public-sector salary disclosures (BC, Alberta, Ontario)."""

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
    """List the public-sector salary disclosures: provinces, years, thresholds, licence.

    Use for: which provincial pay disclosures exist and which years each
    covers, before searching or summarizing: the page and licence to cite,
    the listing threshold (BC $75,000 and Ontario $100,000, never indexed;
    Alberta's set each year), each year's file link and last update, the row
    count, whether rows carry names (Alberta's file has none), Ontario's
    sectors, and the role categories MapleStats infers from titles. BC years
    are fiscal (FYE N: April N-1 to March N); Alberta and Ontario years are
    calendar years. jurisdiction: 'bc', 'ab' or 'on' (omit for all).
    Keywords: salary disclosure, sunshine list, public sector salaries,
    public service pay, $100,000 list, $75,000 list, public accounts,
    salary files, government employees, licence.
    Mots-clés : divulgation des salaires, liste des traitements, salaires du
    secteur public, rémunération de la fonction publique, liste des
    100 000 $, comptes publics, fichiers de salaires, fonctionnaires,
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
    include_names: bool = False,
    employer: str | None = None,
    lang: Lang = "en",
) -> SalarySearchResult:
    """Search public-sector salary disclosures: BC, Alberta and Ontario's sunshine list.

    Use for: who is paid how much in a provincial public sector: BC's public
    service over $75,000 ('bc', FYE2007 on), Alberta's government employees
    over its yearly threshold ('ab', 2019 on, no names), Ontario's sunshine
    list over $100,000 ('on', 2021 on: hospitals, school boards,
    universities, municipalities, ministries). Filter by name (words in any
    order; not 'ab'), position_title words ('Deputy Minister', 'nurse'),
    employer words (Ontario employer, Alberta ministry), inferred_category
    (MapleStats' grouping from titles; not 'on'), pay range and years
    (fiscal_year, or fiscal_year_from and fiscal_year_to: BC's fiscal year
    end, else the calendar year). Each row: year, name, title, employer,
    sector, amount, benefits (Alberta: severance too). Sort by amount
    (default), name (not 'on') or year; limit up to 100, page with offset
    (Ontario to 10,000 rows). Rows leave names out unless include_names=true,
    which name and sort by name need. Counts and medians: salary_summarize.
    Keywords: sunshine list, public sector salaries, government employee pay,
    highest paid, salary disclosure, earnings over $100,000, deputy minister
    salary, executive pay, public servants.
    Mots-clés : liste des traitements, salaires du secteur public,
    rémunération des fonctionnaires, mieux payés, divulgation des salaires,
    plus de 100 000 $, salaire de sous-ministre, rémunération des cadres,
    employés de l'État.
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
        employer=employer,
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
    employer: str | None = None,
    lang: Lang = "en",
) -> SalarySummary:
    """Summarize public-sector salary disclosures by year, sector, role or salary band.

    Use for: how many people in a provincial public sector are on the pay
    list and what they earn: per group the count, total, median, mean,
    minimum and maximum, for BC ('bc'), Alberta ('ab') or Ontario's sunshine
    list ('on'). group_by fiscal_year (default), sector (Ontario's sector,
    Alberta's ministry) or fiscal_year_and_sector, inferred_category or
    fiscal_year_and_category (MapleStats' grouping of titles; not 'on'), or
    the pay distribution: salary_band or fiscal_year_and_salary_band, bands
    of band_width dollars (default 10000). Filter by title words, employer
    words, category, pay range and years (BC's fiscal year end, else the
    calendar year). Ontario's figures are computed by its search service,
    with estimated medians. BC's and Ontario's bars are nominal and never
    indexed, so part of the growth in headcount is wage inflation: deflate
    with CPI from wds_ (table 18-10-0005-01). Rows behind a figure:
    salary_search.
    Keywords: sunshine list trends, number of employees over $100,000,
    median salary, average pay, salary distribution, salary bands, public
    sector compensation by sector, school board and municipal pay.
    Mots-clés : évolution de la liste des traitements, nombre d'employés
    au-dessus de 100 000 $, salaire médian, salaire moyen, répartition des
    salaires, tranches de salaire, rémunération du secteur public par
    secteur, paie des conseils scolaires.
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
        employer=employer,
        lang=lang,
    )
