"""WDS series tools answered from the table's full-table CSV while WDS is down or paused.

Reached from an `except UpstreamUnavailable` in tools.py (timeouts, 5xx, an open breaker),
never for the Cloudflare challenge, which fallback.py handles. The zip is a fixed address
on a path with its own breaker ("files"), so a paused WDS does not pause it; one call is
one read of that file, within table_query's caps (MAX_ZIP_BYTES, the time budget). The
CSV carries VECTOR and COORDINATE on every row, so no WDS metadata is needed. A vector
whose table is unknown (fallback_book.py) is not guessed: the error says what to pass.
"""

from __future__ import annotations

import csv
from collections.abc import Callable
from datetime import date
from typing import Any

from maplestats_mcp import config
from maplestats_mcp.modules.statcan.lang import say
from maplestats_mcp.modules.statcan.wds import context, fallback_book, table_query
from maplestats_mcp.modules.statcan.wds.fallback_types import Wanted
from maplestats_mcp.modules.statcan.wds.schemas import (
    FailedCoordinate,
    FailedVector,
    ObservationRow,
    SeriesContext,
    SeriesInfo,
    VectorData,
    VectorDataSet,
    VectorSeries,
)
from maplestats_mcp.shared import substitution
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.models import Provenance

# One read holds every series asked of one table; the fallback's own cap on series.
MAX_SERIES = 20
_STATUS = {"E": (7, 0), "F": (8, 0), "x": (0, 1)}
_STATUS_TEXT = {
    "E": "E: use with caution",
    "F": "F: too unreliable to be published",
    "x": "x: suppressed to meet confidentiality requirements",
    "..": "..: not available",
    "...": "...: not applicable",
}


def next_step(product_id: int, lang: str) -> str:
    url = table_query.bulk_url(product_id)
    return say(
        f"The table's own file holds its data and MetaData.csv (member ids): {url}. "
        "wds_get_data_from_cube_coord reads it for a known coordinate while WDS is down.",
        f"Le fichier du tableau contient les données et MetaData.csv (identifiants de "
        f"membre) : {url}. wds_get_data_from_cube_coord le lit pour une coordonnée connue "
        "pendant la panne du SDW.",
        lang,
    )


def _pad(coordinate: str) -> str:
    parts = coordinate.split(".")
    return ".".join([*parts, *["0"] * (10 - len(parts))])


class _Series:
    """The rows of one series, as read."""

    def __init__(self, coordinate: str, vector_id: int) -> None:
        self.coordinate, self.vector_id = coordinate, vector_id
        self.records: list[dict[str, str]] = []
        self.header: list[str] = []


async def _read(
    product_id: int, vectors: set[str], coordinates: set[str]
) -> tuple[dict[str, _Series], str]:
    """The asked series of one table, keyed by "v123" or by padded coordinate."""
    url = table_query.bulk_url(product_id)
    found: dict[str, _Series] = {}
    # The file quotes every field and drops a coordinate's trailing zeros.
    needles = [f'"{v}"' for v in vectors]
    for coordinate in coordinates:
        parts = coordinate.split(".")
        while len(parts) > 1 and parts[-1] == "0":
            parts.pop()
        needles.append(f'"{".".join(parts)}"')

    def fresh() -> Callable[[bytes], None]:
        found.clear()
        header: list[str] = []

        def feed(block: bytes) -> None:
            lines = block.decode("utf-8-sig" if not header else "utf-8").split("\n")
            if not header:
                header.extend(next(csv.reader(lines[:1])))
                if "VECTOR" not in header or "COORDINATE" not in header:
                    raise UpstreamError(f"{url}: a layout without VECTOR and COORDINATE.")
                del lines[0]
            # Millions of rows: only the lines that hold an asked id are parsed.
            for row in csv.reader(x for x in lines if any(n in x for n in needles)):
                record = dict(zip(header, row, strict=False))
                vector = record.get("VECTOR", "")
                coordinate = _pad(record.get("COORDINATE", ""))
                keys = [vector] if vector in vectors else []
                if coordinate in coordinates:
                    keys.append(coordinate)
                for key in keys:
                    series = found.get(key)
                    if series is None:
                        number = vector.lstrip("v")
                        series = found[key] = _Series(
                            coordinate, int(number) if number.isdigit() else 0
                        )
                        series.header = header
                    series.records.append(record)

        return feed

    seconds = max(10.0, config.get_tool_timeout_seconds() - 40.0)
    try:
        await table_query.stream_table_csv(url, product_id, fresh, seconds)
    except table_query._Blocked:
        raise UpstreamUnavailable(f"{url} answered with StatCan's captcha.") from None
    return found, url


