"""Client for the IESO public reports (reports-public.ieso.ca/public).

Confirmed live 2026-09-29:

- Reports are static files in per-report folders. The undated
  `PUB_<Report>.xml` is the latest publication; `PUB_<Report>_YYYYMMDD.xml`
  (and `_YYYYMMDDHH.xml` for hourly reports) are dated copies kept for about
  three months. A missing file is an HTTP 404 HTML page.
- Hourly Demand: `Demand/PUB_Demand_<year>.csv`, three `\\` comment lines,
  then `Date,Hour,Market Demand,Ontario Demand`. The current-year file ends
  about a day behind the clock (2026-09-28 hour 1 on 2026-09-29).
- Generator output by fuel: one XML per year (7.9 MB for 2025), hours as
  `HourlyData/FuelTotal/EnergyValue/{OutputQuality,Output}`. OutputQuality is
  the number of unavailable data points as a negative integer (0 to -30 in the
  2025 file, about 7,500 of 59,000 values below 0). Those values come with an
  `Output` (gas 3247 MW at quality -1), so a negative quality means "some
  units not reported", not "no value"; `Output` itself is absent for a few
  fuel-hours; a `CONTROL ACTIONS` fuel appears on 24.
- Prices: HOEP ended with the 2025-05-01 market renewal (`DispUnconsHOEP` is
  an empty folder); its successor is the Ontario Zonal Price, published as
  `DAHourlyOntarioZonalPrice` (24 hours, tomorrow's file appears about 12:30
  EST) and `RealtimeOntarioZonalPrice` (12 five-minute intervals per hour).
- RealtimeTotals XML carries `ONTARIO DEMAND` per interval; its CSV twin does
  not, so the XML is used.
- Adequacy3 dated files exist for roughly the previous three months through
  34 days ahead; the undated file is the furthest-out day, not today.
  Future days have empty elements for many series.
- IntertieScheduleFlow: hourly `Import`/`Export` schedules per zone and
  5-minute `Actual` flows; positive flow is an export from Ontario.
"""

from __future__ import annotations

import csv
import re
import statistics
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from typing import NoReturn

import httpx
from defusedxml import DefusedXmlException
from defusedxml import ElementTree as DefusedET

