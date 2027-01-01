"""calc_deflate's rules: what a series' values are, the months each covers, the arithmetic.

real value = value × average index of the base ÷ average index of the value's own period, the
arithmetic of `maplestats deflate` in the Stata client (clients/stata: maplestats.ado and
Basis.java, whose patterns are copied here). Stata refuses a series that is not in current
dollars; here the caller decides what to deflate and the result warns.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date
from itertools import pairwise
from typing import Literal

from maplestats_mcp.modules.calc import compute
from maplestats_mcp.modules.calc.compute import Loaded
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.transform import (
    aggregate,
    frequency_name,
    parse_period,
    period_end,
    period_label,
    period_start,
)

Basis = Literal["current_dollars", "real", "percent", "index", "not_money", "unknown"]

_REAL = re.compile(
    r"constant (\(?\d{4}\)? )?(dollars|prices)|\d{4}\)? constant"
    r"|\b(dollars|prix)\b[^;]{0,40}\b(constants|encha[iî]n)"
    r"|chained[ -]\(?\d{4}|chained dollars|inflation-adjusted \(real\)"
    r"|\b(19|20)\d\d dollars(?! (and|or|to)\b)|dollars (de|du) (19|20)\d\d"
    r"|dollars, (19|20)\d\d\b(?! ?=)"
    r"|\bat (19|20)\d\d (\w+ )?prices|(?<!\d)(19|20)\d\d (constant )?prices\b"
    r"|\bprix (d[eu] (base|marché) )?(constants )?(de|du) (l'année )?(19|20)\d\d\b",
    re.IGNORECASE,
)
# What a title or a member says and a unit does not: "Real GDP", "Unadjusted - constant".
_REAL_NAME = re.compile(
    r"(?<!of )\breal (gross|net|gdp|domestic product|manufacturing)\b|real \(volume\)"
    r"|termes réels|valeur réelle|produit intérieur (brut )?(\(pib\) )?réel"
    r"|(^|; ?| - )constante?s?(?= ?(;|$))"
    r"|chained [^;]{0,20}volume|volume [^;]{0,20}en cha[iî]ne"
    r"|(?<!price and )\bvolume ind(ex|ices)|\bindices? de volume",
    re.IGNORECASE,
)
_CURRENT = re.compile(
    r"\bcurrent (\w+ )?(dollars?|prices?)\b|\b(dollars|prix)\b[^;]{0,40}\bcourants\b"
    r"|(^|; ?| - )(current|courante?s?)(?= ?(;|$))",
    re.IGNORECASE,
)
_BOTH = re.compile(r"\b(current|courants)\b", re.IGNORECASE)
_PERCENT = re.compile(r"percent|pourcent|%", re.IGNORECASE)
# Valet gives the commodity price index no unit, only its name (BCPI, IPPB in French).
_INDEX = re.compile(r"index|indice|= ?100|\b(bcpi|ippb)\b", re.IGNORECASE)
# 20-10-0005 gives its price index the unit "Dollars".
_PRICE_INDEX = re.compile(r"chained price index|indice fisher en cha[iî]ne des prix", re.IGNORECASE)
_VOLUME = re.compile(r"\bvolume\b", re.IGNORECASE)
_PRICE = re.compile(r"\b(price|prix)\b", re.IGNORECASE)
# "Poids de cent livres" is a hundredweight.
_MONEY = re.compile(r"dollar|\bcents?\b(?! (douze )?livres)|\$|\bcad\b|\busd\b", re.IGNORECASE)
# An exchange rate or a quantity per dollar names dollars but is not an amount of them.
_PER_DOLLAR = re.compile(
    r"\b(per|par) ([\w.,$']+ ){0,3}dollars?\b|per unit of foreign currency"
    r"|dollars? canadiens? par unité"
    r"|^(canadian dollars per|dollars canadiens par) (?!hundredweight|quintal|poids|metric|tonne"
    r"|kilogram|litre|hour|heure|person|capita|habitant|head|t[êe]te)",
    re.IGNORECASE,
)

# Frequency words (StatCan's and Valet's) -> the months a value covers. Days and weeks take
# the index of their month; a value every few years is that of one year.
_MONTHS = (
    (r"(business )?daily|quotidienne?|weekly|hebdomadaire|biweekly|aux 2 semaines", 0),
    (r"monthly|mensuel(le)?|occasional monthly|occasionnelle mensuelle", 1),
    (r"bimonthly|aux 2 mois", 2),
    (r"quarterly|trimestriel(le)?|occasional quarterly|occasionnelle trimestrielle", 3),
    (r"semi-annual|semestriel(le)?", 6),
    (r"annual(ly)?|yearly|annuel(le)?|every \d+ years|aux \d+ ans", 12),
)


def basis(series: Loaded) -> Basis:
    """What the unit, the members' names and the table's title say the values are."""
    unit, members = " ".join((series.info.unit or "").split()), series.info.label or ""
    title = series.table_title or ""
    if _PERCENT.search(unit) or series.rate:
        return "percent"
    if _PER_DOLLAR.search(unit):
        return "not_money"
    if _REAL.search(unit) or _constant(members):
        return "real"
    if _PRICE_INDEX.search(members):
        return "index"
    if _INDEX.search(unit) or (not unit and _INDEX.search(members)):
        about = members if _VOLUME.search(members) else title
        return "real" if _VOLUME.search(about) and not _PRICE.search(about) else "index"
    if unit and not _MONEY.search(unit):
        return "not_money"
    if not (_CURRENT.search(unit) or _CURRENT.search(members)) and _constant(title):
        # "In current and constant dollars" does not say which one a series is in.
        return "unknown" if _BOTH.search(title) else "real"
    return "current_dollars" if unit else "unknown"


def _constant(text: str) -> bool:
    return bool(_REAL.search(text) or _REAL_NAME.search(text))


def warning(series: Loaded, kind: Basis, lang: str) -> str | None:
    """The Stata client's warning for values not known to be current dollars, else None."""
    sid, unit = series.info.id, series.info.unit
    if kind == "current_dollars":
        return None
    if kind == "real":
        return pick(
            lang,
            f"{sid} is already in constant dollars or a volume: this takes out inflation twice",
            f"{sid} est déjà en dollars constants ou un volume : ceci retire l'inflation deux fois",
        )
    if kind == "unknown":
        return pick(
            lang,
            f"the unit of {sid} is unknown: check that it is in current dollars",
            f"l'unité de {sid} est inconnue : vérifiez qu'elle est en dollars courants",
        )
    return pick(
        lang,
        f"{sid} is not an amount of money" + (f" (unit: {unit})" if unit else ""),
        f"{sid} n'est pas un montant d'argent" + (f" (unité : {unit})" if unit else ""),
    )


