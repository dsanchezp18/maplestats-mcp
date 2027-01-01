"""Transformations MapleStats computes on a published time series.

Pure functions: published levels in, computed values out, with the formula
and unit written next to them. Used by the StatCan WDS and SDMX tools and
the Bank of Canada observation tool; the reproduce_code scripts apply the
same formulas (reproduce/builders.py).

Rules every caller relies on:

- A missing level gives a missing result (None), never 0.
- Lags are calendar periods, not rows: year-over-year compares a period
  with the same period a year earlier, found by date, so a gap in the
  data cannot shift the comparison onto another period.
- Percent change of a series that is already a percentage or a rate
  (an unemployment rate, a bond yield) is misleading; for such series the
  change is given in percentage points instead, and the result says so.
- Differences are in the series' own units as published (StatCan values
  are unscaled, so a difference is in the unit its scalar factor names);
  percent changes and indexes do not depend on the scale.
- A moving average is trailing (the period and the window - 1 before it,
  found by date) and null when any of them is missing: a gap never gives a
  shorter window. It is in the series' own unit, rates included.
- `window` with a change (diff, pct_change, yoy_*, annualized_pct_change)
  smooths the change: the change is computed first, then the same trailing
  average is taken over the computed values (null if any is null), and the
  history fetched covers both the lag and the window.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import pairwise
from typing import Any, Literal

from pydantic import BaseModel, Field

from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.fr_typography import lang_error
from maplestats_mcp.shared.i18n import pick

Transform = Literal[
    "level",
    "diff",
    "pct_change",
    "yoy_diff",
    "yoy_pct_change",
    "annualized_pct_change",
    "index",
    "moving_average",
]
Frequency = Literal["monthly", "quarterly", "annual"]
Aggregation = Literal["average", "sum", "end_of_period"]

PERIODS_PER_YEAR: dict[str, int] = {"monthly": 12, "quarterly": 4, "annual": 1}
_FREQUENCY_NAMES = {
    12: ("monthly", "mensuelle"),
    6: ("bimonthly", "aux deux mois"),
    4: ("quarterly", "trimestrielle"),
    2: ("semi-annual", "semestrielle"),
    1: ("annual", "annuelle"),
}
_PERIOD_WORDS = {
    12: ("months", "mois"),
    6: ("two-month periods", "périodes de deux mois"),
    4: ("quarters", "trimestres"),
    2: ("half-years", "semestres"),
    1: ("years", "années"),
}
# A percent change of a percentage or rate becomes a change in percentage points.
_POINTS_INSTEAD = {
    "pct_change": "diff",
    "yoy_pct_change": "yoy_diff",
    "annualized_pct_change": "diff",
}
_NEEDS_CALENDAR = {"yoy_diff", "yoy_pct_change", "annualized_pct_change", "moving_average"}
# Changes `window` can smooth. Not index: a moving average of an index (base =
# the raw level over index_base, so the base period is no longer 100) and an
# index of the moving average (base = the smoothed level, which reaches back
# before index_base) are both defensible and differ, so neither is guessed.
_SMOOTHABLE = ("diff", "pct_change", "yoy_diff", "yoy_pct_change", "annualized_pct_change")
# Ten years of months: a longer moving average is a trend, not a smoothing,
# and only multiplies the history fetched.
MAX_WINDOW = 120
# Daily data: a month whose first or last observation is further than this
# from the month's edge was cut by the requested window (or is still running).
# Sparser data (weekly) widens it to one observation's spacing less a day.
_EDGE_DAYS = 4


@dataclass(frozen=True)
class TransformRequest:
    """A tool's transform arguments, passed together to the code that fetches and computes."""

    transform: Transform = "level"
    frequency: Frequency | None = None
    aggregation: Aggregation = "average"
    index_base: str | None = None
    window: int | None = None

    @property
    def active(self) -> bool:
        return (
            self.transform != "level"
            or self.frequency is not None
            or bool(self.index_base)
            or self.window is not None
        )

    def check(self, lang: str = "en") -> None:
        """Reject a bad `window` before any history is fetched for it."""
        check_window(self.transform, self.window, lang)


class TransformedPoint(BaseModel):
    period: str = Field(
        description="The period: 2026-09 (month), 2026-Q3, 2026-S2, 2026, or a date for daily data."
    )
    ref_date: date = Field(description="First day of the period (the date itself for daily data).")
    level: float | None = Field(
        description=(
            "The level the value is computed from: as published, or the aggregate named in "
            "`aggregation`. Null when missing."
        )
    )
    value: float | None = Field(
        description="Computed by MapleStats with `formula`; null when an input is missing."
    )


class TransformedSeries(BaseModel):
    """Values computed by MapleStats from the published levels (which stay in the
    tool's own observations, unchanged)."""

    requested_transform: str = Field(description="The transform asked for.")
    transform: str = Field(
        description=(
            "The transform applied: differs from requested_transform only when a percent change "
            "was asked of a percentage or rate (then a percentage-point difference; see notes)."
        )
    )
    frequency: str = Field(description="Frequency of the points (after any aggregation).")
    periods_per_year: int | None = Field(
        default=None,
        description="12 monthly, 4 quarterly, 1 annual...; null for daily, weekly or irregular.",
    )
    source_periods_per_year: int | None = Field(
        default=None, description="Periods per year of the series as published."
    )
    aggregation: str | None = Field(
        default=None,
        description="How published values were combined into each period, if they were.",
    )
    window: int | None = Field(
        default=None,
        description=(
            "Periods in each trailing moving average: of the levels (transform moving_average) "
            "or of the computed changes."
        ),
    )
    formula: str = Field(description="Exactly how each value was computed.")
    unit: str = Field(description="Unit of `value`.")
    notes: list[str] = Field(default_factory=list)
    points: list[TransformedPoint]


