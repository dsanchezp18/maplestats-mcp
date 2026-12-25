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
    """Estimate how prices rose for one household: renters, owners with or without a
    mortgage, or the user's own spending. An estimate, not the published figure.

    Use for: "my personal inflation", or comparing renters with homeowners. Give
    `household` for a typical one (Survey of Household Spending), or `spending`, a list of
    {category, amount} in dollars for what the user pays now, all per month or all per
    year; categories left out count as zero. Ask for mortgage interest, not the whole
    payment. `trend_months` (up to 60) adds the same basket's earlier months. Returns the
    12-month change beside the official one, what each category adds and the formula. For
    the country's own headline use statcan_indicators_get_indicators. The amounts given
    are sent to this server to be computed.
    Keywords: personal calculator, my own spending, household budget, renters, homeowners,
    tenure, cost of my basket, how much more I pay.
    Mots-clés : calculatrice personnelle, mes dépenses, budget du ménage, locataires,
    propriétaires, mode d'occupation, mon panier, combien je paie de plus.
    """
    return await client.personal_index(
        household=household, spending=spending, trend_months=trend_months, lang=lang
    )