from maplestats_mcp.modules.electricity import constants
from maplestats_mcp.modules.electricity.schemas import (
    AdequacyHour,
    AdequacyOutlook,
    DemandHour,
    FuelHour,
    FuelTotal,
    HoepHistory,
    HoepMonth,
    HourlyDemand,
    IntertieFlows,
    IntertieSchedule,
    IntertieZone,
    PriceMarket,
    PricePoint,
    RealtimeDemand,
    RealtimeInterval,
    SupplyByFuel,
    ZonalPrices,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_typed
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import get_raw
from maplestats_mcp.shared.i18n import error_key, fr_number, french_spacing
from maplestats_mcp.shared.i18n import t as i18n_text
from maplestats_mcp.shared.licences import IESO_TERMS
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_IESO_TZ = timezone(timedelta(hours=constants.IESO_UTC_OFFSET_HOURS))
# HOEP ended with the 2025-05-01 market renewal, so 2025 (to April) is the last
# year IESO publishes; it does not move with the calendar.
_LAST_HOEP_YEAR = 2025


def _raise(exc_cls: type[ValueError], en: str, fr: str, lang: str) -> NoReturn:
    """English as before; French in the typed template ("Entrée invalide : ...")."""
    if lang == "fr":
        raise_typed(exc_cls, fr, "fr")
    raise exc_cls(en)


def _say(en: str, fr: str, lang: str) -> str:
    """The English text, or the French one with no-break spaces."""
    return french_spacing(fr) if lang == "fr" else en


def _error(exc_cls: type[ValueError], en: str, fr: str, lang: str) -> ValueError:
    """The error to raise with `from`: English as before, French in the typed template."""
    return exc_cls(i18n_text(error_key(exc_cls), "fr", detail=fr) if lang == "fr" else en)


# Said with lang="fr" only: IESO publishes its files in English.
_ENGLISH_SOURCE_FR = french_spacing(
    "Les fichiers de la SIERE n'existent qu'en anglais ; les noms de champs et de zones "
    "sont reproduits tels quels."
)


def ieso_today() -> date:
    return datetime.now(UTC).astimezone(_IESO_TZ).date()


# ---------------------------------------------------------------- fetching


async def _get_text(path: str, context: str, lang: str = "en") -> str:
    await _LIMITER.acquire()
    try:
        response = await get_raw(f"{constants.BASE_URL}/{path}")
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        # A whole-year file ("PUB_Demand_2027.csv") is not one of the dated copies.
        if status == 404 and re.search(r"_\d{4}\.(?:csv|xml)$", path):
            raise _error(
                NotFound,
                f"electricity:{context} has no published file at {path}: IESO has not posted "
                "that year's file. Early in January the new year has none; omit year for the "
                "latest.",
                f"electricity:{context} : aucun fichier publié à {path} : la SIERE n'a pas mis "
                "en ligne le fichier de cette année. Au début de janvier, la nouvelle année "
                "n'en a pas encore ; omettez year pour les données les plus récentes.",
                lang,
            ) from exc
        if status == 404:
            raise _error(
                NotFound,
                f"electricity:{context} has no published file at {path}. IESO keeps dated "
                "files for about three months; check the date, or omit it for the latest.",
                f"electricity:{context} : aucun fichier publié à {path}. La SIERE garde les "
                "fichiers datés environ trois mois ; vérifiez la date, ou omettez-la pour le "
                "plus récent.",
                lang,
            ) from exc
        raise _error(
            UpstreamError,
            f"electricity:{context} returned HTTP {status}.",
            f"electricity:{context} a renvoyé HTTP {status}.",
            lang,
        ) from exc
    except httpx.HTTPError as exc:
        raise _error(
            UpstreamUnavailable,
            f"electricity:{context} did not respond in time.",
            f"electricity:{context} n'a pas répondu à temps.",
            lang,
        ) from exc
    return response.text


_LICENCE = IESO_TERMS  # every reproduction must carry the IESO copyright notice


def _limits(extra: str = "", extra_fr: str = "", lang: str = "en") -> str | None:
    if lang == "fr":
        return " ".join(part for part in (french_spacing(extra_fr), _ENGLISH_SOURCE_FR) if part)
    return extra or None


# -------------------------------------------------------------- XML helpers


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(element: ET.Element | None, name: str) -> list[ET.Element]:
    if element is None:
        return []
    return [child for child in element if _local(child.tag) == name]


def _child(element: ET.Element | None, name: str) -> ET.Element | None:
    found = _children(element, name)
    return found[0] if found else None


def _text(element: ET.Element | None, name: str) -> str | None:
    node = _child(element, name)
    if node is None or node.text is None or not node.text.strip():
        return None
    return node.text.strip()


def _number(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _index(element: ET.Element | None, name: str, context: str, lang: str = "en") -> int:
    """An hour or interval number the row is keyed by.

    A missing or non-numeric one used to become 0, which reads as a real
    hour; the files checked live always carry it, so its absence means the
    layout changed and is an error.
    """
    value = _number(_text(element, name))
    if value is None:
        _raise(
            UpstreamError,
            f"electricity:{context}: a row has no {name}; the file layout may have changed.",
            f"electricity:{context} : une ligne n'a pas de {name} ; la structure du fichier a "
            "peut-être changé.",
            lang,
        )
    return int(value)


def _parse_xml(text: str, context: str, lang: str = "en") -> ET.Element:
    try:
        return DefusedET.fromstring(text.encode("utf-8"))
    except (ET.ParseError, DefusedXmlException) as exc:
        raise _error(
            UpstreamError,
            f"electricity:{context} returned XML that did not parse.",
            f"electricity:{context} a renvoyé un XML illisible.",
            lang,
        ) from exc


def _hourly_series(container: ET.Element | None) -> dict[int, float | None]:
    """Map DeliveryHour -> value for a container of <X><DeliveryHour/><Value/></X>.

    The value element differs by series (EnergyMW, EnergyMWhr, AvgDemand) and is
    missing when IESO has no value yet, so read the first non-hour child.
    """
    series: dict[int, float | None] = {}
    if container is None:
        return series
    for item in container:
        hour = _number(_text(item, "DeliveryHour"))
        if hour is None:
            continue
        value = next((c for c in item if _local(c.tag) != "DeliveryHour"), None)
        series[int(hour)] = _number(value.text) if value is not None and value.text else None
    return series


def _date_from_text(value: str | None, context: str, lang: str = "en") -> date:
    try:
        return date.fromisoformat(value or "")
    except ValueError as exc:
        raise _error(
            UpstreamError,
            f"electricity:{context} has no valid delivery date.",
            f"electricity:{context} n'a pas de date de livraison valide.",
            lang,
        ) from exc


def _dated_path(folder: str, report: str, target: date | None, hour: int | None = None) -> str:
    if target is None:
        return f"{folder}/PUB_{report}.xml"
    stamp = target.strftime("%Y%m%d") + (f"{hour:02d}" if hour is not None else "")
    return f"{folder}/PUB_{report}_{stamp}.xml"


def _parse_date(value: str | None, name: str, lang: str = "en") -> date | None:
    if value is None or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise _error(
            InvalidInput,
            f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}.",
            f"{name} doit être une date ISO (AAAA-MM-JJ), reçu {value!r}.",
            lang,
        ) from exc


def _check_hour(hour: int | None, lang: str = "en") -> None:
    if hour is not None and not 1 <= hour <= 24:
        _raise(
            InvalidInput,
            f"hour must be 1-24 (hour ending, EST), got {hour}.",
            f"hour doit être compris entre 1 et 24 (heure de fin, HNE), reçu {hour}.",
            lang,
        )


def _check_limit(limit: int, lang: str = "en") -> None:
    if not 1 <= limit <= constants.MAX_LIMIT:
        _raise(
            InvalidInput,
            f"limit must be between 1 and {constants.MAX_LIMIT}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.MAX_LIMIT}, reçu {limit}.",
            lang,
        )


def _year_for_range(
    year: int | None, start: date | None, end: date | None, first: int, lang: str = "en"
) -> int:
    if start and end and start > end:
        _raise(
            InvalidInput,
            "start_date must not be after end_date.",
            "start_date ne doit pas être postérieur à end_date.",
            lang,
        )
    if start and end and start.year != end.year:
        _raise(
            InvalidInput,
            "IESO publishes one file per calendar year; use one year per call.",
            "la SIERE publie un fichier par année civile ; une seule année par appel.",
            lang,
        )
    anchor = start or end
    if year and anchor and anchor.year != year:
        _raise(
            InvalidInput,
            "year does not match the year of start_date/end_date.",
            "year ne correspond pas à l'année de start_date/end_date.",
            lang,
        )
    chosen = year or (anchor or ieso_today()).year
    last = ieso_today().year
    if not first <= chosen <= last:
        _raise(
            InvalidInput,
            f"year must be between {first} and {last}, got {chosen}.",
            f"year doit être compris entre {first} et {last}, reçu {chosen}.",
            lang,
        )
    return chosen


def _ttl_for_year(year: int) -> int:
    if year == ieso_today().year:
        return constants.CACHE_TTL_HOURLY_SECONDS
    return constants.CACHE_TTL_ARCHIVE_SECONDS


async def _year_rows[T](
    chosen: int,
    first: int,
    limit: int,
    *,
    kind: str,
    load: Callable[[int], Awaitable[list[T]]],
    in_range: Callable[[T], bool],
    latest: bool,
) -> tuple[list[T], bool, list[int]]:
    """The rows of `chosen` year's file, with the year before ahead of them when
    the latest hours need it.

    IESO publishes one file per calendar year, and in the first days of a year
    the new file is absent or holds fewer hours than were asked for (the
    current-year file ends about a day behind the clock). The latest `limit`
    hours would then fail with a 404 or come back short, so the year before is
    read too and the hours are the last of both. The same happens at any time of
    the year for a `limit` above the hours so far (2,000 in mid-February reads the
    year before, a file of about 8 MB): it returns what was asked for, and the
    limits note says the year before was read. That is for a call with no
    year, no start date and no end date (`latest`) and the year now running only:
    an end date in an earlier year asks for that year's file alone.
    Returns the rows in time order, whether every read came from the cache, and
    the years read, oldest first.
    """
    ttl = _ttl_for_year(chosen)
    top_up = latest and chosen == ieso_today().year and chosen > first

    async def read(year: int) -> tuple[list[T], bool]:
        return await cached_fetch(f"electricity:{kind}:{year}", ttl, lambda: load(year))

    rows: list[T] = []
    cached = True
    years: list[int] = []
    try:
        rows, cached = await read(chosen)
        years.append(chosen)
    except NotFound:
        # Only the file of the year now running can be missing for want of time;
        # a past year without a file is an error, not a reason to read another.
        if not top_up:
            raise
    if top_up and sum(1 for row in rows if in_range(row)) < limit:
        try:
            earlier, earlier_cached = await read(chosen - 1)
        except NotFound:
            if not rows:
                raise
        else:
            rows = earlier + rows
            cached = cached and earlier_cached
            years.insert(0, chosen - 1)
    return rows, cached, years


def _years_note(
    years: list[int], chosen: int, limit: int, matched: Sequence[DemandHour | FuelHour]
) -> tuple[str, str]:
    """What limits says when the year before was read: (English, French), or empty.

    `matched` is the hours the summary figures cover, which then are the hours
    returned: the whole previous file would be a year of hours under a result that
    names this year.
    """
    before = chosen - 1
    if years not in ([before, chosen], [before]) or not matched:
        return "", ""
    span = f"{len(matched):,} hours returned ({matched[0].date.isoformat()} to {matched[-1].date.isoformat()})"
    span_fr = f"{fr_number(len(matched))} heures renvoyées (du {matched[0].date.isoformat()} au {matched[-1].date.isoformat()})"
    if years == [before, chosen]:
        english = (
            f" The {chosen} file held fewer than the {limit} hours asked for, so the last "
            f"hours of the {before} file are included; the summary figures and rows_matched "
            f"cover only the {span}."
        )
        french = (
            f" Le fichier de {chosen} contenait moins que les {limit} heures demandées ; les "
            f"dernières heures du fichier de {before} sont donc incluses ; les chiffres de "
            f"synthèse et rows_matched ne couvrent que les {span_fr}."
        )
        return english, french
    english = (
        f" The {chosen} file is not published yet, so the rows come from the {before} file; "
        f"the summary figures and rows_matched cover only the {span}."
    )
    french = (
        f" Le fichier de {chosen} n'est pas encore publié ; les lignes viennent du fichier "
        f"de {before} ; les chiffres de synthèse et rows_matched ne couvrent que les {span_fr}."
    )
    return english, french


# ------------------------------------------------------------------ demand


def parse_demand_csv(text: str, lang: str = "en") -> list[DemandHour]:
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("\\")]
    reader = csv.DictReader(lines)
    needed = {"Date", "Hour", "Market Demand", "Ontario Demand"}
    if not reader.fieldnames or not needed <= set(reader.fieldnames):
        _raise(
            UpstreamError,
            "electricity:hourly_demand CSV no longer has the expected columns.",
            "le CSV electricity:hourly_demand n'a plus les colonnes attendues.",
            lang,
        )

    def whole(value: str | None) -> int | None:
        number = _number(value)
        return None if number is None else int(number)

    rows = []
    for record in reader:
        hour = whole(record["Hour"])
        if hour is None:
            continue
        rows.append(
            DemandHour(
                date=_date_from_text(record["Date"], "hourly_demand", lang),
                hour_ending=hour,
                market_demand_mw=whole(record["Market Demand"]),
                ontario_demand_mw=whole(record["Ontario Demand"]),
            )
        )
    return rows


