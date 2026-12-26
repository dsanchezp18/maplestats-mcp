"""Server-side transforms (change, growth, index, moving average, aggregation) for WDS series.

The arithmetic is shared/transform.py's; this file fetches what it needs:
each series' frequency, unit of measure and scalar factor (getSeriesInfo
plus getCodeSets), and enough history before the requested window for the
lag (12 more months for a year-over-year change of a monthly series).

The published values stay in `observations`, unchanged; the computed ones
go in the series' `transformed` block with their formula and unit.
"""

from __future__ import annotations

import asyncio
import re
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from maplestats_mcp.modules.statcan.lang import say
from maplestats_mcp.modules.statcan.wds import client
from maplestats_mcp.modules.statcan.wds.schemas import SeriesInfo, VectorSeries
from maplestats_mcp.shared.errors import DataLocked, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.transform import (
    PERIODS_PER_YEAR,
    RATE_UOM_CODES,
    TransformedSeries,
    TransformRequest,
    extra_months,
    infer_periods_per_year,
    is_rate_unit,
    lag_periods,
    parse_period,
    period_start,
    shift_months,
    source_periods_needed,
    transform_series,
)

__all__ = ["FREQUENCY_PPY", "TransformRequest", "apply", "compute", "kept_dates"]

# WDS frequencyCode -> periods per year (getCodeSets `frequency`, checked
# 2026-10-27). Daily, weekly, every-N-years and occasional series have no
# calendar step a year-over-year lag can count in.
FREQUENCY_PPY = {6: 12, 7: 6, 9: 4, 11: 2, 12: 1}
# Occasional (18), occasional quarterly, monthly and daily (19 to 21): the code does not
# give the spacing of the periods. Quarterly population (17-10-0009) is 21.
OCCASIONAL_CODES = frozenset({18, 19, 20, 21})
# Periods read to learn an occasional series' spacing: four gaps between dates.
_SPACING_PERIODS = 5
_TITLE_PPY = {"monthly": 12, "quarterly": 4, "semi-annual": 2, "annual": 1}
_TITLE_FREQUENCY = re.compile(rf", ({'|'.join(_TITLE_PPY)})$", re.IGNORECASE)


def _out_ppy(request: TransformRequest, source_ppy: int | None) -> int | None:
    return PERIODS_PER_YEAR[request.frequency] if request.frequency else source_ppy


async def series_infos(vector_ids: list[int]) -> dict[int, SeriesInfo]:
    """getSeriesInfoFromVector for each vector; one that WDS does not know is
    left out here and reported in the data call's `failed`, as without a transform."""

    async def one(vector_id: int) -> SeriesInfo | None:
        try:
            return await client.get_series_info_from_vector(vector_id)
        except NotFound:
            return None

    ids = list(dict.fromkeys(vector_ids))
    found = await asyncio.gather(*(one(v) for v in ids))
    return {v: info for v, info in zip(ids, found, strict=True) if info is not None}


def base_months(index_base: str | None) -> int:
    """Months from the start of index_base to now (the history an index needs)."""
    if not index_base:
        return 0
    try:
        start, _ = parse_period(index_base)
    except ValueError:
        return 0  # transform_series rejects it with a clear message
    today = datetime.now(ZoneInfo("America/Toronto")).date()
    return max(0, (today.year - start.year) * 12 + today.month - start.month + 1)


