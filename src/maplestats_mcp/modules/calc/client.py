"""Fetch the series a calculation needs, then hand them to compute.py.

Every read goes through the existing clients: StatCan WDS
(statcan/wds/client.py for the data, statcan/wds/context.py for the citation,
unit and scale) and Bank of Canada Valet (boc/client.py). Their caches, rate
limits and typed errors apply unchanged; this file adds no HTTP of its own.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from maplestats_mcp.modules.boc import client as boc
from maplestats_mcp.modules.calc import compute
from maplestats_mcp.modules.calc import deflate as deflation
from maplestats_mcp.modules.calc.compute import Loaded
from maplestats_mcp.modules.calc.schemas import (
    ChangeCountResult,
    DeflatedPoint,
    DeflatedSeries,
    DeflateResult,
    GrowthResult,
    InputSeries,
    RankEntry,
    RankResult,
    RatioResult,
    SeriesRef,
    SeriesSummary,
    SeriesValue,
    SummaryResult,
)
from maplestats_mcp.modules.statcan.wds import auto_notes, context
from maplestats_mcp.modules.statcan.wds import client as wds
from maplestats_mcp.modules.statcan.wds.schemas import ObservationRow, VectorSeries
from maplestats_mcp.modules.statcan.wds.transforms import (
    FREQUENCY_PPY,
    OCCASIONAL_CODES,
    title_ppy,
)
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    DataLocked,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.i18n import normalize_lang, pick
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.transform import (
    PERIODS_PER_YEAR,
    Aggregation,
    Frequency,
    frequency_name,
    infer_periods_per_year,
    is_rate_series,
    is_rate_unit,
    period_label,
    period_start,
    shift_months,
)

MAX_RANKED = 60
MAX_LATEST_N = 120
MAX_DEFLATED = 10
# All-items CPI, Canada, monthly, not seasonally adjusted (18-10-0004, coordinate 2.2).
ALL_ITEMS_CPI = 41690973
_VALET_URL = "https://www.bankofcanada.ca/valet/observations/{name}/json"
_VALET_URL_FR = "https://www.banqueducanada.ca/valet/observations/{name}/json"
# Valet's metadata.frequency words (seen live 2026-11-07: "Business daily",
# "Monthly"; French on the French domain) -> periods per year.
_VALET_PPY = {
    "monthly": 12,
    "mensuelle": 12,
    "mensuel": 12,
    "quarterly": 4,
    "trimestrielle": 4,
    "trimestriel": 4,
    "annual": 1,
    "annuelle": 1,
    "annuel": 1,
}


def _today() -> date:
    return datetime.now(ZoneInfo("America/Toronto")).date()


def _check_ref(ref: SeriesRef, lang: str) -> None:
    forms = [
        ref.vector_id is not None,
        bool(ref.product_id or ref.coordinate),
        bool(ref.boc_series),
    ]
    if sum(forms) != 1 or (forms[1] and not (ref.product_id and ref.coordinate)):
        # Which series and what it held: "each series needs one of" left a caller with two
        # series to guess which was wrong and why (a product_id without its coordinate).
        given = ", ".join(f"{k}={v!r}" for k, v in ref.model_dump(exclude_none=True).items())
        raise compute.error(
            lang,
            "Each series needs exactly one of: vector_id (StatCan), product_id with "
            "coordinate (StatCan), or boc_series (Bank of Canada Valet). "
            f"One series has {given or 'none of them'}.",
            "Chaque série exige exactement l'un de : vector_id (StatCan), product_id avec "
            "coordinate (StatCan) ou boc_series (Valet de la Banque du Canada). "
            f"Une série a {given or 'aucun des trois'}.",
        )


# StatCan ---------------------------------------------------------------------------


async def _vector_id(ref: SeriesRef) -> int:
    if ref.vector_id is not None:
        return ref.vector_id
    info = await wds.get_series_info_from_cube_pid_coord(str(ref.product_id), str(ref.coordinate))
    return info.vector_id


def _full_units(value: float | None, multiplier: int) -> float | None:
    """value × 10^scalar factor, without float noise (21,104.8 thousand is 21,104,800)."""
    if value is None:
        return None
    return float(Decimal(str(value)) * multiplier)


# The flags StatCan puts on a value: E (use with caution), F (too unreliable to be
# published) and x (suppressed for confidentiality); F and x come with no value. Codes as
# auto_notes reads them; the words are only for a call whose code legend could not be read
# (the observation's own `status` and `security_level` hold StatCan's text when it was).
# The other statuses (not available "..", not applicable) say a value is absent, not how
# good it is. Those are not flags here, and calc reads none of the series' own notes: such
# a value is only null, listed last in a ranking under the generic "not published,
# suppressed, or not yet released" note.
_QUALITY_FLAGS = {
    auto_notes.STATUS_USE_WITH_CAUTION: ("use with caution", "à utiliser avec prudence"),
    auto_notes.STATUS_TOO_UNRELIABLE: (
        "too unreliable to be published",
        "trop peu fiable pour être publié",
    ),
}
_SUPPRESSED = ("suppressed for confidentiality", "supprimé pour confidentialité")


def _quality_flag(row: ObservationRow, lang: str) -> str | None:
    if row.security_level_code == auto_notes.SECURITY_SUPPRESSED:
        return row.security_level or pick(lang, *_SUPPRESSED)
    if row.status_code not in _QUALITY_FLAGS:
        return None
    return row.status or pick(lang, *_QUALITY_FLAGS[row.status_code])


async def _title_ppys(
    described: list[VectorSeries], infos: dict[int, dict[str, Any]]
) -> dict[int, int | None]:
    """Periods per year by table, from its title, for tables whose frequency code gives none.

    One quarter of quarterly population (17-10-0009) has no spacing to read from its dates.
    """
    found: dict[int, int | None] = {}
    for series in described:
        code = int((infos.get(series.vector_id) or {}).get("frequencyCode") or 0)
        if code not in OCCASIONAL_CODES or series.product_id in found:
            continue
        try:
            cube, _ = await wds.cube_metadata_raw(series.product_id)
        except (NotFound, UpstreamError, UpstreamUnavailable, DataLocked):
            continue  # the dates may still give it
        found[series.product_id] = title_ppy(cube.get("cubeTitleEn"))
    return found


def _statcan_loaded(
    series: VectorSeries,
    info: dict[str, Any] | None,
    lang: str = "en",
    titled_ppy: int | None = None,
) -> Loaded:
    ctx = series.context
    multiplier = series.observations[0].scale_multiplier if series.observations else 1
    ppy = FREQUENCY_PPY.get(int(info.get("frequencyCode") or 0)) if info else None
    if ppy is None:  # "Occasional" tables, such as quarterly population
        ppy = titled_ppy or infer_periods_per_year([o.ref_period for o in series.observations])
    releases = [o.release_time for o in series.observations if o.release_time is not None]
    release = max(releases).date().isoformat() if releases else None
    if release is None and ctx is not None and ctx.table_release_time:
        release = ctx.table_release_time[:10]
    unit = ctx.unit if ctx else None
    input_series = InputSeries(
        source="statcan",
        id=f"v{series.vector_id}",
        label=ctx.series_title if ctx else None,
        geography=ctx.geography if ctx else None,
        citation=(
            ctx.citation
            if ctx and ctx.citation
            else f"Statistics Canada. Vector v{series.vector_id}."
        ),
        table_id=ctx.table_id if ctx else context.table_number(series.product_id),
        url=ctx.table_url if ctx else context.table_url(series.product_id),
        unit=unit,
        scale=ctx.scale if ctx else None,
        scale_multiplier=float(multiplier),
        frequency=(ctx.frequency if ctx and ctx.frequency else frequency_name(ppy)),
        periods_per_year=ppy,
        release=release,
    )
    points = [(o.ref_period, _full_units(o.value, o.scale_multiplier)) for o in series.observations]
    flags = {o.ref_period: text for o in series.observations if (text := _quality_flag(o, lang))}
    rate = is_rate_series(
        unit, (info or {}).get("memberUomCode"), ctx.series_title if ctx else None
    )
    return Loaded(
        info=input_series,
        points=points,
        rate=rate,
        flags=flags,
        table_title=ctx.table_title if ctx else None,
        two_ends=any(o.ref_period_span for o in series.observations),
    )


async def load_statcan(
    vector_ids: list[int],
    *,
    first: date | None,
    last: date | None,
    latest_n: int | None,
    lang: str,
) -> tuple[dict[int, Loaded], list[int]]:
    """(series by vector id, vector ids WDS returned no data for)."""
    ids = list(dict.fromkeys(vector_ids))
    if latest_n is not None:
        data = await wds.get_data_from_vectors_and_latest_n_periods(ids, latest_n)
    else:
        start = (first or date(1900, 1, 1)).isoformat()
        end = (last or _today()).isoformat()
        data = await wds.get_data_from_vector_by_reference_period_range(ids, start, end)
    infos, (described, _) = await asyncio.gather(
        context.series_info_raw(ids), context.describe(data.series)
    )
    titled = await _title_ppys(described, infos)
    loaded = {
        s.vector_id: _statcan_loaded(s, infos.get(s.vector_id), lang, titled.get(s.product_id))
        for s in described
    }
    return loaded, [f.vector_id for f in data.failed]


# Bank of Canada -----------------------------------------------------------------------


def _valet_ppy(frequency: str | None, days: list[date]) -> int | None:
    word = (frequency or "").strip().casefold()
    if word in _VALET_PPY:
        return _VALET_PPY[word]
    if "daily" in word or "quotidien" in word or "weekly" in word or "hebdo" in word:
        return None
    return infer_periods_per_year(days)


async def load_boc(
    name: str,
    *,
    first: date | None,
    last: date | None,
    recent: int | None,
    lang: str,
    whole_window: bool = False,
) -> Loaded:
    if recent is not None:
        result = await boc.get_observations([name], recent=recent, lang=lang)
    else:
        result = await boc.get_observations(
            [name],
            start_date=first.isoformat() if first else None,
            end_date=(last or _today()).isoformat(),
            lang=lang,
        )
    limits = result.provenance.limits or ""
    if whole_window and ("observation dates" in limits or "dates d'observation" in limits):
        raise compute.error(
            lang,
            f"The window holds more {name} observations than one Valet read returns, so the "
            "result would miss its start. Fix: shorten the window (start, end), for example to "
            "ten years of a daily series.",
            f"La fenêtre contient plus d'observations de {name} qu'une lecture Valet n'en "
            "renvoie : il manquerait le début. Solution : raccourcissez la fenêtre "
            "(start, end), par exemple à dix ans pour une série quotidienne.",
        )
    info = result.series.get(name) or next(iter(result.series.values()), None)
    if info is None or not result.observations:
        raise compute.not_found(
            lang,
            f"Bank of Canada series {name} has no observations in the window. Fix: check the "
            "name (boc_search_series) and the window.",
            f"La série {name} de la Banque du Canada n'a aucune observation dans la fenêtre. "
            "Solution : vérifiez le nom (boc_search_series) et la fenêtre.",
        )
    points = [(o.ref_date, o.values.get(name)) for o in result.observations if name in o.values]
    ppy = _valet_ppy(info.frequency, [d for d, _ in points])
    retrieved = datetime.now(UTC).date().isoformat()
    citation = pick(
        lang,
        f"Bank of Canada. Valet series {name}, {info.label}. Retrieved {retrieved}.",
        f"Banque du Canada. Série Valet {name}, {info.label}. Consulté le {retrieved}.",
    )
    input_series = InputSeries(
        source="boc",
        id=name,
        label=info.label,
        citation=citation,
        url=(_VALET_URL_FR if lang == "fr" else _VALET_URL).format(name=name),
        unit=info.unit,
        frequency=info.frequency or frequency_name(ppy, lang),
        periods_per_year=ppy,
    )
    rate = is_rate_unit(info.unit) if info.unit else False
    return Loaded(info=input_series, points=points, rate=rate)


# Shared -------------------------------------------------------------------------------


async def load(
    refs: list[SeriesRef],
    *,
    first: date | None,
    last: date | None,
    latest_n: int | None,
    lang: str,
    whole_window: bool = False,
) -> list[Loaded]:
    """Every ref, in order. A ref with no data raises NotFound naming it."""
    for ref in refs:
        _check_ref(ref, lang)
    statcan_refs = [r for r in refs if not r.boc_series]
    vector_ids = await asyncio.gather(*(_vector_id(r) for r in statcan_refs))
    by_vector: dict[int, Loaded] = {}
    failed: list[int] = []
    if vector_ids:
        by_vector, failed = await load_statcan(
            list(vector_ids), first=first, last=last, latest_n=latest_n, lang=lang
        )
    if failed:
        raise compute.not_found(
            lang,
            f"WDS returned no data for vector(s) {', '.join(f'v{v}' for v in failed)} in the "
            "window. Fix: check the vector (wds_get_series_info) and the window.",
            f"Le WDS n'a renvoyé aucune donnée pour le ou les vecteurs "
            f"{', '.join(f'v{v}' for v in failed)} dans la fenêtre. Solution : vérifiez le "
            "vecteur (wds_get_series_info) et la fenêtre.",
        )
    boc_loaded = await asyncio.gather(
        *(
            load_boc(
                str(r.boc_series),
                first=first,
                last=last,
                recent=latest_n,
                lang=lang,
                whole_window=whole_window,
            )
            for r in refs
            if r.boc_series
        )
    )
    out: list[Loaded] = []
    statcan_iter = iter(vector_ids)
    boc_iter = iter(boc_loaded)
    for ref in refs:
        out.append(next(boc_iter) if ref.boc_series else by_vector[next(statcan_iter)])
    return out


def _with_values(series: Loaded, values: list[SeriesValue]) -> InputSeries:
    return series.info.model_copy(update={"values_used": values})


def _provenance(loaded: list[Loaded], schema: str, lang: str) -> Provenance:
    sources = {s.info.source for s in loaded}
    source = (
        "statcan-wds"
        if sources == {"statcan"}
        else "boc"
        if sources == {"boc"}
        else "statcan-wds,boc"
    )
    url = (
        "https://www150.statcan.gc.ca/t1/wds/rest/"
        if "statcan" in sources
        else (loaded[0].info.url if loaded else "https://www.bankofcanada.ca/valet/")
    )
    coverage = pick(
        lang,
        "Computed by MapleStats from the values just read from the source(s); each input "
        "series carries its own citation and the values used.",
        "Calculé par MapleStats à partir des valeurs lues à l'instant à la source ; chaque "
        "série d'entrée porte sa citation et les valeurs utilisées.",
    )
    if len(sources) > 1:
        coverage += pick(
            lang,
            " Statistics Canada values are under the Statistics Canada Open Licence; Bank of "
            "Canada values under the Bank's terms of use.",
            " Les valeurs de Statistique Canada relèvent de la Licence ouverte de Statistique "
            "Canada ; celles de la Banque du Canada, de ses conditions d'utilisation.",
        )
    return make_provenance(
        source=source,
        url=url,
        cached=False,
        schema_name=schema,
        coverage=coverage,
        lang=lang,
    )


def _check_frequency(frequency: str | None, lang: str) -> Frequency | None:
    if frequency is None or frequency in PERIODS_PER_YEAR:
        return frequency  # type: ignore[return-value]
    raise compute.error(
        lang,
        f"frequency={frequency!r}: use 'monthly', 'quarterly' or 'annual'.",
        f"frequency={frequency!r} : utilisez 'monthly', 'quarterly' ou 'annual'.",
    )


# Tools' entry points ---------------------------------------------------------------------


async def ratio(
    numerator: SeriesRef,
    denominator: SeriesRef,
    *,
    start: str | None,
    end: str | None,
    latest_n: int,
    frequency: str | None,
    aggregation: Aggregation,
    multiplier: float,
    lang: str,
    numerator_aggregation: Aggregation | None = None,
    denominator_aggregation: Aggregation | None = None,
) -> RatioResult:
    lang = normalize_lang(lang)
    wds.use_lang(lang)
    freq = _check_frequency(frequency, lang)
    if freq is None and (numerator_aggregation or denominator_aggregation):
        raise compute.error(
            lang,
            "numerator_aggregation and denominator_aggregation need frequency: they say how "
            "each series is combined into it. Fix: pass frequency='annual' (or 'quarterly').",
            "numerator_aggregation et denominator_aggregation exigent frequency : ils disent "
            "comment chaque série y est ramenée. Solution : passez frequency='annual' (ou "
            "'quarterly').",
        )
    over: Aggregation = numerator_aggregation or aggregation
    under: Aggregation = denominator_aggregation or aggregation
    if not 1 <= latest_n <= MAX_LATEST_N:
        raise compute.error(
            lang,
            f"latest_n must be 1 to {MAX_LATEST_N}.",
            f"latest_n doit aller de 1 à {MAX_LATEST_N}.",
        )
    if multiplier == 0:
        raise compute.error(lang, "multiplier must not be 0.", "multiplier ne doit pas valoir 0.")
    first, last = compute.window(start, end, lang)
    ranged = first is not None or last is not None
    if ranged:
        # Aggregating needs whole periods: read from the start of the first one.
        if freq is not None and first is not None:
            first = period_start(first, PERIODS_PER_YEAR[freq])
        loaded = await load(
            [numerator, denominator], first=first, last=last, latest_n=None, lang=lang
        )
    elif freq is None:
        # A dozen periods more than asked, so a series released a period later
        # still leaves `latest_n` periods in common.
        loaded = await load(
            [numerator, denominator], first=None, last=None, latest_n=latest_n + 12, lang=lang
        )
    else:
        years = latest_n * 12 // PERIODS_PER_YEAR[freq] // 12 + 2
        loaded = await load(
            [numerator, denominator],
            first=date(_today().year - years, 1, 1),
            last=None,
            latest_n=None,
            lang=lang,
        )
    num, den = loaded
    points, ppy, formula, notes = compute.ratio(
        num,
        den,
        multiplier=multiplier,
        frequency=freq,
        aggregation=over,
        denominator_aggregation=under,
        first=first,
        last=last,
        latest_n=latest_n,
        lang=lang,
    )
    used = {p.period for p in points}

    def values(series: Loaded, how: Aggregation) -> list[SeriesValue]:
        _, by_period = compute.periods(series, freq, how, lang)
        return [
            SeriesValue(
                period=period_label(k, ppy), value=v, status=compute.flag_at(series, k, ppy)
            )
            for k, v in sorted(by_period.items())
            if period_label(k, ppy) in used
        ]

    num_values, den_values = values(num, over), values(den, under)
    notes.extend(
        compute.flag_note(
            [
                f"{s.info.id} {v.period} ({v.status})"
                for s, vs in ((num, num_values), (den, den_values))
                for v in vs
                if v.status
            ],
            lang,
        )
    )
    return RatioResult(
        numerator=_with_values(num, num_values),
        denominator=_with_values(den, den_values),
        frequency=frequency_name(ppy, lang),
        aggregation=None
        if freq is None
        else over
        if over == under
        else f"{over} (numerator), {under} (denominator)",
        multiplier=multiplier,
        formula=formula,
        unit=compute.ratio_unit(num, den, multiplier, lang),
        points=points,
        notes=notes,
        provenance=_provenance(loaded, "calc.RatioResult", lang),
    )


async def summary(
    series: list[SeriesRef],
    *,
    start: str | None,
    end: str | None,
    latest_n: int | None,
    frequency: str | None,
    aggregation: Aggregation,
    lang: str,
) -> SummaryResult:
    lang = normalize_lang(lang)
    wds.use_lang(lang)
    freq = _check_frequency(frequency, lang)
    if not 1 <= len(series) <= MAX_RANKED:
        raise compute.error(
            lang,
            f"Give 1 to {MAX_RANKED} series.",
            f"Donnez de 1 à {MAX_RANKED} séries.",
        )
    if latest_n is not None and not 1 <= latest_n <= MAX_LATEST_N:
        raise compute.error(
            lang,
            f"latest_n must be 1 to {MAX_LATEST_N}; for a longer window give start.",
            f"latest_n doit aller de 1 à {MAX_LATEST_N} ; pour plus long, donnez start.",
        )
    first, last = compute.window(start, end, lang)
    if first is None and last is None:
        latest_n = latest_n or 12
        if freq is None:
            loaded = await load(series, first=None, last=None, latest_n=latest_n, lang=lang)
        else:
            years = latest_n // PERIODS_PER_YEAR[freq] + 2
            loaded = await load(
                series,
                first=date(_today().year - years, 1, 1),
                last=None,
                latest_n=None,
                lang=lang,
            )
    else:
        if freq is not None and first is not None:
            first = period_start(first, PERIODS_PER_YEAR[freq])
        loaded = await load(series, first=first, last=last, latest_n=None, lang=lang)

    summaries: list[SeriesSummary] = []
    flagged: list[str] = []
    unfinished: list[str] = []
    for one in loaded:
        ppy, by_period = compute.periods(one, freq, aggregation, lang)
        keys = sorted(k for k in by_period if (not first or k >= first) and (not last or k <= last))
        if latest_n is not None:
            # A year still in progress has no value: the latest periods are the latest
            # with one.
            while keys and by_period[keys[-1]] is None:
                unfinished.append(f"{one.info.id} {period_label(keys.pop(), ppy)}")
            keys = keys[-latest_n:]
        points: list[tuple[date, float]] = [(k, v) for k in keys if (v := by_period[k]) is not None]
        if not points:
            raise compute.not_found(
                lang,
                f"{one.info.id} has no value in the window. Fix: change start, end or latest_n.",
                f"{one.info.id} n'a aucune valeur dans la fenêtre. Solution : changez start, "
                "end ou latest_n.",
            )

        def at(point: tuple[date, float], one: Loaded = one, ppy: int | None = ppy) -> SeriesValue:
            key, value = point
            return SeriesValue(
                period=period_label(key, ppy),
                value=value,
                status=compute.flag_at(one, key, ppy),
            )

        ends = [at(points[0]), at(points[-1])]
        low = at(min(points, key=lambda p: p[1]))
        high = at(max(points, key=lambda p: p[1]))
        used = list({v.period: v for v in (*ends, low, high)}.values())
        # Every flagged period counts toward the mean, not only the ones quoted.
        flagged.extend(
            f"{one.info.id} {period_label(k, ppy)} ({status})"
            for k, _ in points
            if (status := compute.flag_at(one, k, ppy))
        )
        start_value, end_value = points[0][1], points[-1][1]
        unit = compute.full_unit(one) or ""
        summaries.append(
            SeriesSummary(
                series=_with_values(one, used),
                frequency=frequency_name(ppy, lang),
                periods=len(points),
                without_value=len(keys) - len(points),
                first=ends[0],
                last=ends[1],
                minimum=low,
                maximum=high,
                mean=sum(v for _, v in points) / len(points),
                change=round(end_value - start_value, 10),
                change_percent=None
                if one.rate or start_value <= 0
                else (end_value / start_value - 1) * 100,
                change_unit=pick(lang, "percentage points", "points de pourcentage")
                if one.rate
                else unit,
            )
        )
    return SummaryResult(
        summaries=summaries,
        aggregation=aggregation if freq is not None else None,
        formula=pick(
            lang,
            "Over each series' own periods with a value: mean = sum ÷ periods; change = last "
            "− first; change_percent = (last ÷ first − 1) × 100. Values in full units.",
            "Sur les périodes avec une valeur de chaque série : moyenne = somme ÷ périodes ; "
            "variation = dernière − première ; change_percent = (dernière ÷ première − 1) × 100. "
            "Valeurs en unités complètes.",
        ),
        # Named: in January the year just ended lacks December, and the summary stops a year short.
        notes=compute.flag_note(flagged, lang)
        + (
            [
                pick(
                    lang,
                    f"Left out, with no value yet (periods not all published): "
                    f"{'; '.join(unfinished)}.",
                    f"Périodes laissées de côté, encore sans valeur (pas toutes publiées) : "
                    f"{'; '.join(unfinished)}.",
                )
            ]
            if unfinished
            else []
        ),
        provenance=_provenance(loaded, "calc.SummaryResult", lang),
    )


async def deflate(
    series: list[SeriesRef],
    *,
    base: str,
    price_index: SeriesRef | None,
    start: str | None,
    end: str | None,
    latest_n: int | None,
    lang: str,
) -> DeflateResult:
    lang = normalize_lang(lang)
    wds.use_lang(lang)
    deflation.base_period(base, lang)
    if not 1 <= len(series) <= MAX_DEFLATED:
        raise compute.error(
            lang, f"Give 1 to {MAX_DEFLATED} series.", f"Donnez de 1 à {MAX_DEFLATED} séries."
        )
    if latest_n is not None and not 1 <= latest_n <= MAX_LATEST_N:
        raise compute.error(
            lang,
            f"latest_n must be 1 to {MAX_LATEST_N}; for a longer window give start.",
            f"latest_n doit aller de 1 à {MAX_LATEST_N} ; pour plus long, donnez start.",
        )
    first, last = compute.window(start, end, lang)
    ranged = first is not None or last is not None
    loaded = await load(
        series,
        first=first,
        last=last,
        latest_n=None if ranged else latest_n or 12,
        lang=lang,
        whole_window=ranged,
    )
    if ranged and latest_n is not None:
        for one in loaded:
            one.points = one.points[-latest_n:]
    index_first, index_last = deflation.span(loaded, base, lang)
    (index,) = await load(
        [price_index or SeriesRef(vector_id=ALL_ITEMS_CPI)],
        first=index_first,
        last=max(index_first, min(index_last, _today())),
        latest_n=None,
        lang=lang,
        whole_window=True,
    )
    at_base = deflation.base_average(index, base, lang)

    warnings: list[str] = []
    notes: list[str] = []
    flagged: list[str] = []
    unmatched: list[str] = []
    results: list[DeflatedSeries] = []
    if deflation.basis(index) != "index":
        unit = index.info.unit or pick(lang, "no unit published", "aucune unité publiée")
        warnings.append(
            pick(
                lang,
                f"The price index given, {index.info.id}, does not look like a price index "
                f"({unit}): check it before using the result.",
                f"L'indice de prix fourni, {index.info.id}, ne semble pas être un indice de prix "
                f"({unit}) : vérifiez-le avant d'utiliser le résultat.",
            )
        )
    for one in loaded:
        kind = deflation.basis(one)
        if (text := deflation.warning(one, kind, lang)) is not None:
            warnings.append(text)
        if one.two_ends:
            warnings.append(
                pick(
                    lang,
                    f"The periods of {one.info.id} have two ends (a fiscal or school year); the "
                    "price index used is that of the calendar year of each date shown.",
                    f"Les périodes de {one.info.id} ont deux bornes (exercice ou année scolaire) "
                    "; l'indice de prix utilisé est celui de l'année civile de chaque date "
                    "affichée.",
                )
            )
        points: list[DeflatedPoint] = []
        missing: list[str] = []
        for period, day, value, level, real in deflation.rows(one, index, at_base, lang):
            status = one.flags.get(day)
            points.append(
                DeflatedPoint(
                    period=period, value=value, price_index=level, real_value=real, status=status
                )
            )
            if status:
                flagged.append(f"{one.info.id} {period} ({status})")
            if value is not None and real is None:
                missing.append(period)
        if missing:
            ends = missing[0] if len(missing) == 1 else f"{missing[0]} … {missing[-1]}"
            unmatched.append(f"{one.info.id}: {len(missing)} ({ends})")
        if price_index is None and (one.info.geography or "Canada") != "Canada":
            notes.append(
                pick(
                    lang,
                    f"{one.info.id} is for {one.info.geography}, deflated with Canada's CPI. For "
                    "that place's own, pass its All-items series of table 18-10-0004 as "
                    "price_index.",
                    f"{one.info.id} porte sur {one.info.geography}, déflaté avec l'IPC du Canada. "
                    "Pour celui de ce lieu, passez sa série « Ensemble » du tableau 18-10-0004 "
                    "dans price_index.",
                )
            )
        unit = compute.full_unit(one) or pick(lang, "unit not published", "unité non publiée")
        results.append(
            DeflatedSeries(
                series=one.info,
                basis=kind,
                unit=pick(lang, f"{unit}, at {base} prices", f"{unit}, aux prix de {base}"),
                points=points,
            )
        )
    if all(p.real_value is None for d in results for p in d.points):
        known = [day for day, level in index.points if level is not None]
        ids = ", ".join(s.info.id for s in loaded)
        raise compute.not_found(
            lang,
            f"No period of {ids} has both a value and a complete price index "
            f"({index.info.id}, read up to {max(known).isoformat()}). Fix: give an earlier "
            "start and end, a larger latest_n, or another price index.",
            f"Aucune période de {ids} n'a à la fois une valeur et un indice de prix complet "
            f"({index.info.id}, lu jusqu'au {max(known).isoformat()}). Solution : donnez start "
            "et end plus tôt, un latest_n plus grand ou un autre indice de prix.",
        )
    if unmatched:
        notes.append(
            pick(
                lang,
                "Values left without a real value, because the price index is not published for "
                f"their whole period: {'; '.join(unmatched)}.",
                "Valeurs sans valeur réelle, l'indice de prix n'étant pas publié pour toute leur "
                f"période : {'; '.join(unmatched)}.",
            )
        )
    notes.extend(compute.flag_note(flagged, lang))
    return DeflateResult(
        warnings=warnings,
        base=base,
        base_index=at_base,
        price_index=index.info,
        deflated=results,
        formula=pick(
            lang,
            f"real value = value × average of {index.info.id} over {base} "
            f"({compute.number(at_base, lang)}) ÷ its average over each value's own period (the "
            "month, for a day or a week). Values in full units.",
            f"valeur réelle = valeur × moyenne de {index.info.id} sur {base} "
            f"({compute.number(at_base, lang)}) ÷ sa moyenne sur la période de chaque valeur (le "
            "mois, pour un jour ou une semaine). Valeurs en unités entières.",
        ),
        notes=notes,
        provenance=_provenance([*loaded, index], "calc.DeflateResult", lang),
    )


@dataclass(frozen=True)
class _Expansion:
    """The members of the dimension marked '*', as series to rank."""

    refs: list[SeriesRef]
    names: dict[str, str]  # coordinate -> member name
    total: str | None  # coordinate of the member that contains the others (Canada)
    containers: dict[str, set[str]]  # member name -> names of the members it is part of


def _total_member(dimension: dict[str, Any], members: list[dict[str, Any]]) -> int | None:
    """The member id of the total of a dimension, which is not one more place in a ranking.

    It is the only member with no parent (14-10-0287: Canada, "Total - Gender"), or, where
    a table gives its geographies no parents, Canada by name.
    """
    if len(members) < 3:
        return None
    roots = [m for m in members if m.get("parentMemberId") is None]
    if len(roots) == 1:
        return int(roots[0]["memberId"])
    canada = [
        m
        for m in roots
        if str(m.get("memberNameEn")).strip().casefold() == "canada"
        and context.is_geography(dimension, m)
    ]
    return int(canada[0]["memberId"]) if len(canada) == 1 else None


async def _expand(product_id: str, coordinate: str, exclude: set[int], lang: str) -> _Expansion:
    """One ref per member of the dimension marked '*' in `coordinate`, less its total."""
    parts = coordinate.split(".")
    stars = [i for i, p in enumerate(parts) if p.strip() == "*"]
    if len(stars) != 1:
        raise compute.error(
            lang,
            "coordinate needs exactly one '*', at the dimension to rank across (e.g. "
            "'*.7.1.1.1.1' ranks every Geography member of 14-10-0287).",
            "coordinate exige exactement un '*', à la dimension sur laquelle classer (p. ex. "
            "'*.7.1.1.1.1' classe chaque membre Géographie de 14-10-0287).",
        )
    position = stars[0] + 1
    pid = wds.normalize_product_id(product_id)
    cube, _ = await wds.cube_metadata_raw(pid)
    dimension = next(
        (
            d
            for d in list_or_empty(cube, "dimension")
            if int(d.get("dimensionPositionId", 0)) == position
        ),
        None,
    )
    if dimension is None:
        raise compute.error(
            lang,
            f"Table {context.table_number(pid)} has no dimension {position}.",
            f"Le tableau {context.table_number(pid)} n'a pas de dimension {position}.",
        )
    suffix = "Fr" if lang == "fr" else "En"
    refs: list[SeriesRef] = []
    names: dict[str, str] = {}
    members = list_or_empty(dimension, "member")
    total_id = _total_member(dimension, members)
    total: str | None = None
    by_id = {int(m["memberId"]): m for m in members}
    containers: dict[str, set[str]] = {}

    def name(member_id: int) -> str:
        member = by_id[member_id]
        return member.get(f"memberName{suffix}") or member.get("memberNameEn") or str(member_id)

    for member_id, member in by_id.items():
        if member_id in exclude:
            continue
        parts[stars[0]] = str(member_id)
        coord = ".".join(parts)
        names[coord] = name(member_id)
        if member_id == total_id:
            total = coord
            continue
        refs.append(SeriesRef(product_id=str(pid), coordinate=coord))
        seen: set[int] = set()
        parent = member.get("parentMemberId")
        while parent is not None and int(parent) in by_id and int(parent) not in seen:
            seen.add(int(parent))
            parent = by_id[int(parent)].get("parentMemberId")
        containers[names[coord]] = {name(i) for i in seen if i != total_id}
    if not refs:
        raise compute.error(lang, "Every member was excluded.", "Tous les membres ont été exclus.")
    if len(refs) > MAX_RANKED:
        raise compute.error(
            lang,
            f"That dimension has {len(refs)} members; at most {MAX_RANKED} are ranked in one "
            "call. Fix: exclude members (exclude_member_ids) or pass the series one by one.",
            f"Cette dimension compte {len(refs)} membres ; au plus {MAX_RANKED} sont classés "
            "par appel. Solution : excluez des membres (exclude_member_ids) ou passez les "
            "séries une à une.",
        )
    return _Expansion(refs, names, total, containers)


async def rank(
    series: list[SeriesRef] | None,
    *,
    product_id: str | None,
    coordinate: str | None,
    exclude_member_ids: list[int] | None,
    period: str | None,
    order: str,
    frequency: str | None,
    aggregation: Aggregation,
    lang: str,
) -> RankResult:
    lang = normalize_lang(lang)
    wds.use_lang(lang)
    freq = _check_frequency(frequency, lang)
    member_names: dict[int, str] = {}
    dropped: list[str] = []
    containers: dict[str, set[str]] = {}
    total_ref: SeriesRef | None = None
    if series and (product_id or coordinate):
        raise compute.error(
            lang,
            "Pass either series or product_id with coordinate, not both.",
            "Passez soit series, soit product_id avec coordinate, pas les deux.",
        )
    if product_id and coordinate:
        expanded = await _expand(product_id, coordinate, set(exclude_member_ids or []), lang)
        refs, member_names, dropped = await _existing(expanded.refs, expanded.names, lang)
        containers = expanded.containers
        if expanded.total:
            try:
                info = await wds.get_series_info_from_cube_pid_coord(
                    str(wds.normalize_product_id(product_id)), expanded.total
                )
            except NotFound:
                pass  # the table has no such series, so there is no total to show
            else:
                total_ref = SeriesRef(vector_id=info.vector_id)
                member_names[info.vector_id] = expanded.names[expanded.total]
    elif series:
        refs = series
    else:
        raise compute.error(
            lang,
            "Give the series to rank: series (2 or more), or product_id with a coordinate "
            "holding one '*' at the dimension to rank across.",
            "Donnez les séries à classer : series (2 ou plus), ou product_id avec une "
            "coordinate portant un '*' à la dimension sur laquelle classer.",
        )
    if not 2 <= len(refs) <= MAX_RANKED:
        raise compute.error(
            lang,
            f"Ranking needs 2 to {MAX_RANKED} series, got {len(refs)}.",
            f"Le classement exige de 2 à {MAX_RANKED} séries, reçu {len(refs)}.",
        )
    wanted = [*refs, total_ref] if total_ref else refs
    if period:
        first, last = compute.window(period, period, lang)
        if freq is not None and first is not None:
            first = period_start(first, PERIODS_PER_YEAR[freq])
        loaded = await load(wanted, first=first, last=last, latest_n=None, lang=lang)
    elif freq is None:
        loaded = await load(wanted, first=None, last=None, latest_n=12, lang=lang)
    else:
        loaded = await load(
            wanted, first=date(_today().year - 3, 1, 1), last=None, latest_n=None, lang=lang
        )
    for ref, item in zip(wanted, loaded, strict=True):
        if ref.vector_id in member_names:
            item.member_name = member_names[ref.vector_id]
    total = loaded.pop() if total_ref else None
    unit = compute.check_units(loaded, lang)
    descending = order != "ascending"
    ranked, entries, ppy, notes = compute.rank(
        loaded,
        period=period,
        descending=descending,
        frequency=freq,
        aggregation=aggregation,
        lang=lang,
    )
    not_ranked = (
        compute.entry_at(total, ranked, frequency=freq, aggregation=aggregation, lang=lang)
        if total
        else None
    )
    notes.extend(_level_notes(loaded, not_ranked, containers, lang))
    if any(s.info.scale_multiplier != 1 for s in loaded):
        notes.append(
            pick(
                lang,
                "Values are in full units (published value × scale factor).",
                "Valeurs en unités entières (valeur publiée × facteur d'échelle).",
            )
        )
    if dropped and product_id:
        table = context.table_number(wds.normalize_product_id(product_id))
        notes.append(
            pick(
                lang,
                f"Not ranked, no series for this coordinate in table {table}: "
                f"{', '.join(dropped)}.",
                f"Non classés, aucune série pour cette coordonnée dans le tableau {table} : "
                f"{', '.join(dropped)}.",
            )
        )
    formula = pick(
        lang,
        f"Values for {ranked} sorted {'highest' if descending else 'lowest'} first; equal "
        "values share a rank and the next rank skips (1, 2, 2, 4)"
        + (f"; each value is the {aggregation.replace('_', ' ')} of the period" if freq else "")
        + ".",
        f"Valeurs de {ranked} triées de la plus {'élevée' if descending else 'faible'} à la "
        "plus " + ("faible" if descending else "élevée") + " ; les valeurs égales partagent un "
        "rang et le rang suivant est sauté (1, 2, 2, 4)"
        + (f" ; chaque valeur est {compute._AGG_FR[aggregation]} de la période" if freq else "")
        + ".",
    )
    return RankResult(
        period=ranked,
        order="descending" if descending else "ascending",
        frequency=frequency_name(ppy, lang),
        aggregation=aggregation if freq is not None else None,
        unit=unit,
        formula=formula,
        entries=entries,
        total=not_ranked,
        notes=notes,
        provenance=_provenance(loaded, "calc.RankResult", lang),
    )


def _level_notes(
    ranked: list[Loaded], total: RankEntry | None, containers: dict[str, set[str]], lang: str
) -> list[str]:
    """What the ranking says about members that contain others: Canada, a province and its city."""
    notes: list[str] = []
    if total:
        notes.append(
            pick(
                lang,
                f"{total.label} contains the others, so it is given apart (`total`), not ranked.",
                f"{total.label} englobe les autres : sa valeur est donnée à part (`total`), hors "
                "classement.",
            )
        )
    names = [s.member_name or s.info.geography or "" for s in ranked]
    if not containers and "canada" in {n.casefold() for n in names} and len(set(names)) > 1:
        notes.append(
            pick(
                lang,
                "Canada was in the series given, so it takes a rank although it contains the "
                "other places. Fix: leave it out to rank the places alone.",
                "Le Canada figure parmi les séries fournies : il occupe un rang alors qu'il "
                "englobe les autres lieux. Solution : retirez-le pour classer les lieux seuls.",
            )
        )
    wider = sorted({c for n in names for c in containers.get(n, ())} & set(names))
    if wider:
        shown = ", ".join(wider[:5]) + (", …" if len(wider) > 5 else "")
        notes.append(
            pick(
                lang,
                f"The ranking mixes levels: {shown} contain other members ranked here. Fix: "
                "drop one level with exclude_member_ids.",
                f"Le classement mêle des niveaux : {shown} englobent d'autres membres classés "
                "ici. Solution : retirez un niveau avec exclude_member_ids.",
            )
        )
    return notes


async def _existing(
    refs: list[SeriesRef], names: dict[str, str], lang: str
) -> tuple[list[SeriesRef], dict[int, str], list[str]]:
    """The refs whose coordinate is a series in the table (a table need not hold
    every combination of members), as vector ids, with each one's member name, and
    the names of the members left out (the caller says so: a place missing from a
    ranking must be named). Fails only when none is."""

    async def one(ref: SeriesRef) -> tuple[int, str] | None:
        try:
            info = await wds.get_series_info_from_cube_pid_coord(
                str(ref.product_id), str(ref.coordinate)
            )
        except NotFound:
            return None
        return info.vector_id, names.get(str(ref.coordinate), str(ref.coordinate))

    results = await asyncio.gather(*(one(r) for r in refs))
    found = [r for r in results if r is not None]
    dropped = [
        names.get(str(ref.coordinate), str(ref.coordinate))
        for ref, result in zip(refs, results, strict=True)
        if result is None
    ]
    if not found:
        raise compute.not_found(
            lang,
            "No member of that dimension forms a series with the rest of the coordinate. Fix: "
            "check the coordinate with wds_get_cube_metadata.",
            "Aucun membre de cette dimension ne forme une série avec le reste de la "
            "coordonnée. Solution : vérifiez la coordonnée avec wds_get_cube_metadata.",
        )
    return [SeriesRef(vector_id=v) for v, _ in found], dict(found), dropped


async def growth(
    series: SeriesRef,
    *,
    start: str,
    end: str,
    frequency: str | None,
    aggregation: Aggregation,
    lang: str,
) -> GrowthResult:
    lang = normalize_lang(lang)
    wds.use_lang(lang)
    freq = _check_frequency(frequency, lang)
    first, last = compute.window(start, end, lang)
    if freq is not None and first is not None:
        first = period_start(first, PERIODS_PER_YEAR[freq])
    (loaded,) = await load([series], first=first, last=last, latest_n=None, lang=lang)
    first_key, last_key, start_value, end_value, years, ppy, notes = compute.cagr(
        loaded, start=start, end=end, frequency=freq, aggregation=aggregation, lang=lang
    )
    start_label, end_label = period_label(first_key, ppy), period_label(last_key, ppy)
    used = [
        SeriesValue(
            period=start_label, value=start_value, status=compute.flag_at(loaded, first_key, ppy)
        ),
        SeriesValue(
            period=end_label, value=end_value, status=compute.flag_at(loaded, last_key, ppy)
        ),
    ]
    notes.extend(
        compute.flag_note(
            [f"{loaded.info.id} {v.period} ({v.status})" for v in used if v.status], lang
        )
    )
    return GrowthResult(
        series=_with_values(loaded, used),
        start_period=start_label,
        end_period=end_label,
        start_value=start_value,
        end_value=end_value,
        years=years,
        cagr_percent=compute.growth_rate(start_value, end_value, years),
        total_change_percent=(end_value / start_value - 1) * 100,
        frequency=frequency_name(ppy, lang),
        aggregation=aggregation if freq is not None else None,
        formula=compute.cagr_formula(loaded, start_label, end_label, years, ppy, lang),
        notes=notes,
        provenance=_provenance([loaded], "calc.GrowthResult", lang),
    )


async def count_changes(
    series: SeriesRef,
    *,
    start: str,
    end: str | None,
    threshold: float,
    lang: str,
) -> ChangeCountResult:
    lang = normalize_lang(lang)
    wds.use_lang(lang)
    if threshold < 0:
        raise compute.error(lang, "threshold must be 0 or more.", "threshold doit être 0 ou plus.")
    first, last = compute.window(start, end, lang)
    assert first is not None
    last = last or _today()
    # A year earlier: the last value before the window is the baseline its
    # first value is compared with (a quarterly series' is up to 3 months back).
    (loaded,) = await load(
        [series],
        first=shift_months(first, -12),
        last=last,
        latest_n=None,
        lang=lang,
        whole_window=True,
    )
    baseline, events, _, notes = compute.count_changes(
        loaded, first=first, last=last, threshold=threshold, lang=lang
    )
    if loaded.rate:
        change_unit = pick(lang, "percentage points", "points de pourcentage")
    else:
        # Values are in full units, so the changes and the threshold are too: "Persons",
        # not the published "Persons in thousands".
        change_unit = compute.full_unit(loaded) or pick(
            lang, "the series' unit", "l'unité de la série"
        )
    if loaded.info.scale_multiplier != 1:
        notes.append(
            pick(
                lang,
                f"Values are in full units (published value × "
                f"{compute.number(loaded.info.scale_multiplier, lang)}), so the threshold and "
                f"each change are in {change_unit}, not in the published scale.",
                f"Les valeurs sont en unités entières (valeur publiée × "
                f"{compute.number(loaded.info.scale_multiplier, lang)}) : le seuil et chaque "
                f"variation sont en {change_unit}, pas dans l'échelle publiée.",
            )
        )
    used = ([baseline] if baseline else []) + [
        SeriesValue(period=e.period, value=e.value, status=e.status) for e in events
    ]
    increases = sum(1 for e in events if e.change > 0)
    ppy = loaded.info.periods_per_year
    end_label = period_label(period_start(last, ppy), ppy) if ppy else last.isoformat()
    start_label = period_label(period_start(first, ppy), ppy) if ppy else first.isoformat()
    size = (
        pick(
            lang,
            f"the change is at least {compute.number(threshold, lang)} {change_unit} up or down",
            f"la variation est d'au moins {compute.number(threshold, lang)} {change_unit}, à la hausse "
            "ou à la baisse",
        )
        if threshold > 0
        else pick(
            lang,
            "the value differs from the previous one (threshold 0: every change)",
            "la valeur diffère de la précédente (seuil 0 : toute variation)",
        )
    )
    formula = pick(
        lang,
        f"change = value − previous published value of {loaded.info.id}, for each value from "
        f"{start_label} to {end_label}; counted when {size}.",
        f"variation = valeur − valeur publiée précédente de {loaded.info.id}, pour chaque "
        f"valeur de {start_label} à {end_label} ; comptée quand {size}.",
    )
    return ChangeCountResult(
        series=_with_values(loaded, used),
        start=start_label,
        end=end_label,
        changes=len(events),
        increases=increases,
        decreases=len(events) - increases,
        threshold=threshold,
        change_unit=change_unit,
        baseline=baseline,
        events=events,
        formula=formula,
        notes=notes,
        provenance=_provenance([loaded], "calc.ChangeCountResult", lang),
    )


__all__ = ["count_changes", "deflate", "growth", "load", "rank", "ratio"]