async def get_hourly_demand(
    year: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = constants.DEFAULT_LIMIT,
    *,
    lang: str = "en",
) -> HourlyDemand:
    _check_limit(limit, lang)
    start, end = (
        _parse_date(start_date, "start_date", lang),
        _parse_date(end_date, "end_date", lang),
    )
    chosen = _year_for_range(year, start, end, constants.FIRST_DEMAND_YEAR, lang)

    async def load(file_year: int) -> list[DemandHour]:
        path = f"Demand/PUB_Demand_{file_year}.csv"
        return parse_demand_csv(await _get_text(path, "hourly_demand", lang), lang)

    def in_range(row: DemandHour) -> bool:
        return (start is None or row.date >= start) and (end is None or row.date <= end)

    all_rows, was_cached, years = await _year_rows(
        chosen,
        constants.FIRST_DEMAND_YEAR,
        limit,
        kind="demand",
        load=load,
        in_range=in_range,
        latest=year is None and start is None and end is None,
    )
    path = f"Demand/PUB_Demand_{years[-1]}.csv"
    matched = [row for row in all_rows if in_range(row)]
    if years != [chosen]:
        # The year before was read only to fill `limit` hours: the peak, the average
        # and rows_matched cover the hours returned, not that whole file.
        matched = matched[-limit:]
    years_en, years_fr = _years_note(years, chosen, limit, matched)
    # From a start, the first rows after it; otherwise the last rows, which
    # with only an end date are the ones up to that end.
    shown = matched[:limit] if start else matched[-limit:]
    valid = [row for row in matched if row.ontario_demand_mw is not None]
    peak = max(valid, key=lambda row: row.ontario_demand_mw or 0, default=None)
    return HourlyDemand(
        year=years[-1],
        rows=shown,
        rows_matched=len(matched),
        peak_ontario_demand_mw=peak.ontario_demand_mw if peak else None,
        peak_date=peak.date if peak else None,
        peak_hour_ending=peak.hour_ending if peak else None,
        # Blank demand cells are skipped, not treated as zero.
        average_ontario_demand_mw=(
            round(statistics.fmean(r.ontario_demand_mw or 0 for r in valid), 1) if valid else None
        ),
        last_row_date=all_rows[-1].date if all_rows else None,
        provenance=make_provenance(
            source=constants.SOURCE,
            url=f"{constants.BASE_URL}/{path}",
            cached=was_cached,
            schema_name="electricity.HourlyDemand",
            freshness=_say(
                "current-year file refreshed daily; lags the clock by about a day",
                "fichier de l'année en cours mis à jour chaque jour ; environ un jour de retard",
                lang,
            ),
            coverage=_say(
                "Ontario only (IESO-controlled grid)",
                "Ontario seulement (réseau géré par la SIERE)",
                lang,
            ),
            licence=_LICENCE,
            limits=_limits(
                f"Rows capped at {limit}; peak and average cover all {len(matched)} matched hours."
                + years_en,
                f"Lignes plafonnées à {limit} ; la pointe et la moyenne couvrent les "
                f"{len(matched)} heures retenues." + years_fr,
                lang,
            ),
            lang=lang,
        ),
    )


