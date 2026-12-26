"""BIS bulk download files, read when the statistics API does not answer.

Checked live on 2026-12-26, while every API v1 and v2 path had answered HTTP 503
("Application is not available") for days and data.bis.org kept working:

- `https://data.bis.org/static/bulk/{dataset}_csv_flat.zip` holds one CSV with
  the whole dataset, in the labelled layout the API gives with `labels=both`
  ("REF_AREA:Reference area" headers, "CA: Canada" cells), WS_TC's series-level
  rows with an empty TIME_PERIOD and FREQ included.
- The columns between ACTION and TIME_PERIOD are the dimensions, in key order.
- The CSV's date inside the zip is the day the BIS wrote it.
- 27 of the 28 datasets have a file (WS_NA_SEC_C3 answers 404). Most are under
  15 MB; the banking and debt securities files run from 64 to 366 MB and are not
  read here. WS_CBPOL is 4 MB zipped and 482 MB unzipped, so rows are streamed
  and never held.
"""

from __future__ import annotations

import asyncio
import calendar
import csv
import io
import math
import re
import zipfile
import zlib
from collections import deque
from collections.abc import Generator
from contextlib import closing
from datetime import date, timedelta
from typing import Any

from maplestats_mcp.modules.bis import constants
from maplestats_mcp.shared import file_download
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.errors import UpstreamError
from maplestats_mcp.shared.rate_limiter import TokenBucket, get_limiter

_STRUCTURE_ID = re.compile(r"^BIS:\w+\(([\d.]+)\): (.+)$")


class TooManyRows(Exception):
    """The key and periods match more rows than one answer may hold."""


def url(fid: str) -> str:
    return f"{constants.BULK_BASE_URL}{fid}_csv_flat.zip"


def _limiter(_host: str) -> TokenBucket:
    return get_limiter(
        constants.BULK_RATE_LIMIT_SOURCE,
        rate=constants.RATE_LIMIT_PER_SECOND,
        capacity=constants.RATE_LIMIT_CAPACITY,
    )


async def _download(fid: str) -> bytes:
    address = url(fid)

    async def fetch() -> file_download.Downloaded:
        downloaded = await file_download.download(
            address,
            allow_host=lambda host: host == constants.BULK_HOST,
            limiter_for=_limiter,
            max_bytes=constants.MAX_BULK_BYTES,
            context="bis",
            timeout=constants.DATA_TIMEOUT_SECONDS,
        )
        # Checked before it is stored: an outage page sent with HTTP 200 is not a zip.
        if not zipfile.is_zipfile(io.BytesIO(downloaded.body)):
            raise UpstreamError(f"bis: {address} is not a zip file.")
        return downloaded

    downloaded, _ = await file_download.cached_download(
        file_download.cache_key(address), constants.CACHE_TTL_BULK_SECONDS, fetch
    )
    return downloaded.body


def _rows(body: bytes, fid: str) -> Generator[list[str]]:
    """The header, then every row, streamed out of the zip."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            member = _member(archive, fid)
            with archive.open(member) as raw:
                yield from csv.reader(io.TextIOWrapper(raw, "utf-8-sig", newline=""))
    except (zipfile.BadZipFile, zlib.error, EOFError, csv.Error, UnicodeDecodeError) as exc:
        raise UpstreamError(f"bis: {url(fid)} could not be read ({exc}).") from exc


def _member(archive: zipfile.ZipFile, fid: str) -> zipfile.ZipInfo:
    members = [m for m in archive.infolist() if m.filename.lower().endswith(".csv")]
    if len(members) != 1:
        raise UpstreamError(f"bis: {url(fid)} holds {len(members)} CSV files, not one.")
    if members[0].file_size > constants.MAX_BULK_UNZIPPED_BYTES:
        raise UpstreamError(f"bis: {url(fid)} is too large unzipped.")
    return members[0]


def _layout(header: list[str], fid: str) -> tuple[list[str], int, int]:
    """(column ids, index of the first dimension, index of TIME_PERIOD)."""
    columns = [h.split(":", 1)[0] for h in header]
    try:
        first, period = columns.index("ACTION") + 1, columns.index("TIME_PERIOD")
        columns.index("OBS_VALUE")
    except ValueError as exc:
        raise UpstreamError(f"bis: unexpected columns in {url(fid)}.") from exc
    if first >= period:
        raise UpstreamError(f"bis: {url(fid)} has no dimension columns.")
    return columns, first, period


def _scan_structure(body: bytes, fid: str) -> dict[str, Any]:
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        year, month, day = _member(archive, fid).date_time[:3]
    with closing(_rows(body, fid)) as rows:
        header = next(rows, None) or []
        columns, first, period = _layout(header, fid)
        # Whole cells are collected ("CA: Canada") and split once at the end.
        cells: list[set[str]] = [set() for _ in range(first, period)]
        flow = ""
        previous: list[str] = []
        for row in rows:
            if len(row) != len(columns):
                raise UpstreamError(f"bis: a row of {url(fid)} does not match its header.")
            dims = row[first:period]
            if dims == previous:
                continue
            previous = dims
            flow = flow or row[1]
            for seen, cell in zip(cells, dims, strict=True):
                seen.add(cell)
    match = _STRUCTURE_ID.match(flow)
    if match is None:
        raise UpstreamError(f"bis: {url(fid)} has no rows, or does not name its dataset.")
    dimensions = []
    for title, seen in zip(header[first:period], cells, strict=True):
        dim_id, _, name = title.partition(":")
        codes = {}
        for cell in seen:
            code, _, label = cell.partition(": ")
            if code.strip():
                codes[code.strip()] = label.strip() or code.strip()
        dimensions.append(
            {
                "id": dim_id,
                "name": name or dim_id,
                "codes": [list(c) for c in sorted(codes.items())],
            }
        )
    return {
        "version": match[1],
        "name": match[2],
        "written": f"{year:04d}-{month:02d}-{day:02d}",
        "dimensions": dimensions,
    }


async def structure(fid: str) -> dict[str, Any]:
    """The dataset's version, name, dimensions and codes, and the day the file was written."""

    async def fetch() -> dict[str, Any]:
        return await asyncio.to_thread(_scan_structure, await _download(fid), fid)

    found, _ = await cached_fetch(
        f"bis:bulk:structure:{fid}", constants.CACHE_TTL_BULK_SECONDS, fetch
    )
    return found


