"""Tables and members behind the profile. Every id was read from WDS metadata on 2027-01-01."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from maplestats_mcp.modules.city.schemas import AreaLevel, IndicatorKey

MAX_CITIES = 6

# Where names and codes come from: every municipality (census subdivision, 7-digit code),
# every CMA and CA (3-digit code), and the 2021 Census table whose Geography dimension
# lists each CMA's and CA's municipalities under it.
MUNICIPALITIES = 17100155
METROS = 17100148
MEMBERSHIP = 98100003

GEO_MUNICIPALITY = 5
GEO_CMA = 503
GEO_CA = 504
GEO_UCR_CMA = 35  # the crime tables' own level for a CMA
GEO_POLICE = 25

# Names people use that no table has.
ALIASES = {"quebec city": "quebec", "ville de quebec": "quebec", "fort mcmurray": "wood buffalo"}


@dataclass(frozen=True)
class Indicator:
    key: IndicatorKey
    level: AreaLevel
    table: int
    # The members after Geography, each with the start of its English name: a table whose
    # members were renumbered must fail, never give another figure under this label.
    members: tuple[tuple[int, str], ...]
    unit: tuple[str, str]
    en: str
    fr: str
    period: Callable[[date], str]
    # Member of the standard error, in the place of the estimate's.
    error_members: tuple[tuple[int, str], ...] | None = None
    canada: bool = True
    points: bool = False  # compared by subtraction (a rate), not in percent


def _year(d: date) -> str:
    return str(d.year)


def _income_year(d: date) -> str:
    return str(d.year - 1)  # the 2021 Census asks for 2020 income


DOLLARS = ("dollars", "dollars")
PERSONS = ("persons", "personnes")
PERCENT = ("percent", "pour cent")
INDEX = ("index, Canada 2006 = 100", "indice, Canada 2006 = 100")

_HOUSEHOLD = (
    (1, "Total"),
    (1, "Total"),
    (2, "Median total income of households ($) (2020)"),
)
_RATE = (5, "Unemployment rate")

INDICATORS: tuple[Indicator, ...] = (
    Indicator(
        "population",
        "municipality",
        MUNICIPALITIES,
        (),
        PERSONS,
        "Population, July 1",
        "Population au 1er juillet",
        lambda d: f"{d.year}-07-01",
        canada=False,
    ),
    Indicator(
        "population",
        "metropolitan_area",
        METROS,
        ((1, "Total"), (1, "All ages")),
        PERSONS,
        "Population, July 1",
        "Population au 1er juillet",
        lambda d: f"{d.year}-07-01",
        canada=False,
    ),
    Indicator(
        "median_household_income",
        "municipality",
        98100060,
        _HOUSEHOLD,
        DOLLARS,
        "Median household income, before tax",
        "Revenu médian des ménages, avant impôt",
        _income_year,
    ),
    Indicator(
        "median_household_income",
        "metropolitan_area",
        98100061,
        _HOUSEHOLD,
        DOLLARS,
        "Median household income, before tax",
        "Revenu médian des ménages, avant impôt",
        _income_year,
    ),
    Indicator(
        "median_family_income",
        "metropolitan_area",
        11100009,
        ((9, "Median total income, all families"),),
        DOLLARS,
        "Median census family income, before tax",
        "Revenu médian des familles de recensement, avant impôt",
        _year,
    ),
    Indicator(
        "rent_two_bedroom",
        "metropolitan_area",
        34100133,
        ((1, "Apartment structures of three units and over"), (3, "Two bedroom units")),
        DOLLARS,
        "Average monthly rent, two-bedroom apartment (buildings of 3+ units)",
        "Loyer mensuel moyen, appartement de deux chambres (immeubles de 3 logements et plus)",
        lambda d: f"{d.year}-10",
        canada=False,
    ),
    Indicator(
        "unemployment_rate",
        "metropolitan_area",
        14100459,
        (_RATE, (1, "Estimate"), (1, "Seasonally adjusted")),
        PERCENT,
        "Unemployment rate, 3-month average, seasonally adjusted",
        "Taux de chômage, moyenne de 3 mois, désaisonnalisé",
        lambda d: d.isoformat()[:7],
        error_members=(_RATE, (2, "Standard error of estimate"), (1, "Seasonally adjusted")),
        points=True,
    ),
    Indicator(
        "crime_severity_index",
        "metropolitan_area",
        35100026,
        ((1, "Crime severity index"),),
        INDEX,
        "Crime severity index",
        "Indice de gravité de la criminalité",
        _year,
    ),
)

# The same index for one police service, a table per province or region.
POLICE_TABLES = {
    **dict.fromkeys(("10", "11", "12", "13"), 35100186),
    "24": 35100187,
    "35": 35100188,
    "46": 35100189,
    "47": 35100061,
    "48": 35100190,
    "59": 35100063,
    **dict.fromkeys(("60", "61", "62"), 35100064),
}


def police_indicator(table: int) -> Indicator:
    return Indicator(
        "crime_severity_index",
        "police_service",
        table,
        ((1, "Crime severity index"),),
        INDEX,
        "Crime severity index",
        "Indice de gravité de la criminalité",
        _year,
        canada=False,
    )


# Words a police table adds to tell two municipalities of one name apart.
POLICE_TYPE_WORDS = {
    "CY": ("city",),
    "C": ("city",),
    "DM": ("district", "township"),
    "TP": ("township",),
}

PROVINCES: dict[str, tuple[str, ...]] = {
    "Newfoundland and Labrador": ("nl", "nfld", "terre neuve et labrador", "newfoundland"),
    "Prince Edward Island": ("pe", "pei", "ile du prince edouard"),
    "Nova Scotia": ("ns", "nouvelle ecosse"),
    "New Brunswick": ("nb", "nouveau brunswick"),
    "Quebec": ("qc", "pq", "que"),
    "Ontario": ("on", "ont"),
    "Manitoba": ("mb", "man"),
    "Saskatchewan": ("sk", "sask"),
    "Alberta": ("ab", "alta"),
    "British Columbia": ("bc", "colombie britannique"),
    "Yukon": ("yt", "yk"),
    "Northwest Territories": ("nt", "nwt", "territoires du nord ouest"),
    "Nunavut": ("nu",),
}