async def get_realtime_demand(
    date_text: str | None = None, hour: int | None = None, *, lang: str = "en"
) -> RealtimeDemand:
    _check_hour(hour, lang)
    target = _parse_date(date_text, "date", lang)
    if (target is None) != (hour is None):
        _raise(
            InvalidInput,
            "Give both date and hour for a past hour, or neither for the latest.",
            "donnez date et hour pour une heure passée, ou ni l'un ni l'autre pour la plus "
            "récente.",
            lang,
        )
    path = _dated_path("RealtimeTotals", "RealtimeTotals", target, hour)

    async def fetch() -> str:
        return await _get_text(path, "realtime_demand", lang)

    text, was_cached = await cached_fetch(
        f"electricity:{path}", constants.CACHE_TTL_LATEST_SECONDS, fetch
    )
    root = _parse_xml(text, "realtime_demand", lang)
    body = _child(root, "DocBody")
    if body is None:
        _raise(
            UpstreamError,
            "electricity:realtime_demand has no DocBody.",
            "electricity:realtime_demand n'a pas de DocBody.",
            lang,
        )
    intervals = []
    for item in _children(_child(body, "Energies"), "IntervalEnergy"):
        quantities = {
            (_text(mq, "MarketQuantity") or "").upper(): _number(_text(mq, "EnergyMW"))
            for mq in _children(item, "MQ")
        }
        number = _index(item, "Interval", "realtime_demand", lang)
        intervals.append(
            RealtimeInterval(
                interval=number,
                minute_ending=number * 5,
                ontario_demand_mw=quantities.get("ONTARIO DEMAND"),
                total_energy_mw=quantities.get("TOTAL ENERGY"),
                total_load_mw=quantities.get("TOTAL LOAD"),
                total_loss_mw=quantities.get("TOTAL LOSS"),
                flag=_text(item, "Flag"),
            )
        )
    demands = [i.ontario_demand_mw for i in intervals if i.ontario_demand_mw is not None]
    return RealtimeDemand(
        delivery_date=_date_from_text(_text(body, "DeliveryDate"), "realtime_demand", lang),
        delivery_hour=_index(body, "DeliveryHour", "realtime_demand", lang),
        intervals=intervals,
        average_ontario_demand_mw=round(statistics.fmean(demands), 1) if demands else None,
        created_at=_text(_child(root, "DocHeader"), "CreatedAt"),
        provenance=make_provenance(
            source=constants.SOURCE,
            url=f"{constants.BASE_URL}/{path}",
            cached=was_cached,
            schema_name="electricity.RealtimeDemand",
            freshness=_say(
                "updated about every hour with 12 five-minute intervals",
                "mis à jour environ toutes les heures, en 12 intervalles de cinq minutes",
                lang,
            ),
            licence=_LICENCE,
            limits=_limits(
                "One delivery hour per call; dated files are kept about three months. "
                f"average_ontario_demand_mw is computed here from {len(demands)} of the "
                f"{len(intervals)} intervals (those with a demand value).",
                "Une heure de livraison par appel ; les fichiers datés sont gardés environ "
                "trois mois. average_ontario_demand_mw est calculé ici à partir de "
                f"{len(demands)} des {len(intervals)} intervalles (ceux qui ont une valeur "
                "de demande).",
                lang,
            ),
            lang=lang,
        ),
    )