def _span_words(ppy: int) -> tuple[str, str]:
    """Words for a span of periods: "3 years", "sur 3 ans" (not "années")."""
    en, fr = _PERIOD_WORDS[ppy]
    return en, "ans" if ppy == 1 else fr


def _error(lang: str, en: str, fr: str) -> InvalidInput:
    return lang_error(InvalidInput, lang, en, fr)


def smooths(transform: str, window: int | None) -> bool:
    """Whether `window` averages a computed change rather than the levels."""
    return window is not None and transform in _SMOOTHABLE


def check_window(transform: str, window: int | None, lang: str = "en") -> None:
    """`window` (2 to MAX_WINDOW) is required by transform='moving_average',
    smooths a change, and goes with nothing else."""
    if transform == "moving_average":
        if window is None or not 2 <= window <= MAX_WINDOW:
            raise _error(
                lang,
                f"transform='moving_average' needs window, the number of periods averaged, "
                f"from 2 to {MAX_WINDOW} (e.g. window=3 with frequency='annual' for a 3-year "
                "moving average).",
                f"transform='moving_average' exige window, le nombre de périodes de la moyenne, "
                f"de 2 à {MAX_WINDOW} (p. ex. window=3 avec frequency='annual' pour une moyenne "
                "mobile sur 3 ans).",
            )
    elif window is None:
        return
    elif transform == "index":
        raise _error(
            lang,
            "window does not apply to transform='index': averaging the index and indexing the "
            "average give different values (100 falls on a different base), so MapleStats does "
            "not pick one. Use transform='moving_average' with window for the smoothed levels.",
            "window ne s'applique pas à transform='index' : la moyenne mobile de l'indice et "
            "l'indice de la moyenne mobile diffèrent (la base 100 n'est pas la même), et "
            "MapleStats ne choisit pas à votre place. Utilisez transform='moving_average' avec "
            "window pour les niveaux lissés.",
        )
    elif transform not in _SMOOTHABLE:
        raise _error(
            lang,
            "window applies to transform='moving_average' (average of the levels) or to a change "
            "(diff, pct_change, yoy_diff, yoy_pct_change, annualized_pct_change), which it "
            "averages.",
            "window s'applique à transform='moving_average' (moyenne des niveaux) ou à une "
            "variation (diff, pct_change, yoy_diff, yoy_pct_change, annualized_pct_change), "
            "dont il fait la moyenne.",
        )
    elif not 2 <= window <= MAX_WINDOW:
        raise _error(
            lang,
            f"window, the number of periods averaged, must be from 2 to {MAX_WINDOW} (e.g. "
            "transform='yoy_pct_change', frequency='annual', window=3 for the 3-year moving "
            "average of yearly inflation).",
            f"window, le nombre de périodes de la moyenne, doit aller de 2 à {MAX_WINDOW} (p. "
            "ex. transform='yoy_pct_change', frequency='annual', window=3 pour la moyenne "
            "mobile sur 3 ans de l'inflation annuelle).",
        )


# Periods -----------------------------------------------------------------------

_PERIOD = re.compile(r"^(\d{4})(?:-(?:(\d{2})(?:-(\d{2}))?|([QSW])(\d{1,2})))?$")


def parse_period(text: str) -> tuple[date, int | None]:
    """(first day, periods per year) of a period written 2026, 2026-07, 2026-Q3,
    2026-S2, 2026-W12 or 2026-07-15. Periods per year is None for a day or a week.
    Raises ValueError for anything else."""
    match = _PERIOD.match(text.strip())
    if not match:
        raise ValueError(text)
    year = int(match.group(1))
    month, day, kind, number = match.group(2), match.group(3), match.group(4), match.group(5)
    if day:
        return date(year, int(month), int(day)), None
    if month:
        return date(year, int(month), 1), 12
    if kind == "Q" and 1 <= int(number) <= 4:
        return date(year, 3 * int(number) - 2, 1), 4
    if kind == "S" and 1 <= int(number) <= 2:
        return date(year, 6 * int(number) - 5, 1), 2
    if kind == "W":
        return date.fromisocalendar(year, int(number), 1), None
    if kind is None:
        return date(year, 1, 1), 1
    raise ValueError(text)