def _observation(record: dict[str, str]) -> ObservationRow | None:
    ref = record.get("REF_DATE", "")
    day = table_query._ref_period(ref)
    if day is None:
        return None
    status = record.get("STATUS", "")
    status_code, security = _STATUS.get(status, (0, 0))
    scalar = record.get("SCALAR_ID", "")
    scalar_id = int(scalar) if scalar.isdigit() else 0
    decimals = record.get("DECIMALS", "")
    return ObservationRow(
        ref_period=day,
        ref_period_span=ref if "/" in ref else None,
        value=table_query._number(record.get("VALUE", "")),
        decimals=int(decimals) if decimals.isdigit() else 0,
        scalar_factor_code=scalar_id,
        scale_multiplier=10**scalar_id,
        symbol_code=0,
        status_code=status_code,
        security_level_code=security,
        status=_STATUS_TEXT.get(status, status) or None,
        symbol=record.get("SYMBOL", "") or None,
    )


def _vector_series(
    product_id: int,
    series: _Series,
    latest_n: int | None,
    lang: str,
    window: tuple[date | None, date | None] = (None, None),
) -> tuple[VectorSeries, list[str]]:
    observations = sorted(
        (
            o
            for r in series.records
            if (o := _observation(r)) is not None
            and table_query._in_window(o.ref_period, *window)
        ),
        key=lambda o: o.ref_period,
    )
    if latest_n is not None:
        observations = observations[-latest_n:]
    last: dict[str, Any] = series.records[-1]
    header = series.header
    names = [last.get("GEO", "")]
    if "DGUID" in header and "UOM" in header:
        names += [last.get(c, "") for c in header[header.index("DGUID") + 1 : header.index("UOM")]]
    title = ";".join(n for n in names if n)
    table = context.table_number(product_id)
    return (
        VectorSeries(
            product_id=product_id,
            coordinate=series.coordinate,
            vector_id=series.vector_id,
            context=SeriesContext(
                citation=say(
                    f"Statistics Canada. Table {table}, vector v{series.vector_id}.",
                    f"Statistique Canada. Tableau {table}, vecteur v{series.vector_id}.",
                    lang,
                ),
                table_id=table,
                table_url=context.table_url(product_id, lang),
                series_title=title or None,
                unit=last.get("UOM") or None,
                scale=last.get("SCALAR_FACTOR") or None,
                geography=last.get("GEO") or None,
            ),
            observations=observations,
        ),
        [title],
    )


def _provenance(url: str, lang: str, schema: str) -> Provenance:
    base = make_provenance(
        source="statcan-full-table-file",
        url=url,
        cached=False,
        schema_name=schema,
        lang=lang,
    )
    return substitution.mark(
        base,
        replaces="wds",
        source="statcan-full-table-file",
        url=url,
        sentences=[
            say(
                "StatCan's Web Data Service is unavailable, so these figures were read from "
                "the table's own full-table CSV (same publisher). Release times and numeric "
                "symbol codes are not in that file, and labels are in English.",
                "Le Service de données Web de Statistique Canada est indisponible : ces "
                "chiffres viennent du fichier CSV complet du tableau (même éditeur). Les heures "
                "de diffusion et les codes de symbole numériques n'y figurent pas, et les "
                "libellés sont en anglais.",
                lang,
            )
        ],
        lang=lang,
        served_by=["statcan_file"],
    )


def _not_found(lang: str) -> str:
    return say(
        "WDS is unavailable and the table's full-table file has no row for this series.",
        "le SDW est indisponible et le fichier complet du tableau n'a aucune ligne pour "
        "cette série.",
        lang,
    )


def _unknown_table(lang: str) -> str:
    return say(
        "WDS is unavailable and this vector's table is not known without it. Pass the table "
        "and coordinate to wds_get_data_from_cube_coord, which reads the table's own file.",
        "le SDW est indisponible et le tableau de ce vecteur est inconnu sans lui. Passez le "
        "tableau et la coordonnée à wds_get_data_from_cube_coord, qui lit le fichier du "
        "tableau.",
        lang,
    )


async def _read_or_refuse(
    exc: UpstreamUnavailable, product_id: int, vectors: set[str], coords: set[str], lang: str
) -> tuple[dict[str, _Series], str]:
    try:
        return await _read(product_id, vectors, coords)
    except (UpstreamUnavailable, UpstreamError, ValueError) as file_exc:
        why = f"{file_exc} " + next_step(product_id, lang)
        raise substitution.with_fix(exc, lang, why, why) from file_exc