# ------------------------------------------------------------ supply / fuel


def parse_fuel_xml(text: str, lang: str = "en") -> list[FuelHour]:
    root = _parse_xml(text, "supply_by_fuel", lang)
    body = _child(root, "DocBody")
    rows: list[FuelHour] = []
    for day in _children(body, "DailyData"):
        day_date = _date_from_text(_text(day, "Day"), "supply_by_fuel", lang)
        for hourly in _children(day, "HourlyData"):
            output: dict[str, int | None] = {}
            without_output: list[str] = []
            unavailable: dict[str, int] = {}
            for total in _children(hourly, "FuelTotal"):
                fuel = (_text(total, "Fuel") or "").lower().replace(" ", "_")
                value = _child(total, "EnergyValue")
                amount = _number(_text(value, "Output"))
                output[fuel] = None if amount is None else int(amount)
                quality = _number(_text(value, "OutputQuality"))
                if amount is None:
                    without_output.append(fuel)
                elif quality is not None and quality < 0:
                    unavailable[fuel] = int(-quality)
            rows.append(
                FuelHour(
                    date=day_date,
                    hour_ending=_index(hourly, "Hour", "supply_by_fuel", lang),
                    output_mw=output,
                    fuels_without_output=without_output,
                    unavailable_data_points=unavailable,
                )
            )
    if not rows:
        _raise(
            UpstreamError,
            "electricity:supply_by_fuel file has no DailyData.",
            "le fichier electricity:supply_by_fuel n'a pas de DailyData.",
            lang,
        )
    return rows


async def get_supply_by_fuel(
    year: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = constants.DEFAULT_LIMIT,
    *,
    lang: str = "en",
) -> SupplyByFuel:
    _check_limit(limit, lang)
    start, end = (
        _parse_date(start_date, "start_date", lang),
        _parse_date(end_date, "end_date", lang),
    )
    chosen = _year_for_range(year, start, end, constants.FIRST_FUEL_YEAR, lang)

    async def load(file_year: int) -> list[FuelHour]:
        path = f"GenOutputbyFuelHourly/PUB_GenOutputbyFuelHourly_{file_year}.xml"
        return parse_fuel_xml(await _get_text(path, "supply_by_fuel", lang), lang)

    def in_range(row: FuelHour) -> bool:
        return (start is None or row.date >= start) and (end is None or row.date <= end)

    all_rows, was_cached, years = await _year_rows(
        chosen,
        constants.FIRST_FUEL_YEAR,
        limit,
        kind="fuel",
        load=load,
        in_range=in_range,
        latest=year is None and start is None and end is None,
    )
    path = f"GenOutputbyFuelHourly/PUB_GenOutputbyFuelHourly_{years[-1]}.xml"
    matched = [row for row in all_rows if in_range(row)]
    if years != [chosen]:
        # The year before was read only to fill `limit` hours: the totals, the shares
        # and rows_matched cover the hours returned, not that whole file.
        matched = matched[-limit:]
    years_en, years_fr = _years_note(years, chosen, limit, matched)
    # Same rule as get_hourly_demand: only a start counts from the front.
    shown = matched[:limit] if start else matched[-limit:]
    sums: dict[str, int] = {}
    gaps: dict[str, int] = {}
    partial: dict[str, int] = {}
    for row in matched:
        for fuel, amount in row.output_mw.items():
            if amount is not None:
                # An hour's average MW over one hour is that hour's MWh.
                sums[fuel] = sums.get(fuel, 0) + amount
        for fuel in row.fuels_without_output:
            gaps[fuel] = gaps.get(fuel, 0) + 1
        for fuel in row.unavailable_data_points:
            partial[fuel] = partial.get(fuel, 0) + 1
    generation = sum(v for f, v in sums.items() if f != constants.CONTROL_ACTIONS_FUEL)
    totals = [
        FuelTotal(
            fuel=fuel,
            energy_mwh=amount,
            share_percent=(
                round(100 * amount / generation, 2)
                if generation and fuel != constants.CONTROL_ACTIONS_FUEL
                else None
            ),
            hours_without_output=gaps.get(fuel, 0),
            hours_with_unavailable_points=partial.get(fuel, 0),
        )
        for fuel, amount in sorted(sums.items(), key=lambda item: -item[1])
    ]
    return SupplyByFuel(
        year=years[-1],
        rows=shown,
        rows_matched=len(matched),
        totals=totals,
        first_date=matched[0].date if matched else None,
        last_date=matched[-1].date if matched else None,
        provenance=make_provenance(
            source=constants.SOURCE,
            url=f"{constants.BASE_URL}/{path}",
            cached=was_cached,
            schema_name="electricity.SupplyByFuel",
            freshness=_say(
                "current-year file refreshed daily; ends about a day behind the clock",
                "fichier de l'année en cours mis à jour chaque jour ; se termine environ un "
                "jour avant l'heure actuelle",
                lang,
            ),
            coverage=_say(
                "IESO-metered generators; embedded (distribution-connected) supply excluded",
                "Producteurs mesurés par la SIERE ; la production raccordée aux réseaux de "
                "distribution est exclue",
                lang,
            ),
            licence=_LICENCE,
            limits=_limits(
                f"Rows capped at {limit}; totals cover all {len(matched)} matched hours. "
                "Shares exclude the control_actions series." + years_en,
                f"Lignes plafonnées à {limit} ; les totaux couvrent les {len(matched)} heures "
                "retenues. Les parts excluent la série control_actions." + years_fr,
                lang,
            ),
            lang=lang,
        ),
    )