def latest_n_to_fetch(latest_n: int, request: TransformRequest, ppys: list[int | None]) -> int:
    """latestN to ask WDS for so every series (by its periods per year) can
    give `latest_n` computed periods. reproduce_code asks for the same."""
    needed = latest_n
    for source_ppy in ppys:
        out_ppy = _out_ppy(request, source_ppy)
        needed = max(
            needed,
            source_periods_needed(latest_n, request.transform, source_ppy, out_ppy, request.window),
        )
        if request.index_base:
            # Daily and weekly data have no periods per year here: a row a day at most.
            per_year = source_ppy or 366
            needed = max(needed, base_months(request.index_base) * per_year // 12 + 1)
    return needed


def start_to_fetch(start: date, request: TransformRequest, ppys: list[int | None]) -> date:
    """The first reference date to ask for: `start`, moved back by the lag."""
    months = 0
    for source_ppy in ppys:
        out_ppy = _out_ppy(request, source_ppy)
        months = max(
            months,
            extra_months(
                request.transform,
                out_ppy,
                aggregating=request.frequency is not None,
                window=request.window,
            ),
        )
    earliest = shift_months(start, -months) if months else start
    if request.index_base:
        try:
            earliest = min(earliest, parse_period(request.index_base)[0])
        except ValueError:
            pass
    return earliest


def ppys(infos: list[SeriesInfo]) -> list[int | None]:
    return [FREQUENCY_PPY.get(info.frequency_code or 0) for info in infos]


def title_ppy(title: str | None) -> int | None:
    """Periods per year from a table title that ends with them ("Population estimates,
    quarterly"); None otherwise."""
    found = _TITLE_FREQUENCY.search((title or "").strip())
    return _TITLE_PPY[found.group(1).lower()] if found else None


def table_ppy(cube: dict[str, Any]) -> int | None:
    """Periods per year from a table's metadata alone: its code, or its title when the
    code is an occasional one."""
    code = int(cube.get("frequencyCode") or 0)
    if code in OCCASIONAL_CODES:
        return title_ppy(cube.get("cubeTitleEn"))
    return FREQUENCY_PPY.get(code)


def _spacing(series: VectorSeries) -> int | None:
    return infer_periods_per_year([row.ref_period for row in series.observations])


async def series_ppys(infos: list[SeriesInfo]) -> list[int | None]:
    """ppys(), with an occasional series' spacing read from its latest periods.

    It must be known before the fetch, whose size depends on it: until 2026-12-26 it was
    worked out from the rows fetched without the lag, and every year-over-year change of
    quarterly population came back null.
    """
    known = ppys(infos)
    unknown = [info.vector_id for info in infos if info.frequency_code in OCCASIONAL_CODES]
    if not unknown:
        return known
    try:
        data = await client.get_data_from_vectors_and_latest_n_periods(unknown, _SPACING_PERIODS)
    except NotFound:
        return known  # the data call says why
    spacing = {s.vector_id: _spacing(s) for s in data.series}
    return [ppy or spacing.get(info.vector_id) for ppy, info in zip(known, infos, strict=True)]


async def coordinate_ppys(product_id: int, coordinates: list[str]) -> list[int | None]:
    """The same reading for the coordinates of an occasional table."""
    try:
        data = await client.get_data_from_cube_pid_coords_and_latest_n_periods(
            product_id, coordinates, _SPACING_PERIODS
        )
    except NotFound:
        return [None]
    return [_spacing(s) for s in (data.series if data.series is not None else [data])]


def _unread_lag_note(
    computed: TransformedSeries,
    window: int | None,
    points: list[tuple[date, float | None]],
    lang: str,
) -> str | None:
    """Which returned changes are null because the data read start too late for them."""
    ppy = computed.periods_per_year
    if not points or ppy is None or computed.transform == "moving_average":
        return None
    months = lag_periods(computed.transform, ppy, window) * (12 // ppy)
    if not months:
        return None
    first = min(day for day, _ in points)
    # An aggregated period is whole only when the data reach its first month.
    reach = first.replace(day=1) if computed.aggregation else period_start(first, ppy)
    cut = [
        p.period
        for p in computed.points
        if p.value is None and period_start(shift_months(p.ref_date, -months), ppy) < reach
    ]
    if not cut:
        return None
    return say(
        f"No change for {', '.join(cut)} (left null): the data read start at {first}, after the "
        "earlier period it is compared with.",
        f"Aucune variation pour {', '.join(cut)} (laissée nulle) : les données lues commencent "
        f"le {first}, après la période antérieure à laquelle elle se compare.",
        lang,
    )


async def unit_descriptions(
    uom_code: int | str | None, scalar_code: int | None, lang: str
) -> tuple[str | None, str | None]:
    """The unit of measure and scalar factor descriptions from getCodeSets.

    StatCan's SDMX UOM attribute uses the same codes as WDS memberUomCode
    (checked 2026-10-27: CPI 17 "2002=100", unemployment rate 239 "Percent").
    """
    try:
        obj, _ = await client._code_sets_raw()
    except (UpstreamUnavailable, UpstreamError, DataLocked, NotFound):
        return None, None

    def find(key: str, code_field: str, en_field: str, fr_field: str, code: Any) -> Any:
        for entry in list_or_empty(obj, key):
            if code is not None and str(entry.get(code_field)) == str(code):
                return (
                    (entry.get(fr_field) or entry.get(en_field))
                    if lang == "fr"
                    else (entry.get(en_field))
                )
        return None

    uom = find("uom", "memberUomCode", "memberUomEn", "memberUomFr", uom_code)
    scalar = find(
        "scalar", "scalarFactorCode", "scalarFactorDescEn", "scalarFactorDescFr", scalar_code
    )
    return uom, scalar


async def compute(
    points: list[tuple[date, float | None]],
    *,
    source_ppy: int | None,
    uom_code: int | str | None,
    scalar_code: int | None,
    request: TransformRequest,
    lang: str,
    latest_n: int | None = None,
    window_start: date | None = None,
    window_end: date | None = None,
    title: str | None = None,
) -> TransformedSeries:
    """transform_series with the series' unit (percent guard) and scale (unit of a difference)."""
    uom, scalar = await unit_descriptions(uom_code, scalar_code, lang)
    scalar_code = scalar_code or 0
    units = uom
    if uom and scalar_code and scalar:
        units = say(f"{uom}, in {scalar}", f"{uom}, en {scalar}", lang)
    computed = transform_series(
        points,
        source_ppy=source_ppy,
        transform=request.transform,
        frequency=request.frequency,
        aggregation=request.aggregation,
        index_base=request.index_base,
        window=request.window,
        # The code decides when the code sets could not be read: without it a rate's percent
        # change was computed as a level's (5.0 to 7.0 gave 40 percent, not 2.0 points).
        rate_unit=is_rate_unit(uom) or (uom is None and str(uom_code) in RATE_UOM_CODES),
        units=units,
        title=title,
        window_start=window_start,
        window_end=window_end,
        latest_n=latest_n,
        lang=lang,
    )
    if unread := _unread_lag_note(computed, request.window, points, lang):
        computed.notes.append(unread)
    if computed.transform in ("diff", "yoy_diff") and scalar_code and scalar:
        factor = f"{10**scalar_code:,}"
        computed.notes.append(
            say(
                f"Differences are in the published units ({scalar}): multiply by {factor} for "
                "units, as for the published values. Percent changes do not depend on the scale.",
                f"Les différences sont dans les unités publiées ({scalar}) : multipliez par "
                f"{factor.replace(',', ' ')} pour les unités, comme pour les valeurs publiées. "
                "Les variations en pourcentage ne dépendent pas de l'échelle.",
                lang,
            )
        )
    return computed


def kept_dates(
    computed: TransformedSeries,
    out_ppy: int | None,
    days: list[date],
    *,
    latest_n: int | None,
    window_start: date | None,
    window_end: date | None,
) -> list[date]:
    """The published dates to keep beside the computed points: the periods
    those points cover (the extra history was only for the lag)."""
    kept = days
    if computed.points:
        first = computed.points[0].ref_date
        last = shift_months(computed.points[-1].ref_date, 12 // (out_ppy or 12))
        kept = [d for d in kept if first <= d < last]
    elif (
        computed.aggregation is not None
        and latest_n is not None
        and window_start is None
        and window_end is None
        and kept
    ):
        # Aggregated, counted by latest_n, no window, published rows and no point: the
        # only period was the one the data end inside, which transform_series leaves
        # out (a note names it), so no published value goes with it either.
        kept = []
    else:
        if window_start is not None:
            kept = [d for d in kept if d >= window_start]
        if latest_n is not None:
            kept = kept[-latest_n:]
    if window_end is not None:
        kept = [d for d in kept if d <= window_end]
    return kept


async def apply(
    series: VectorSeries,
    info: SeriesInfo | None,
    request: TransformRequest,
    *,
    latest_n: int | None = None,
    window_start: date | None = None,
    window_end: date | None = None,
) -> VectorSeries:
    """The series with `transformed` set and `observations` cut back to the
    periods the computed values cover."""
    if info is None:
        info = await client.get_series_info_from_vector(series.vector_id)
    # "Occasional" tables (quarterly population, 17-10-0009) have no code for their
    # spacing, which the dates give.
    source_ppy = FREQUENCY_PPY.get(info.frequency_code or 0) or infer_periods_per_year(
        [row.ref_period for row in series.observations]
    )
    computed = await compute(
        [(row.ref_period, row.value) for row in series.observations],
        source_ppy=source_ppy,
        uom_code=info.member_uom_code,
        scalar_code=info.scalar_factor_code,
        request=request,
        lang=client._LANG.get(),
        latest_n=latest_n,
        window_start=window_start,
        window_end=window_end,
        title=info.series_title_en,
    )
    keep = set(
        kept_dates(
            computed,
            _out_ppy(request, source_ppy),
            [row.ref_period for row in series.observations],
            latest_n=latest_n,
            window_start=window_start,
            window_end=window_end,
        )
    )
    observations = [row for row in series.observations if row.ref_period in keep]
    return series.model_copy(update={"observations": observations, "transformed": computed})


def coverage_note(fetched: str) -> str:
    """Provenance coverage for a transformed call: what was fetched and what is returned."""
    return client._m(
        f"Computed by MapleStats from the published values (see each series' "
        f"transformed.formula); {fetched} was fetched so the lag reaches back far enough, and "
        "only the requested window is returned.",
        f"Calculé par MapleStats à partir des valeurs publiées (voir transformed.formula de "
        f"chaque série) ; {fetched} a été demandé pour que le décalage remonte assez loin, et "
        "seule la période demandée est renvoyée.",
    )