def months_covered(series: Loaded, lang: str) -> int:
    """The months each value covers; 0 for days and weeks."""
    if series.info.periods_per_year:
        return 12 // series.info.periods_per_year
    word = series.info.frequency.strip()
    for pattern, months in _MONTHS:
        if re.fullmatch(pattern, word, re.IGNORECASE):
            return months
    days = [day for day, _ in series.points]
    if days and all((day.month, day.day) == (1, 1) for day in days):
        return 12
    gaps = sorted((b - a).days for a, b in pairwise(days))
    if gaps and gaps[len(gaps) // 2] <= 16:
        return 0
    raise compute.error(
        lang,
        f"How long a period each value of {series.info.id} covers is not known, so no price "
        "index can be matched to it. Fix: read more periods (start, end or a larger latest_n).",
        f"La durée de la période de chaque valeur de {series.info.id} est inconnue : aucun "
        "indice de prix ne peut y être apparié. Solution : lisez plus de périodes (start, end "
        "ou un latest_n plus grand).",
    )


def base_period(base: str, lang: str) -> tuple[date, int]:
    """(first day, periods per year) of a base such as 2020, 2020-Q1 or 2020-01."""
    try:
        first, ppy = parse_period(base)
    except ValueError:
        first, ppy = date.min, None
    if ppy is None:
        raise compute.error(
            lang,
            f"base={base!r}: write a year, a quarter or a month, such as 2020, 2020-Q1 or 2020-01.",
            f"base={base!r} : écrivez une année, un trimestre ou un mois, comme 2020, 2020-Q1 "
            "ou 2020-01.",
        )
    return first, ppy


def index_by_period(index: Loaded, ppy: int, lang: str) -> dict[date, float | None]:
    """The index's average over each whole period; None for one it does not fully cover."""
    source = index.info.periods_per_year
    if source is not None and (source < ppy or source % ppy):
        raise compute.error(
            lang,
            f"The price index {index.info.id} is {frequency_name(source)}: it has no value for "
            f"each {frequency_name(ppy)} period. Fix: use a price index published more often, "
            "such as the monthly Consumer Price Index (the default), or a longer base.",
            f"L'indice de prix {index.info.id} est de fréquence {frequency_name(source, 'fr')} : "
            f"il n'a pas de valeur pour chaque période de fréquence {frequency_name(ppy, 'fr')}. "
            "Solution : utilisez un indice publié plus souvent, comme l'Indice des prix à la "
            "consommation mensuel (par défaut), ou une base plus longue.",
        )
    return dict(aggregate(index.points, source, ppy, "average", lang)[0])


def base_average(index: Loaded, base: str, lang: str) -> float:
    first, ppy = base_period(base, lang)
    value = index_by_period(index, ppy, lang).get(first)
    if value is None or value <= 0:
        raise compute.error(
            lang,
            f"The price index {index.info.id} does not cover all of the base {base}. Fix: "
            "choose a base whose every month is published.",
            f"L'indice de prix {index.info.id} ne couvre pas toute la base {base}. Solution : "
            "choisissez une base dont tous les mois sont publiés.",
        )
    return value


def rows(
    series: Loaded, index: Loaded, at_base: float, lang: str
) -> list[tuple[str, date, float | None, float | None, float | None]]:
    """(period, its day, value, average index, real value) for each published value."""
    months = months_covered(series, lang)
    ppy = 12 // (months or 1)
    averages = index_by_period(index, ppy, lang)
    out = []
    for day, value in series.points:
        level = averages.get(period_start(day, ppy))
        real = value * at_base / level if value is not None and level and level > 0 else None
        shown = period_label(period_start(day, ppy), ppy) if months else day.isoformat()
        out.append((shown, day, value, level, real))
    return out


def span(all_series: Sequence[Loaded], base: str, lang: str) -> tuple[date, date]:
    """The days the index must cover: the base, and every year the series touch."""
    first, ppy = base_period(base, lang)
    days = [day for s in all_series for day, _ in s.points]
    return (
        min([first, *(date(d.year, 1, 1) for d in days)]),
        max([period_end(first, ppy), *(date(d.year, 12, 31) for d in days)]),
    )