# ------------------------------------------------------------------- prices


def _price_stats(points: list[PricePoint]) -> tuple[float | None, float | None, float | None]:
    prices = [p.price_cad_per_mwh for p in points if p.price_cad_per_mwh is not None]
    if not prices:
        return None, None, None
    return round(statistics.fmean(prices), 2), min(prices), max(prices)


async def get_zonal_prices(
    market: PriceMarket = "day_ahead",
    date_text: str | None = None,
    hour: int | None = None,
    *,
    lang: str = "en",
) -> ZonalPrices:
    if market not in ("day_ahead", "real_time"):
        _raise(
            InvalidInput,
            f"market must be 'day_ahead' or 'real_time', got {market!r}.",
            f"market doit valoir 'day_ahead' ou 'real_time', reçu {market!r}.",
            lang,
        )
    _check_hour(hour, lang)
    target = _parse_date(date_text, "date", lang)
    if market == "day_ahead":
        if hour is not None:
            _raise(
                InvalidInput,
                "hour applies to real_time only; day_ahead returns all 24 hours.",
                "hour ne s'applique qu'à real_time ; day_ahead renvoie les 24 heures.",
                lang,
            )
        path = _dated_path("DAHourlyOntarioZonalPrice", "DAHourlyOntarioZonalPrice", target)
    else:
        if (target is None) != (hour is None):
            _raise(
                InvalidInput,
                "Give both date and hour for a past hour, or neither for the latest.",
                "donnez date et hour pour une heure passée, ou ni l'un ni l'autre pour la "
                "plus récente.",
                lang,
            )
        path = _dated_path("RealtimeOntarioZonalPrice", "RealtimeOntarioZonalPrice", target, hour)

    async def fetch() -> str:
        return await _get_text(path, f"{market}_prices", lang)

    text, was_cached = await cached_fetch(
        f"electricity:{path}", constants.CACHE_TTL_LATEST_SECONDS, fetch
    )
    root = _parse_xml(text, f"{market}_prices", lang)
    body = _child(root, "DocBody")
    if body is None:
        _raise(
            UpstreamError,
            f"electricity:{market}_prices has no DocBody.",
            f"electricity:{market}_prices n'a pas de DocBody.",
            lang,
        )
    points: list[PricePoint] = []
    if market == "day_ahead":
        for item in _children(body, "HourlyPriceComponents"):
            points.append(
                PricePoint(
                    period=_index(item, "PricingHour", f"{market}_prices", lang),
                    price_cad_per_mwh=_number(_text(item, "ZonalPrice")),
                    loss_component=_number(_text(item, "LossPriceCapped")),
                    congestion_component=_number(_text(item, "CongestionPriceCapped")),
                    flag=_text(item, "Flag"),
                )
            )
    else:
        for item in _children(body, "ZonalPrice"):
            points.append(
                PricePoint(
                    period=_index(item, "Interval", f"{market}_prices", lang),
                    price_cad_per_mwh=_number(_text(item, "LmpCap")),
                    loss_component=_number(_text(item, "LossPriceCap")),
                    congestion_component=_number(_text(item, "CongPriceCap")),
                    flag=_text(item, "Flag"),
                )
            )
    if not points:
        _raise(
            UpstreamError,
            f"electricity:{market}_prices file has no price rows.",
            f"le fichier electricity:{market}_prices n'a aucune ligne de prix.",
            lang,
        )
    average, low, high = _price_stats(points)
    delivery_hour = _number(_text(body, "DeliveryHour"))
    return ZonalPrices(
        market=market,
        delivery_date=_date_from_text(_text(body, "DeliveryDate"), f"{market}_prices", lang),
        delivery_hour=None if delivery_hour is None else int(delivery_hour),
        points=points,
        average_cad_per_mwh=average,
        minimum_cad_per_mwh=low,
        maximum_cad_per_mwh=high,
        created_at=_text(_child(root, "DocHeader"), "CreatedAt"),
        provenance=make_provenance(
            source=constants.SOURCE,
            url=f"{constants.BASE_URL}/{path}",
            cached=was_cached,
            schema_name="electricity.ZonalPrices",
            freshness=(
                _say(
                    "day-ahead file for tomorrow appears about 12:30 EST",
                    "le fichier du marché du jour précédent pour demain paraît vers 12 h 30 HNE",
                    lang,
                )
                if market == "day_ahead"
                else _say(
                    "one file per delivery hour, 12 five-minute intervals",
                    "un fichier par heure de livraison, 12 intervalles de cinq minutes",
                    lang,
                )
            ),
            coverage=_say(
                "Ontario Zonal Price only, the settlement price since 2025-05-01",
                "Prix zonal de l'Ontario seulement, le prix de règlement depuis le 2025-05-01",
                lang,
            ),
            licence=_LICENCE,
            limits=_limits(
                "Prices in CAD/MWh, capped values as published; dated files kept about "
                "three months. HOEP no longer exists after 2025-04. The average, minimum and "
                f"maximum are computed here over the {len(points)} points (unweighted).",
                "Prix en $ CA/MWh, valeurs plafonnées telles que publiées ; fichiers datés "
                "gardés environ trois mois. Le prix horaire de l'énergie en Ontario (PHEO) "
                "n'existe plus après 2025-04. La moyenne, le minimum et le maximum sont "
                f"calculés ici sur les {len(points)} points (sans pondération).",
                lang,
            ),
            lang=lang,
        ),
    )