def period_start(day: date, ppy: int) -> date:
    months = 12 // ppy
    return date(day.year, (day.month - 1) // months * months + 1, 1)


def shift_months(day: date, months: int) -> date:
    """The first of the month `months` after (or before, if negative) `day`'s month."""
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def period_end(start: date, ppy: int) -> date:
    return shift_months(start, 12 // ppy) - timedelta(days=1)


def period_label(start: date, ppy: int | None) -> str:
    if ppy is None:
        return start.isoformat()
    if ppy == 1:
        return f"{start.year}"
    if ppy == 4:
        return f"{start.year}-Q{(start.month - 1) // 3 + 1}"
    if ppy == 2:
        return f"{start.year}-S{(start.month - 1) // 6 + 1}"
    return f"{start.year}-{start.month:02d}"


def _key(start: date, ppy: int) -> int:
    return start.year * ppy + (start.month - 1) // (12 // ppy)


def frequency_name(ppy: int | None, lang: str = "en") -> str:
    if ppy in _FREQUENCY_NAMES:
        en, fr = _FREQUENCY_NAMES[ppy]
        return pick(lang, en, fr)
    return pick(lang, "daily, weekly or irregular", "quotidienne, hebdomadaire ou irrégulière")


def infer_periods_per_year(days: Sequence[date]) -> int | None:
    """Periods per year from the spacing of the dates (median gap); None for
    daily, weekly or too few dates."""
    ordered = sorted(set(days))
    gaps = sorted((b - a).days for a, b in pairwise(ordered))
    if not gaps:
        return None
    gap = gaps[len(gaps) // 2]
    for ppy, low, high in ((12, 27, 32), (6, 58, 63), (4, 88, 93), (2, 180, 185), (1, 364, 367)):
        if low <= gap <= high:
            return ppy
    return None


# History a transform needs ---------------------------------------------------------


def lag_periods(transform: str, ppy: int | None, window: int | None = None) -> int:
    """How many periods before the first returned one the transform reads: its
    lag, plus window - 1 when `window` averages the computed changes."""
    smoothing = max((window or 1) - 1, 0) if smooths(transform, window) else 0
    if transform in ("diff", "pct_change", "annualized_pct_change"):
        return 1 + smoothing
    if transform in ("yoy_diff", "yoy_pct_change"):
        return (ppy or 0) + smoothing
    if transform == "moving_average":
        return max((window or 1) - 1, 0)
    return 0


def extra_months(
    transform: str, out_ppy: int | None, *, aggregating: bool, window: int | None = None
) -> int:
    """Months of history to fetch before the requested window: the lag, plus
    one output period so the first aggregated period is complete."""
    if out_ppy is None:
        return 1 if transform != "level" else 0  # a daily series' previous observation
    months = lag_periods(transform, out_ppy, window) * (12 // out_ppy)
    return months + (12 // out_ppy if aggregating else 0)


def source_periods_needed(
    latest_n: int,
    transform: str,
    source_ppy: int | None,
    out_ppy: int | None,
    window: int | None = None,
) -> int:
    """Source periods to request so that `latest_n` output periods can be computed."""
    lag = lag_periods(transform, out_ppy, window)
    if source_ppy is None or out_ppy is None:
        return latest_n + lag
    ratio = source_ppy // out_ppy
    # ratio - 1 more: the latest output period may not be complete yet.
    return (latest_n + lag) * ratio + ratio - 1


# "Rate per 100,000 population", "Taux pour 100 000 habitants": a count per head.
_PER_POPULATION = re.compile(
    r"\b(?:per|pour)\s+(?:10{0,2}[,\s]?000(?:[,\s]?000)?|million)\b", re.IGNORECASE
)


# Vital rates StatCan gives the bare unit "Rate" with no "per N" in the title: 13-10-0418's
# age-specific and total fertility rates are per 1,000 women and per woman (seen live
# 2026-12-31), which only the table's footnotes say.
_VITAL_RATE = re.compile(
    r"\b(?:fertility|birth|death|mortality) rates?\b|\bf[ée]condit[ée]\b|"
    r"\btaux de (?:natalit[ée]|mortalit[ée])",
    re.IGNORECASE,
)


def is_rate_unit(text: str | None, title: str | None = None) -> bool:
    """Whether a unit names a percentage or a rate in percent.

    Matched against StatCan's uom descriptions (getCodeSets, checked
    2026-10-27: 239 Percent, 242 Percentage, 243-246 Percentage of ...,
    396 Percentage point, 431 Average percentage, 257 Rate, 358 Basis
    points) and Valet's metadata.unit ("Percent", "Pourcentage"). Rates per
    1,000 or 100,000 people are counts per head, not percentages, and keep
    their percent change. StatCan also gives them the bare unit "Rate" (crime
    rates, 35-10-0177) and to fertility rates: only the series' `title` says what
    they are.
    """
    if not text:
        return False
    folded = text.strip().lower()
    return bool(
        re.search(r"percent|pourcent|\bbasis points?\b|points de base|^%$", folded)
        or (
            folded in ("rate", "taux")
            and not _PER_POPULATION.search(title or "")
            and not _VITAL_RATE.search(title or "")
        )
    )


# StatCan's uom codes for the units above, for when the code sets that name them cannot be
# read (same check, 2026-10-27).
RATE_UOM_CODES = frozenset({"239", "242", "243", "244", "245", "246", "257", "358", "396", "431"})
_BARE_RATE_CODE = "257"


def is_rate_series(unit: str | None, uom_code: Any, title: str | None) -> bool:
    """is_rate_unit for a StatCan series, by its unit's code when the unit has no name."""
    if unit is None and str(uom_code) in RATE_UOM_CODES:
        unit = "Rate" if str(uom_code) == _BARE_RATE_CODE else "Percent"
    return is_rate_unit(unit, title)


_INDEX_UNIT = re.compile(r"=\s*100\b|\bindex\b|\bindice\b", re.IGNORECASE)
_ANNUAL_RATE = re.compile(r"\bat annual rates?\b|\btaux annuels?\b|\bsaar\b", re.IGNORECASE)
# "Rate", "Rates per 1,000 population" (StatCan uom 267), "Age-standardized rate per ..."
_RATE_WORD = re.compile(r"\b(?:rates?|taux)\b", re.IGNORECASE)
# Valet's "Canadian dollars per US dollar" and StatCan's "... per Canadian dollar".
_EXCHANGE_UNIT = re.compile(
    r"canadian dollars per (?!capita|person|head)|dollars? per canadian dollar|"
    r"per unit of foreign currency|dollars canadiens par (?!habitant|personne|t[êe]te)",
    re.IGNORECASE,
)
# Valet gives the commodity price index (M.BCPI, A.BCPI) no unit at all; only its label
# says it is an index (checked 2026-12-31).
_INDEX_TITLE = re.compile(r"\b(?:BCPI|IPPB)\b|\bprice index\b|\bindice des prix\b", re.IGNORECASE)


def _is_index(unit: str | None, title: str | None) -> bool:
    if unit:
        return bool(_INDEX_UNIT.search(unit))
    return bool(_INDEX_TITLE.search(title or ""))


# Aggregation ----------------------------------------------------------------------


def is_annual_rate(unit: str | None, title: str | None) -> bool:
    return bool(_ANNUAL_RATE.search(f"{unit or ''} {title or ''}"))


def adds_up(rate_unit: bool, unit: str | None, title: str | None) -> bool:
    """Whether the values of several periods can be summed into a total."""
    return not (
        rate_unit
        or is_annual_rate(unit, title)
        or _is_index(unit, title)
        or _RATE_WORD.search(unit or "")
        or _EXCHANGE_UNIT.search(unit or "")
    )


def check_sum(rate_unit: bool, unit: str | None, title: str | None, lang: str) -> None:
    """Refuse aggregation='sum' for values that do not add up over time.

    Twelve unemployment rates of 6.5 made "78 Percent", and four quarters of GDP at annual
    rates four times the year's GDP, with nothing said (review of 2026-12-24).
    """
    if adds_up(rate_unit, unit, title):
        return
    if is_annual_rate(unit, title):
        what = "is at annual rates (each value is already a year's worth)"
        what_fr = "est au taux annuel (chaque valeur représente déjà une année)"
    elif _is_index(unit, title):
        what, what_fr = "is an index", "est un indice"
    else:
        what, what_fr = "is a rate or a percentage", "est un taux ou un pourcentage"
    raise _error(
        lang,
        f"aggregation='sum' would give a wrong figure: this series {what}. Fix: use "
        "aggregation='average'.",
        f"aggregation='sum' donnerait un chiffre faux : cette série {what_fr}. Solution : "
        "utilisez aggregation='average'.",
    )


def _clean(points: Sequence[tuple[date, float | None]]) -> list[tuple[date, float | None]]:
    """Sorted by date, NaN as missing."""
    return sorted(
        ((d, None if v is None or math.isnan(v) else float(v)) for d, v in points),
        key=lambda point: point[0],
    )


def _edge_days(days: Sequence[date]) -> int:
    """How far from a period's edge its first or last observation may be.

    Weekly data's last observation of a complete month can sit six days from its end, and
    a quarter's (1 October) 91 days from the year's, so the tolerance follows the spacing.
    """
    gaps = sorted((b - a).days for a, b in pairwise(days))
    if not gaps:
        return _EDGE_DAYS
    usual = gaps[len(gaps) // 2]
    # Quarters are 90 to 92 days long, months 28 to 31: allow the longest.
    return max(_EDGE_DAYS, usual + 1 if usual > 27 else usual - 1)


def aggregate(
    points: Sequence[tuple[date, float | None]],
    source_ppy: int | None,
    target_ppy: int,
    method: Aggregation,
    lang: str = "en",
) -> tuple[list[tuple[date, float | None]], set[date]]:
    """(one level per target period, the periods left missing because incomplete).

    From monthly, quarterly or semi-annual data a period needs every one of
    its sub-periods, each with a value; otherwise it is None. From daily or
    weekly data the observations present are combined (a business day with no
    trading has no row), and a first or last period the data only partly
    cover is None. So is one with a hole much longer than the usual spacing, and,
    for a sum, one with a missing value: what is left out would lower it.
    """
    points = _clean(points)
    if source_ppy is not None and (source_ppy < target_ppy or source_ppy % target_ppy):
        raise _error(
            lang,
            f"A {frequency_name(source_ppy)} series cannot be aggregated to "
            f"{frequency_name(target_ppy)}.",
            f"Une série {frequency_name(source_ppy, 'fr')} ne peut pas être agrégée en "
            f"fréquence {frequency_name(target_ppy, 'fr')}.",
        )
    groups: dict[date, list[tuple[date, float | None]]] = {}
    for day, value in points:
        groups.setdefault(period_start(day, target_ppy), []).append((day, value))
    if not groups:
        return [], set()
    first_day, last_day = points[0][0], points[-1][0]
    # Weekly data's last observation of a complete month can sit six days
    # from its end, so the edge tolerance follows the usual spacing.
    gaps = sorted((b[0] - a[0]).days for a, b in pairwise(points))
    edge_days = _edge_days([d for d, _ in points])
    hole_days = max(2 * _EDGE_DAYS, 3 * gaps[len(gaps) // 2]) if gaps else 0
    holes = [(a, b) for (a, _), (b, _) in pairwise(points) if (b - a).days > hole_days]
    starts = list(groups)
    out: list[tuple[date, float | None]] = []
    incomplete: set[date] = set()
    for start, members in groups.items():
        values: list[float]
        if source_ppy is not None:
            expected = source_ppy // target_ppy
            if len({period_start(d, source_ppy) for d, _ in members}) < expected:
                incomplete.add(start)
                out.append((start, None))
                continue
            if any(v is None for _, v in members):
                out.append((start, None))
                continue
            values = [v for _, v in members if v is not None]
        else:
            cut_start = start == starts[0] and (first_day - start).days > edge_days
            cut_end = (
                start == starts[-1] and (period_end(start, target_ppy) - last_day).days > edge_days
            )
            values = [v for _, v in members if v is not None]
            end = period_end(start, target_ppy)
            in_hole = any(
                (min(b, end) - max(a, start)).days > edge_days
                for a, b in holes
                if a < end and b > start
            )
            if cut_start or cut_end or in_hole:
                incomplete.add(start)
                out.append((start, None))
                continue
            if not values or (method == "sum" and len(values) < len(members)):
                out.append((start, None))
                continue
        if method == "sum":
            level = math.fsum(values)
        elif method == "end_of_period":
            level = values[-1]
        else:
            level = math.fsum(values) / len(values)
        out.append((start, level))
    return out, incomplete


# Transforms -----------------------------------------------------------------------


def _base_value(
    levels: list[tuple[date, float | None]], base: str, ppy: int | None, lang: str
) -> float:
    try:
        base_start, base_ppy = parse_period(base)
    except ValueError as exc:
        raise _error(
            lang,
            f"index_base {base!r} is not a period: use 2020, 2020-Q1, 2020-01 or 2020-01-15.",
            f"index_base {base!r} n'est pas une période : utilisez 2020, 2020-Q1, 2020-01 ou "
            "2020-01-15.",
        ) from exc
    if base_ppy is None:
        base_end = base_start
    else:
        base_end = period_end(base_start, base_ppy)
        if ppy is not None and base_ppy > ppy:
            raise _error(
                lang,
                f"index_base {base!r} is shorter than one period of this "
                f"{frequency_name(ppy)} series; use a whole period or a year.",
                f"index_base {base!r} est plus court qu'une période de cette série "
                f"{frequency_name(ppy, 'fr')} ; utilisez une période entière ou une année.",
            )
    inside = [v for d, v in levels if base_start <= d <= base_end]
    expected = (ppy // base_ppy) if (ppy is not None and base_ppy is not None) else None
    present = [v for v in inside if v is not None]
    # Daily and weekly data have no fixed count: they must reach both ends of the base, or
    # the average of its last weeks passes for the base period's.
    days = [d for d, _ in levels if base_start <= d <= base_end]
    edge_days = _edge_days([d for d, _ in levels])
    partial = (
        ppy is None
        and base_ppy is not None
        and bool(days)
        and ((days[0] - base_start).days > edge_days or (base_end - days[-1]).days > edge_days)
    )
    if (
        not present
        or len(present) < len(inside)
        or (expected and len(present) < expected)
        or partial
    ):
        raise _error(
            lang,
            f"index_base {base!r} has no complete data in this series: pick a period it covers "
            "(the tool fetches back to it).",
            f"index_base {base!r} n'a pas de données complètes dans cette série : choisissez une "
            "période qu'elle couvre (l'outil remonte jusqu'à elle).",
        )
    return math.fsum(present) / len(present)


def _formula(
    transform: str,
    ppy: int | None,
    *,
    index_base: str | None,
    aggregation: str | None,
    source_ppy: int | None,
    window: int | None = None,
    lang: str,
) -> str:
    lag = ppy if transform in ("yoy_diff", "yoy_pct_change") else 1
    smoothing = smooths(transform, window)

    def mean(var: str) -> str:
        span = window or 2
        terms = [f"{var}_{{t-{k}}}" for k in range(span - 1, 0, -1)] + [f"{var}_t"]
        if span > 4:  # mean(x_{t-11}, ..., x_{t-1}, x_t)
            terms = [terms[0], "...", *terms[-2:]]
        return f"mean({', '.join(terms)})"

    expressions = {
        "level": "x_t",
        "diff": "x_t - x_{t-1}",
        "pct_change": "100 * (x_t / x_{t-1} - 1)",
        "yoy_diff": f"x_t - x_{{t-{lag}}}",
        "yoy_pct_change": f"100 * (x_t / x_{{t-{lag}}} - 1)",
        "annualized_pct_change": f"100 * ((x_t / x_{{t-1}})^{ppy} - 1)",
        "index": "100 * x_t / x_base",
        "moving_average": mean("x"),
    }
    name = f"moving_average_{window}" if transform == "moving_average" else transform
    if smoothing and ppy is not None:
        # The change is y; the value is the trailing mean of y.
        en, fr = _span_words(ppy)
        text_en = (
            f"Computed by MapleStats: moving average over {window} {en} of {name} = "
            f"{mean('y')}, y_t = {expressions[transform]}"
        )
        text_fr = (
            f"Calculé par MapleStats : moyenne mobile sur {window} {fr} de {name} = "
            f"{mean('y')}, y_t = {expressions[transform]}"
        )
    else:
        text_en = f"Computed by MapleStats: {name} = {expressions[transform]}"
        text_fr = f"Calculé par MapleStats : {name} = {expressions[transform]}"
    if ppy is not None:
        en, fr = _PERIOD_WORDS[ppy]
        text_en += f", t in {en}"
        text_fr += f", t en {fr}"
    elif transform != "level":
        text_en += ", t-1 = the previous observation"
        text_fr += ", t-1 = l'observation précédente"
    if transform in ("yoy_diff", "yoy_pct_change"):
        text_en += " (the same period a year earlier, matched by date)"
        text_fr += " (la même période un an plus tôt, appariée par date)"
    if transform == "index":
        text_en += f", x_base = average level over {index_base}"
        text_fr += f", x_base = niveau moyen sur {index_base}"
    if transform == "moving_average":
        text_en += " (trailing, periods matched by date; null if any of them is missing)"
        text_fr += " (moyenne passée, périodes appariées par date ; nulle s'il en manque une)"
    if smoothing:
        text_en += "; the mean is trailing, periods matched by date, null if any y is missing"
        text_fr += " ; moyenne passée, périodes appariées par date, nulle s'il manque un y"
    if aggregation:
        target_en, source_en = frequency_name(ppy), frequency_name(source_ppy)
        target_fr, source_fr = frequency_name(ppy, "fr"), frequency_name(source_ppy, "fr")
        method_en = {"average": "average", "sum": "sum", "end_of_period": "last value"}[aggregation]
        method_fr = {"average": "moyenne", "sum": "somme", "end_of_period": "dernière valeur"}[
            aggregation
        ]
        text_en += f"; x = {method_en} of the {source_en} values in each {target_en} period"
        text_fr += (
            f" ; x = {method_fr} des valeurs (fréquence {source_fr}) de chaque période "
            f"(fréquence {target_fr})"
        )
    return pick(lang, text_en, text_fr)


def _compute(transform: str, current: float | None, lagged: float | None, ppy: int | None):
    if current is None or lagged is None:
        return None
    if transform in ("diff", "yoy_diff"):
        return current - lagged
    # From a negative base the ratio flips the sign: -100 to -50 would read as a
    # 50% fall. A percent change is only defined from a positive level.
    if lagged <= 0:
        return None
    ratio = current / lagged
    if transform == "annualized_pct_change":
        if ratio < 0 or ppy is None:
            return None
        return 100 * (ratio**ppy - 1)
    return 100 * (ratio - 1)


def _trailing_mean(
    levels: list[tuple[date, float | None]],
    values: Sequence[float | None],
    window: int,
    ppy: int,
) -> list[float | None]:
    """Each period's mean of `values` over it and the window - 1 periods before
    it, found by date; None when any of them is missing or absent."""
    by_key = {_key(d, ppy): v for (d, _), v in zip(levels, values, strict=True)}
    out: list[float | None] = []
    for d, _ in levels:
        span = [by_key.get(_key(d, ppy) - k) for k in range(window)]
        present = [v for v in span if v is not None]
        out.append(math.fsum(present) / window if len(present) == window else None)
    return out


def _running_period(
    points: Sequence[tuple[date, float | None]], source_ppy: int | None, out_ppy: int | None
) -> date | None:
    """The output period the source data end inside (still running, or the series
    stopped there): the last source date falls before its last sub-period.

    None for daily or weekly data, whose fetch is counted in observations and
    whose partial periods are left as they were (null).
    """
    if not points or source_ppy is None or out_ppy is None or source_ppy == out_ppy:
        return None
    last = points[-1][0]
    start = period_start(last, out_ppy)
    last_sub = shift_months(start, 12 // out_ppy - 12 // source_ppy)
    return start if period_start(last, source_ppy) < last_sub else None


def _nulled_by(
    levels: list[tuple[date, float | None]],
    bases: list[float | None],
    returned: list[date],
    test: Callable[[float], bool],
    window: int | None,
    ppy: int | None,
    smoothing: bool,
) -> bool:
    """Whether a returned value is null because its base passed `test` (0, or negative):
    its own change, or for a smoothed change, one inside its window."""
    hit = {
        d
        for (d, v), base in zip(levels, bases, strict=True)
        if v is not None and base is not None and test(base)
    }
    if not hit:
        return False
    if smoothing and window is not None and ppy is not None:
        keys = {_key(d, ppy) for d in hit}
        return any(_key(d, ppy) - k in keys for d in returned for k in range(window))
    return any(d in hit for d in returned)


def transform_series(
    points: Sequence[tuple[date, float | None]],
    *,
    source_ppy: int | None,
    transform: Transform = "level",
    frequency: Frequency | None = None,
    aggregation: Aggregation = "average",
    index_base: str | None = None,
    window: int | None = None,
    rate_unit: bool = False,
    units: str | None = None,
    title: str | None = None,
    window_start: date | None = None,
    window_end: date | None = None,
    latest_n: int | None = None,
    lang: str = "en",
) -> TransformedSeries:
    """Levels (date, value) to computed values, trimmed to the requested window.

    `points` must reach back far enough for the lag (see extra_months and
    source_periods_needed); a period whose lagged level is not there gets None.
    """
    points = _clean(points)
    out_ppy = PERIODS_PER_YEAR[frequency] if frequency else source_ppy
    notes: list[str] = []
    incomplete: set[date] = set()
    if frequency:
        if source_ppy is not None and out_ppy is not None and out_ppy > source_ppy:
            raise _error(
                lang,
                f"frequency={frequency!r} is finer than this {frequency_name(source_ppy)} "
                "series; MapleStats only aggregates to a lower frequency.",
                f"frequency={frequency!r} est plus fine que cette série "
                f"{frequency_name(source_ppy, 'fr')} ; MapleStats agrège seulement vers une "
                "fréquence plus basse.",
            )
        assert out_ppy is not None
        if aggregation == "sum" and out_ppy != source_ppy:
            check_sum(rate_unit, units, title, lang)
        levels, incomplete = aggregate(points, source_ppy, out_ppy, aggregation, lang)
    else:
        levels = [(period_start(d, out_ppy) if out_ppy else d, v) for d, v in points]
    if index_base and transform != "index":
        raise _error(
            lang,
            "index_base only applies to transform='index'.",
            "index_base ne s'applique qu'à transform='index'.",
        )
    check_window(transform, window, lang)

    applied: str = transform
    if rate_unit and transform in _POINTS_INSTEAD:
        applied = _POINTS_INSTEAD[transform]
        unit_text = f" ({units})" if units else ""
        notes.append(
            pick(
                lang,
                f"This series is already a percentage or rate{unit_text}, so a percent change of "
                f"it would be misleading: {transform} was computed as {applied}, the change in "
                "percentage points."
                + (" It is not annualized." if transform == "annualized_pct_change" else ""),
                f"Cette série est déjà un pourcentage ou un taux{unit_text} ; une variation en "
                f"pourcentage serait trompeuse : {transform} a été calculé comme {applied}, la "
                "variation en points de pourcentage."
                + (" Elle n'est pas annualisée." if transform == "annualized_pct_change" else ""),
            )
        )
    smoothing = smooths(applied, window)
    if (applied in _NEEDS_CALENDAR or smoothing) and out_ppy is None:
        asked = f"transform={transform!r}" + (f" with window={window}" if smoothing else "")
        asked_fr = f"transform={transform!r}" + (f" avec window={window}" if smoothing else "")
        raise _error(
            lang,
            f"{asked} needs a monthly, quarterly or annual series; this one is "
            "daily, weekly or irregular. Add frequency='monthly' (or quarterly, annual) to "
            "aggregate it first.",
            f"{asked_fr} exige une série mensuelle, trimestrielle ou annuelle ; "
            "celle-ci est quotidienne, hebdomadaire ou irrégulière. Ajoutez "
            "frequency='monthly' (ou quarterly, annual) pour l'agréger d'abord.",
        )
    if transform == "index" and not index_base:
        raise _error(
            lang,
            "transform='index' needs index_base, the period set to 100 (e.g. 2020 or 2020-01).",
            "transform='index' exige index_base, la période ramenée à 100 (p. ex. 2020 ou "
            "2020-01).",
        )

    values: list[float | None]
    # The level each percent change divides by, to say which values a zero or
    # negative base left null (None where there is no base).
    bases: list[float | None] = [None] * len(levels)
    if applied == "level":
        values = [v for _, v in levels]
    elif applied == "index":
        assert index_base is not None
        base = _base_value(levels, index_base, out_ppy, lang)
        values = [None if v is None or base == 0 else 100 * v / base for _, v in levels]
    elif applied == "moving_average":
        assert window is not None and out_ppy is not None  # check_window, _NEEDS_CALENDAR
        values = _trailing_mean(levels, [v for _, v in levels], window, out_ppy)
    elif out_ppy is None:
        # Empty levels must give empty values: a lone leading None would make the
        # strict zip below raise when a window holds no observations.
        bases = [None] * min(len(levels), 1) + [levels[i - 1][1] for i in range(1, len(levels))]
        values = [None] * min(len(levels), 1) + [
            _compute(applied, levels[i][1], bases[i], None) for i in range(1, len(levels))
        ]
    else:
        by_key = {_key(d, out_ppy): v for d, v in levels}
        lag = lag_periods(applied, out_ppy)
        bases = [by_key.get(_key(d, out_ppy) - lag) for d, _ in levels]
        values = [
            _compute(applied, v, base, out_ppy) for (_, v), base in zip(levels, bases, strict=True)
        ]
        if smoothing:
            assert window is not None
            values = _trailing_mean(levels, values, window, out_ppy)

    rows = list(zip(levels, values, strict=True))
    if window_start is not None:
        first = period_start(window_start, out_ppy) if out_ppy else window_start
        rows = [r for r in rows if r[0][0] >= first]
    if window_end is not None:
        rows = [r for r in rows if r[0][0] <= window_end]
    dropped: str | None = None
    if latest_n is not None:
        running = _running_period(points, source_ppy, out_ppy) if frequency else None
        if running is not None and rows and rows[-1][0][0] == running:
            # source_periods_needed fetched extra source periods for the output period
            # the data end inside; latest_n counts complete periods, so that one is left
            # out rather than returned null in place of the last complete period. A
            # period cut by a gap is not this one and stays, null.
            dropped = period_label(running, out_ppy)
            rows = rows[:-1]
        rows = rows[-latest_n:] if latest_n > 0 else []
    if applied in ("pct_change", "yoy_pct_change", "annualized_pct_change"):
        returned = [d for (d, _), _ in rows]
        if _nulled_by(levels, bases, returned, lambda b: b == 0, window, out_ppy, smoothing):
            notes.append(
                pick(
                    lang,
                    "A percent change from a level of 0 is undefined and left null.",
                    "Une variation en pourcentage à partir d'un niveau nul est indéfinie et "
                    "laissée nulle.",
                )
            )
        if _nulled_by(levels, bases, returned, lambda b: b < 0, window, out_ppy, smoothing):
            notes.append(
                pick(
                    lang,
                    "A percent change from a negative level is undefined and left null; "
                    "transform='diff' (or 'yoy_diff') gives the change in the series' own units.",
                    "Une variation en pourcentage à partir d'un niveau négatif est indéfinie et "
                    "laissée nulle ; transform='diff' (ou 'yoy_diff') donne la variation dans "
                    "les unités de la série.",
                )
            )
    if applied == "moving_average" and window is not None:
        notes.append(
            pick(
                lang,
                f"Trailing moving average: each value is the mean of its period and the "
                f"{window - 1} before it (MapleStats does not compute a centred one). A period "
                "whose window reaches a missing or unpublished period is null."
                + (
                    " The series is a percentage or rate: its moving average is in the same "
                    "unit, so no percentage-point conversion applies."
                    if rate_unit
                    else ""
                ),
                f"Moyenne mobile passée : chaque valeur est la moyenne de sa période et des "
                f"{window - 1} précédentes (MapleStats ne calcule pas de moyenne centrée). Une "
                "période dont la fenêtre touche une période manquante ou non publiée est nulle."
                + (
                    " La série est un pourcentage ou un taux : sa moyenne mobile est dans la "
                    "même unité, sans conversion en points de pourcentage."
                    if rate_unit
                    else ""
                ),
            )
        )
    if smoothing and window is not None and out_ppy is not None:
        en, fr = _span_words(out_ppy)
        points_en = " (percentage-point changes, see above)" if applied != transform else ""
        points_fr = (
            " (variations en points de pourcentage, voir plus haut)" if applied != transform else ""
        )
        notes.append(
            pick(
                lang,
                f"Moving average over {window} {en} of {applied}{points_en}: the change is "
                f"computed first, then each value is the mean of the change in its period and "
                f"the {window - 1} before it (trailing, not centred). A period whose window "
                "reaches a missing change is null.",
                f"Moyenne mobile sur {window} {fr} de {applied}{points_fr} : la variation est "
                f"calculée d'abord, puis chaque valeur est la moyenne de la variation de sa "
                f"période et des {window - 1} précédentes (moyenne passée, non centrée). Une "
                "période dont la fenêtre touche une variation manquante est nulle.",
            )
        )
    if cut := sorted(period_label(d, out_ppy) for (d, _), _ in rows if d in incomplete):
        notes.append(
            pick(
                lang,
                f"Not aggregated, the data do not cover the whole period: {', '.join(cut)} "
                "(left null rather than a partial-period figure).",
                f"Non agrégé, les données ne couvrent pas toute la période : {', '.join(cut)} "
                "(laissé nul plutôt qu'un chiffre sur une période partielle).",
            )
        )
    if dropped:
        notes.append(
            pick(
                lang,
                f"Not aggregated, the data end before the end of the period: {dropped} (left "
                "out: the latest periods asked for count complete periods only).",
                f"Non agrégé, les données s'arrêtent avant la fin de la période : {dropped} "
                "(laissée de côté : les dernières périodes demandées ne comptent que les "
                "périodes complètes).",
            )
        )

    if applied in ("diff", "yoy_diff"):
        unit = (
            pick(lang, "percentage points", "points de pourcentage")
            if rate_unit
            else (units or pick(lang, "the series' own units", "les unités de la série"))
        )
    elif applied in ("pct_change", "yoy_pct_change", "annualized_pct_change"):
        unit = pick(lang, "percent", "pourcentage")
    elif applied == "index":
        unit = pick(lang, f"index, {index_base}=100", f"indice, {index_base}=100")
    else:
        unit = units or pick(lang, "as published", "tel que publié")

    return TransformedSeries(
        requested_transform=transform,
        transform=applied,
        frequency=frequency_name(out_ppy, lang),
        periods_per_year=out_ppy,
        source_periods_per_year=source_ppy,
        aggregation=aggregation if frequency else None,
        window=window if applied == "moving_average" or smoothing else None,
        formula=_formula(
            applied,
            out_ppy,
            index_base=index_base,
            aggregation=aggregation if frequency else None,
            source_ppy=source_ppy,
            window=window,
            lang=lang,
        ),
        unit=unit,
        notes=notes,
        points=[
            TransformedPoint(
                period=period_label(day, out_ppy),
                ref_date=day,
                level=level,
                value=None if value is None else round(value, 10),
            )
            for (day, level), value in rows
        ],
    )