def _span(period: str) -> tuple[date, date] | None:
    """First and last day of an SDMX period; None for anything else."""
    try:
        year = int(period[:4])
        rest = period[5:]
        if not rest:
            return date(year, 1, 1), date(year, 12, 31)
        if rest[0] == "W":
            monday = date.fromisocalendar(year, int(rest[1:]), 1)
            return monday, monday + timedelta(days=6)
        if rest[0] in "QS":
            months = 3 if rest[0] == "Q" else 6
            last = int(rest[1:]) * months
            first = last - months + 1
        elif len(rest) == 2:
            first = last = int(rest)
        else:
            day = date.fromisoformat(period)
            return day, day
        return date(year, first, 1), date(year, last, calendar.monthrange(year, last)[1])
    except (ValueError, IndexError):
        return None


def _is_value(raw: str) -> bool:
    try:
        return math.isfinite(float(raw))
    except ValueError:
        return False


def _select(
    body: bytes,
    fid: str,
    key: str,
    start_period: str | None,
    end_period: str | None,
    last_n: int | None,
) -> str:
    """The file's rows for one key, as CSV text in the file's own layout."""
    wanted = [set(p.split("+")) if p and p != "*" else None for p in key.split(".")]
    lower = _span(start_period.strip()) if start_period else None
    upper = _span(end_period.strip()) if end_period else None
    in_range: dict[str, bool] = {}

    def keep_period(period: str) -> bool:
        if period not in in_range:
            span = _span(period)
            in_range[period] = span is None or (
                (lower is None or span[0] >= lower[0]) and (upper is None or span[1] <= upper[1])
            )
        return in_range[period]

    def matches(dims: list[str]) -> bool:
        # A series-level row can leave a dimension empty (WS_TC's FREQ).
        codes = (d.split(": ", 1)[0].strip() for d in dims)
        return all(w is None or not c or c in w for c, w in zip(codes, wanted, strict=True))

    with closing(_rows(body, fid)) as rows:
        header = next(rows, None) or []
        columns, first, period = _layout(header, fid)
        value = columns.index("OBS_VALUE")
        attributes: list[list[str]] = []
        series: dict[tuple[str, ...], deque[list[str]]] = {}
        held = 0
        previous: list[str] = []
        match = False
        for row in rows:
            dims = row[first:period]
            if dims != previous:
                previous, match = dims, matches(dims)
            if not match:
                continue
            if not row[period]:
                attributes.append(row)
                continue
            if not _is_value(row[value]) or not keep_period(row[period]):
                continue
            # Periods run oldest first within a series, so the last n rows are the latest.
            kept = series.setdefault(tuple(dims), deque(maxlen=last_n))
            held += last_n is None or len(kept) < last_n
            kept.append(row)
            if held > constants.MAX_BULK_ROWS:
                raise TooManyRows
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    for kept in series.values():
        writer.writerows(kept)
    if series:
        writer.writerows(attributes)
    return out.getvalue()


async def rows(
    fid: str,
    key: str,
    start_period: str | None,
    end_period: str | None,
    last_n: int | None,
) -> tuple[str, bool]:
    """(CSV text of the rows for `key`, was_cached); only the header when none match."""

    async def fetch() -> str:
        body = await _download(fid)
        return await asyncio.to_thread(_select, body, fid, key, start_period, end_period, last_n)

    return await cached_fetch(
        f"bis:bulk:rows:{fid}:{key}:{start_period}:{end_period}:{last_n}",
        constants.CACHE_TTL_BULK_SECONDS,
        fetch,
    )