async def get_hoep_history(year: int | None = None, *, lang: str = "en") -> HoepHistory:
    # The default is the last published year, not last calendar year: from 2027
    # that would fall outside the allowed range and refuse a call with no arguments.
    chosen = year or _LAST_HOEP_YEAR
    if not constants.FIRST_DEMAND_YEAR <= chosen <= _LAST_HOEP_YEAR:
        _raise(
            InvalidInput,
            "HOEP year must be 2002-2025 (HOEP ended with the 2025-05-01 market renewal), "
            f"got {chosen}.",
            "l'année du PHEO doit être comprise entre 2002 et 2025 (le PHEO a pris fin avec "
            f"le renouvellement du marché du 2025-05-01), reçu {chosen}.",
            lang,
        )
    path = f"PriceHOEPAverage/PUB_PriceHOEPAverage_{chosen}.xml"

    async def fetch() -> str:
        return await _get_text(path, "hoep_history", lang)

    text, was_cached = await cached_fetch(
        f"electricity:{path}", constants.CACHE_TTL_ARCHIVE_SECONDS, fetch
    )
    root = _parse_xml(text, "hoep_history", lang)
    months = [
        HoepMonth(
            month=_text(item, "Month") or "",
            arithmetic_average=_number(_text(item, "ArithmeticAve")),
            weighted_average=_number(_text(item, "WeightedAve")),
            on_peak_arithmetic=_number(_text(item, "ArithmeticOnPeakAve")),
            off_peak_arithmetic=_number(_text(item, "ArithmeticOffPeakAve")),
            on_peak_weighted=_number(_text(item, "WeightedOnPeakAve")),
            off_peak_weighted=_number(_text(item, "WeightedOffPeakAve")),
        )
        for item in _children(_child(root, "DocBody"), "HOEP")
    ]
    if not months:
        _raise(
            UpstreamError,
            "electricity:hoep_history file has no monthly rows.",
            "le fichier electricity:hoep_history n'a aucune ligne mensuelle.",
            lang,
        )
    return HoepHistory(
        year=chosen,
        months=months,
        note=_say(
            "Hourly Ontario Energy Price in CAD/MWh, replaced by the Ontario Zonal Price on "
            "2025-05-01; the two are not the same series.",
            "Prix horaire de l'énergie en Ontario (PHEO) en $ CA/MWh, remplacé par le prix "
            "zonal de l'Ontario le 2025-05-01 ; les deux ne forment pas la même série.",
            lang,
        ),
        provenance=make_provenance(
            source=constants.SOURCE,
            url=f"{constants.BASE_URL}/{path}",
            cached=was_cached,
            schema_name="electricity.HoepHistory",
            freshness=_say(
                "closed series; the final year, 2025, is partial (to April)",
                "série close ; la dernière année, 2025, est partielle (jusqu'en avril)",
                lang,
            ),
            licence=_LICENCE,
            limits=_limits(lang=lang),
            lang=lang,
        ),
    )


# ----------------------------------------------------------------- adequacy


