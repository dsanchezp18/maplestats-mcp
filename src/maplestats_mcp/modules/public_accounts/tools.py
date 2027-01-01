"""MCP tools for the Public Accounts transfer payments."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.public_accounts import client, constants
from maplestats_mcp.modules.public_accounts.schemas import (
    TransferPaymentSearchResult,
    TransferProgramList,
)

Lang = Literal["en", "fr"]


@tool
async def public_accounts_search_transfer_payments(
    recipient: str | None = None,
    department: str | None = None,
    program: str | None = None,
    province: str | None = None,
    fiscal_year: str | None = None,
    limit: int = constants.LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> TransferPaymentSearchResult:
    """Find what the federal government paid a recipient in transfer payments in a fiscal year.

    Use for: money actually paid to an organization, company, province or
    other government in one fiscal year (April to March), from the Public
    Accounts of Canada, since 2002-2003. Filter by words of the recipient,
    department or program, and by province (code; from 2018-2019).
    fiscal_year such as 2025-2026 (default: the latest). Largest first;
    total_amount covers every match. Payments under $100,000 are one
    unnamed line per program, marked grouped. For the value of a grant or
    contribution agreement use disclosure_search_grants; never add the two.
    Keywords: public accounts, transfer payments, payments by recipient,
    grants paid, contributions paid, who received federal money, subsidies,
    Receiver General, amount paid.
    Mots-clés : comptes publics, paiements de transfert, versements par
    bénéficiaire, subventions versées, contributions versées, qui a reçu
    des fonds fédéraux, receveur général, montant versé.
    """
    return await client.search_transfer_payments(
        recipient, department, program, province, fiscal_year, limit, offset, lang
    )


@tool
async def public_accounts_list_transfer_programs(
    department: str | None = None,
    program: str | None = None,
    fiscal_year: str | None = None,
    limit: int = constants.LIMIT_DEFAULT,
    offset: int = 0,
    lang: Lang = "en",
) -> TransferProgramList:
    """List federal transfer payment programs with what each spent in a fiscal year.

    Use for: the largest transfer programs of a year, one department's
    programs, or one program's total spending, from the Public Accounts of
    Canada since 2009-2010. Filter by words of the department or program;
    fiscal_year such as 2025-2026 (default: the latest). Largest first;
    total_expenditure covers every match. For who received the money use
    public_accounts_search_transfer_payments.
    Keywords: public accounts, transfer payment programs, program spending,
    total expenditure, grants and contributions programs, statutory
    transfers, equalization, health transfer, department programs.
    Mots-clés : comptes publics, programmes de paiements de transfert,
    dépenses par programme, dépenses totales, programmes de subventions et
    contributions, transferts législatifs, péréquation, transfert en santé.
    """
    return await client.list_transfer_programs(
        department, program, fiscal_year, limit, offset, lang
    )
