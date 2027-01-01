"""The city_ tool."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.city import client
from maplestats_mcp.modules.city.schemas import CityProfile


@tool
async def city_profile(cities: list[str], lang: Literal["en", "fr"] = "en") -> CityProfile:
    """Profile one Canadian city, or compare up to six: population, income, rent,
    unemployment and crime in one call.

    Use for: "compare Edmonton and Calgary", "what is Halifax like", "which city has
    cheaper rent and less crime". `cities` takes names ("Edmonton"), names with a province
    ("Windsor, ON") or census codes; the first is the base of `vs_first`. Each row is one
    figure with its period, table and quality flag, and `area_level` says whether it
    covers the municipality, the metropolitan area or a police service: never compare rows
    of different levels. A figure that is not published says why in `missing`.
    Unemployment and the metropolitan crime index exist for the larger areas only. For a
    neighbourhood, or another topic, use the census profile or search_tools.
    Keywords: city profile, compare cities, city comparison, moving to, cost of living,
    municipality, metropolitan area, CMA, side by side.
    Mots-clés : profil de ville, comparer des villes, comparaison de villes, déménager,
    coût de la vie, municipalité, région métropolitaine, RMR, côte à côte.
    """
    return await client.city_profile(cities, lang=lang)