async def get_adequacy_outlook(
    date_text: str | None = None, *, lang: str = "en"
) -> AdequacyOutlook:
    target = _parse_date(date_text, "date", lang) or ieso_today()
    path = _dated_path("Adequacy3", "Adequacy3", target)

    async def fetch() -> str:
        return await _get_text(path, "adequacy_outlook", lang)

    text, was_cached = await cached_fetch(
        f"electricity:{path}", constants.CACHE_TTL_HOURLY_SECONDS, fetch
    )
    root = _parse_xml(text, "adequacy_outlook", lang)
    body = _child(root, "DocBody")
    if body is None:
        _raise(
            UpstreamError,
            "electricity:adequacy_outlook has no DocBody.",
            "electricity:adequacy_outlook n'a pas de DocBody.",
            lang,
        )
    supply = _child(body, "ForecastSupply")
    demand = _child(body, "ForecastDemand")
    ontario = _child(demand, "OntarioDemand")
    total_supply = _hourly_series(_child(supply, "TotalSupplies"))
    requirements = _hourly_series(_child(demand, "TotalRequirements"))
    excess = _hourly_series(_child(demand, "ExcessCapacities"))
    forecast = _hourly_series(_child(ontario, "ForecastOntDemand"))
    peak = _hourly_series(_child(ontario, "PeakDemand"))
    totals_node = _child(_child(supply, "InternalResources"), "TotalInternalResources")
    outages = _hourly_series(_child(totals_node, "Outages"))
    hours = [
        AdequacyHour(
            hour_ending=hour,
            total_supply_mw=total_supply.get(hour),
            total_requirements_mw=requirements.get(hour),
            excess_capacity_mw=excess.get(hour),
            forecast_ontario_demand_mw=forecast.get(hour),
            peak_ontario_demand_mw=peak.get(hour),
            internal_resource_outages_mw=outages.get(hour),
        )
        for hour in sorted(set(total_supply) | set(requirements) | set(excess) | set(forecast))
    ]
    if not hours:
        _raise(
            UpstreamError,
            "electricity:adequacy_outlook file has no hourly series.",
            "le fichier electricity:adequacy_outlook n'a aucune série horaire.",
            lang,
        )
    with_excess = [h for h in hours if h.excess_capacity_mw is not None]
    tightest = min(with_excess, key=lambda h: h.excess_capacity_mw or 0, default=None)
    forecasts = [h.forecast_ontario_demand_mw for h in hours if h.forecast_ontario_demand_mw]
    return AdequacyOutlook(
        delivery_date=_date_from_text(_text(body, "DeliveryDate"), "adequacy_outlook", lang),
        created_at=_text(_child(root, "DocHeader"), "CreatedAt"),
        hours=hours,
        minimum_excess_capacity_mw=tightest.excess_capacity_mw if tightest else None,
        minimum_excess_hour=tightest.hour_ending if tightest else None,
        peak_forecast_demand_mw=max(forecasts) if forecasts else None,
        provenance=make_provenance(
            source=constants.SOURCE,
            url=f"{constants.BASE_URL}/{path}",
            cached=was_cached,
            schema_name="electricity.AdequacyOutlook",
            freshness=_say(
                "one file per delivery day, revised through the day; about 34 days ahead",
                "un fichier par jour de livraison, révisé au cours de la journée ; environ "
                "34 jours à l'avance",
                lang,
            ),
            licence=_LICENCE,
            limits=_limits(
                "Future days leave many series empty (null). Per-fuel, zonal and area detail "
                "in the XML is not returned.",
                "Pour les jours à venir, plusieurs séries sont vides (null). Le détail par "
                "combustible, par zone et par région du XML n'est pas renvoyé.",
                lang,
            ),
            lang=lang,
        ),
    )


# --------------------------------------------------------------- interties


def _schedules(container: ET.Element | None, lang: str = "en") -> list[IntertieSchedule]:
    return [
        IntertieSchedule(
            hour=_index(item, "Hour", "intertie_flows", lang),
            import_mw=_number(_text(item, "Import")),
            export_mw=_number(_text(item, "Export")),
        )
        for item in _children(container, "Schedule")
    ]


def _mean_flow(container: ET.Element | None) -> tuple[float | None, int]:
    flows = [
        flow
        for item in _children(container, "Actual")
        if (flow := _number(_text(item, "Flow"))) is not None
    ]
    return (round(statistics.fmean(flows), 1) if flows else None), len(flows)


async def get_intertie_flows(date_text: str | None = None, *, lang: str = "en") -> IntertieFlows:
    target = _parse_date(date_text, "date", lang)
    path = _dated_path("IntertieScheduleFlow", "IntertieScheduleFlow", target)

    async def fetch() -> str:
        return await _get_text(path, "intertie_flows", lang)

    text, was_cached = await cached_fetch(
        f"electricity:{path}", constants.CACHE_TTL_LATEST_SECONDS, fetch
    )
    root = _parse_xml(text, "intertie_flows", lang)
    body = _child(root, "IMODocBody")
    if body is None:
        _raise(
            UpstreamError,
            "electricity:intertie_flows has no IMODocBody.",
            "electricity:intertie_flows n'a pas de IMODocBody.",
            lang,
        )
    zones = []
    for zone in _children(body, "IntertieZone"):
        mean, count = _mean_flow(_child(zone, "Actuals"))
        zones.append(
            IntertieZone(
                zone=_text(zone, "IntertieZoneName") or "",
                schedules=_schedules(_child(zone, "Schedules"), lang),
                mean_actual_flow_mw=mean,
                intervals_reported=count,
            )
        )
    totals = _child(body, "Totals")
    total_mean, _ = _mean_flow(_child(totals, "Actuals"))
    return IntertieFlows(
        date=_date_from_text(_text(body, "Date"), "intertie_flows", lang),
        zones=zones,
        total_schedules=_schedules(_child(totals, "Schedules"), lang),
        total_mean_actual_flow_mw=total_mean,
        sign_convention=_say(
            "Positive actual flow is an export from Ontario; negative is an import.",
            "Un flux réel positif est une exportation de l'Ontario ; un flux négatif est une "
            "importation.",
            lang,
        ),
        created_at=_text(_child(root, "IMODocHeader"), "CreatedAt"),
        provenance=make_provenance(
            source=constants.SOURCE,
            url=f"{constants.BASE_URL}/{path}",
            cached=was_cached,
            schema_name="electricity.IntertieFlows",
            freshness=_say(
                "updated through the day; hourly schedules, 5-minute actual flows",
                "mis à jour au cours de la journée ; programmes horaires, flux réels aux "
                "cinq minutes",
                lang,
            ),
            licence=_LICENCE,
            limits=_limits(
                "Means are over the 5-minute intervals reported so far that day.",
                "Les moyennes portent sur les intervalles de cinq minutes déclarés jusqu'ici "
                "ce jour-là.",
                lang,
            ),
            lang=lang,
        ),
    )
