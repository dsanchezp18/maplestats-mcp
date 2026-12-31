"""OSFI financial return tools (open.canada.ca DataStore)."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.osfi import client, constants
from maplestats_mcp.modules.osfi.schemas import DataPointList, Industry, ReturnData, ReturnList


@tool
async def osfi_list_returns(
    industry: Industry | None = None,
    query: str | None = None,
    lang: Literal["en", "fr"] = "en",
) -> ReturnList:
    """List the OSFI financial returns (regulatory filings) that can be queried.

    Returns each return's return_id (e.g. banks:M4 balance sheet, banks:P3 income,
    banks:BA capital, banks:LR leverage, life:LF1, property_casualty:PC2), frequency,
    first period and default industry total. Filter by industry or by words.

    Use for: finding which OSFI filing holds a bank or insurer figure.

    Keywords: OSFI, financial returns, regulatory filings, banks, insurers, trust
    companies, balance sheet, capital adequacy, leverage, income statement.

    Mots-clés : BSIF, relevés financiers, déclarations réglementaires, banques,
    assureurs, sociétés de fiducie, bilan, fonds propres, levier, état des revenus.
    """
    return await client.list_returns(industry, query, lang)


@tool
async def osfi_search_data_points(
    return_id: str,
    query: str | None = None,
    institution: str | None = None,
    period: str | None = None,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    lang: Literal["en", "fr"] = "en",
) -> DataPointList:
    """Find the data point addresses (line items) of one OSFI return by words.

    Lists what an industry total (or a given institution) reported in the newest
    period, or in `period` (2024-03 monthly, 2024-Q3 quarterly), keeping labels with
    every word of `query`, e.g. "total assets". Pass data_point to osfi_get_data.

    Use for: looking up the code of a balance sheet, income or capital line before
    reading its values.

    Keywords: OSFI, data point address, line item, total assets, mortgage loans,
    deposits, CET1 ratio, impaired loans, bank balance sheet.

    Mots-clés : BSIF, adresse de point de données, poste, total de l'actif, prêts
    hypothécaires, dépôts, ratio CET1, prêts douteux, bilan bancaire.
    """
    return await client.search_data_points(return_id, query, institution, period, limit, lang)


@tool
async def osfi_get_data(
    return_id: str,
    data_point: str | list[str],
    institution: str | None = None,
    start: str | None = None,
    end: str | None = None,
    latest_n: int | None = None,
    lang: Literal["en", "fr"] = "en",
) -> ReturnData:
    """Values filed with OSFI by Canadian banks and insurers, by line item and period.

    Rows of ref_date, institution, data_point, label and value. institution is a full
    name or OSFI Id ("Royal Bank of Canada"), "all" for every filer, or omitted for
    the industry total (e.g. Total All Banks). Use latest_n for the newest periods, or
    start and end (2024, 2024-03 monthly, 2024-Q3 fiscal quarter). Refuses more than
    1,000 rows. OSFI's files state no unit: say so with the figures. The newest month of
    a total can be incomplete: see flag.

    Use for: bank assets, loans, mortgages, deposits, capital and leverage ratios,
    income; insurer premiums, claims and capital tests.

    Keywords: OSFI, bank assets, mortgages, deposits, CET1, leverage ratio, net income,
    insurance premiums, LICAT, MCT, Royal Bank, TD.

    Mots-clés : BSIF, actif des banques, prêts hypothécaires, dépôts, fonds propres,
    ratio de levier, revenu net, primes d'assurance, TSAV, TCM, Banque Royale.
    """
    return await client.get_data(return_id, data_point, institution, start, end, latest_n, lang)
