"""The cpi_ tool."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.cpi import client
from maplestats_mcp.modules.cpi.schemas import Household, PersonalInflation, SpendingItem


@tool
async def cpi_personal_index(
    household: Household | None = None,
    spending: list[SpendingItem] | None = None,
    trend_months: int = 1,
    lang: Literal["en", "fr"] = "en",
) -> PersonalInflation:
    """Estimate inflation for renters, for owners with or without a mortgage, or for the
    user's own spending, beside the official CPI (Canada).

    Use for: personal inflation, "is my inflation higher than the CPI?", or comparing
    renters with homeowners. Give `household` for a typical one (Survey of Household
    Spending), or `spending`, a list of {category, amount} in dollars for what the user
    pays now, all per month or all per year; categories left out count as zero. Ask for
    mortgage interest, not the whole payment. `trend_months` (up to 60) adds the same
    basket's rate in earlier months. Returns the 12-month rate, the official one, what
    each category adds and the formula. It is a MapleStats estimate: for Canada's
    inflation itself use the official CPI tools. The amounts given are sent to this server
    to be computed.
    Keywords: personal inflation calculator, my own spending, household budget, renters,
    homeowners, tenure, cost of my basket, cost of living.
    Mots-clés : calculatrice d'inflation personnelle, mes dépenses, budget du ménage,
    locataires, propriétaires, mode d'occupation, mon panier, coût de la vie.
    """
    return await client.personal_index(
        household=household, spending=spending, trend_months=trend_months, lang=lang
    )
