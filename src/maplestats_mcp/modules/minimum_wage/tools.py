"""MCP tool for Canada's minimum wage rates since 1965 (ESDC, OGL - Canada)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.minimum_wage import client
from maplestats_mcp.modules.minimum_wage.schemas import MinimumWageRates


@tool
async def minimum_wage_get_rates(
    jurisdictions: list[str] | None = None,
    on_date: date | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 200,
    lang: Literal["en", "fr"] = "en",
) -> MinimumWageRates:
    """Get the general minimum wage of each province, territory and the federal jurisdiction.

    Use for: what the minimum wage is or was in a province, which has the
    highest or lowest, the date and size of each increase since 1965, and
    increases already announced. With no date, the rates in force today;
    `on_date` gives those in force that day; `start_date` and `end_date`
    give every change between them (end_date in the future includes
    announced ones). `jurisdictions` takes codes or names (AB, Ontario,
    federal); omit it for all fourteen. Dollars per hour, not adjusted for
    prices: divide by the CPI (table 18-10-0004) to compare years. Until
    the 1970s one date can hold several rates (women, men, urban, rural):
    read `applies_to`. `source_url` marks a rate ESDC's file lacks or
    misdates, taken from the province's own page; `conflicting` marks two
    rates the file does not tell apart.
    Keywords: minimum wage, lowest legal pay, hourly rate, wage floor,
    increase, raise, history, province, territory, federal, employment
    standards, labour law, ESDC.
    Mots-clés : salaire minimum, taux horaire, salaire horaire minimal,
    hausse, augmentation, historique, province, territoire, fédéral,
    normes du travail, normes d'emploi, EDSC.
    """
    return await client.get_rates(jurisdictions, on_date, start_date, end_date, limit, lang=lang)