async def vectors(
    exc: UpstreamUnavailable,
    vector_ids: list[int],
    latest_n: int | None,
    lang: str,
    window: tuple[date | None, date | None] = (None, None),
) -> VectorDataSet:
    asked = list(dict.fromkeys(vector_ids))
    by_table: dict[int, list[int]] = {}
    failed: list[FailedVector] = []
    for position, vector in enumerate(asked):
        place = fallback_book.locate_vector(vector)
        if position >= MAX_SERIES or place is None:
            reason = (
                _unknown_table(lang)
                if position < MAX_SERIES
                else say(
                    f"the fallback answers at most {MAX_SERIES} series per call",
                    f"la réponse de remplacement compte au plus {MAX_SERIES} séries par appel",
                    lang,
                )
            )
            failed.append(FailedVector(vector_id=vector, reason=reason))
        else:
            by_table.setdefault(place.product_id, []).append(vector)
    out: dict[int, VectorSeries] = {}
    urls: list[str] = []
    for product_id, ids in by_table.items():
        found, url = await _read_or_refuse(exc, product_id, {f"v{v}" for v in ids}, set(), lang)
        urls.append(url)
        for vector in ids:
            if series := found.get(f"v{vector}"):
                out[vector] = _vector_series(product_id, series, latest_n, lang, window)[0]
            else:
                failed.append(FailedVector(vector_id=vector, reason=_not_found(lang)))
    if not out:
        why = failed[0].reason
        raise substitution.with_fix(exc, lang, why, why) from exc
    return VectorDataSet(
        series=[out[v] for v in asked if v in out],
        failed=failed,
        provenance=_provenance(" ".join(urls), lang, "statcan.wds.VectorDataSet"),
    )


async def coordinates(
    exc: UpstreamUnavailable, product_id: int, coords: list[str], latest_n: int, lang: str
) -> VectorData:
    wanted = coords[:MAX_SERIES]
    found, url = await _read_or_refuse(exc, product_id, set(), set(wanted), lang)
    series = [
        _vector_series(product_id, found[c], latest_n, lang)[0] for c in wanted if c in found
    ]
    failed = [
        FailedCoordinate(product_id=product_id, coordinate=c, reason=_not_found(lang))
        for c in wanted
        if c not in found
    ] + [
        FailedCoordinate(
            product_id=product_id,
            coordinate=c,
            reason=say(
                f"the fallback answers at most {MAX_SERIES} series per call",
                f"la réponse de remplacement compte au plus {MAX_SERIES} séries par appel",
                lang,
            ),
        )
        for c in coords[MAX_SERIES:]
    ]
    if not series:
        why = f"{failed[0].reason} {next_step(product_id, lang)}"
        raise substitution.with_fix(exc, lang, why, why) from exc
    first = series[0]
    single = len(coords) == 1
    return VectorData(
        product_id=product_id,
        coordinate=first.coordinate,
        vector_id=first.vector_id,
        context=first.context if single else None,
        observations=first.observations if single else [],
        series=None if single else series,
        failed=failed,
        provenance=_provenance(url, lang, "statcan.wds.VectorData"),
    )


async def series_info(exc: UpstreamUnavailable, wanted: Wanted, lang: str) -> SeriesInfo:
    if wanted.vector_id is not None:
        place = fallback_book.locate_vector(wanted.vector_id)
        if place is None:
            why = _unknown_table(lang)
            raise substitution.with_fix(exc, lang, why, why) from exc
        product_id, key = place.product_id, f"v{wanted.vector_id}"
        found, url = await _read_or_refuse(exc, product_id, {key}, set(), lang)
    else:
        product_id, key = wanted.product_id or 0, wanted.coordinate or ""
        found, url = await _read_or_refuse(exc, product_id, set(), {key}, lang)
    if key not in found:
        why = f"{_not_found(lang)} {next_step(product_id, lang)}"
        raise substitution.with_fix(exc, lang, why, why) from exc
    series = found[key]
    _, (title,) = _vector_series(product_id, series, 1, lang)
    last = series.records[-1]
    decimals, scalar = last.get("DECIMALS", ""), last.get("SCALAR_ID", "")
    return SeriesInfo(
        product_id=product_id,
        coordinate=series.coordinate,
        vector_id=series.vector_id,
        series_title_en=title or None,
        scalar_factor_code=int(scalar) if scalar.isdigit() else None,
        decimals=int(decimals) if decimals.isdigit() else None,
        terminated=last.get("TERMINATED") == "t",
        provenance=_provenance(url, lang, "statcan.wds.SeriesInfo"),
    )
