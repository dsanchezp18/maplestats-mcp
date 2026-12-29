"""wds_query_table: one read-only SQL query over a slice of a whole StatCan table.

wds_query_series reads up to 20 vectors. A question over a table's breadth ("each
province's employment, by industry, since 2020") needs hundreds of series; here the
server reads the table's own full-table CSV, keeps the rows of the members and
periods asked for, and runs one SELECT over them as `obs`, with the same sandbox and
the same checks (query_checks.py) as wds_query_series.

Where the rows come from, checked live on 2026-11-20 from this project's cloud host
and from the Azure server: the full-table zips (/n1/tbl/csv/) answer scripts, so the
CSV member is read by HTTP range and inflated as it arrives (shared/zip_stream.py),
never written to disk. Statistics Canada said in November 2026 that it blocks
automated full-table downloads, and some networks get its captcha: then the slice is
rebuilt from WDS by coordinate instead, when it is small enough (WDS_MAX_COORDINATES).

Measured on 2026-11-20 from a cloud host: the LFS table 14-10-0287 (60 MB zipped,
1.2 GB of CSV, 5.5 million rows) streams and filters in about 16 s at a 158 MB peak;
the CPI table 18-10-0004 (15 MB, 161 MB) in about 4 s. Tables above MAX_ZIP_BYTES are refused
with the WDS route named (a 3.3 GB census table took 240 s just to download).
"""

from __future__ import annotations

import asyncio
import csv
import json
import math
import operator
import re
import time
from collections import Counter, OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from maplestats_mcp import config
from maplestats_mcp.modules.reproduce import wds_table
from maplestats_mcp.modules.statcan.wds import client, context, query, query_checks
from maplestats_mcp.modules.statcan.wds.schemas import TableQueryResult
from maplestats_mcp.shared import duck_sandbox
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    CloudflareChallenge,
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.executor import run_in_pool
from maplestats_mcp.shared.i18n import fr_number
from maplestats_mcp.shared.limits import join_limits
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.remote_zip import RangeRefused, list_members
from maplestats_mcp.shared.transform import period_end
from maplestats_mcp.shared.zip_stream import MemberStream, OnePassMember, ScanLimitExceeded

# Zipped size past which a table is not read: its download alone would take minutes.
MAX_ZIP_BYTES = 200 * 1024 * 1024
# Rows a slice may hold: the sandbox gets them as JSON over a pipe.
MAX_ROWS = 300_000
# A slice rebuilt from WDS (when the file is blocked) asks for at most this many series.
WDS_MAX_COORDINATES = 1_200
_WDS_BATCH = 300
# A large table's small slice is read from WDS by coordinate first: the file route
# downloads the whole table for it, which took over 70 s for one province's rate of
# 14-10-0287 from a home network (2026-12-29), against a few seconds of WDS calls.
WDS_FIRST_DATAPOINTS = 1_000_000
# Compressed bytes per range request. The LFS file inflates about 20 to 1, and each
# block is held as text, then as lines: 4 MB chunks peaked at 824 MB of memory,
# 256 KB at 158 MB (50 MB of it the interpreter) in the same 15 s (2026-11-20).
_CHUNK_BYTES = 256 * 1024
# Range requests to www150 for one file: about 240 for the LFS table's 60 MB, paced.
_FILE_LIMITER = get_limiter("statcan-full-table-files", rate=20.0, capacity=20.0)

_PERIOD = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
_NAME = re.compile(r"[^a-z0-9]+")

# A slice is kept in memory for the next call on the same slice (agreed with the owner,
# 2026-11-21): a follow-up query, another SQL over the same members and periods, skips
# the download, about 16 s for the LFS table. Keyed by the table, its release time,
# the members and the periods, never the SQL; a new release is a new key. Nothing is
# written to disk. Bounded in time and in rows, the oldest slice going first: a kept
# LFS slice of 150,552 rows held 46 MB, and its follow-up query took 6.6 s against 86 s
# for the first read (2026-11-21).
SLICE_CACHE_SECONDS = 15 * 60
SLICE_CACHE_ROWS = 300_000


@dataclass
class _KeptSlice:
    rows: list[tuple[Any, ...]]
    seen: int
    source: str
    url: str
    stored: float
    spans: bool = False


_SLICES: OrderedDict[tuple[Any, ...], _KeptSlice] = OrderedDict()


def clear_slice_cache() -> None:
    _SLICES.clear()


def _kept(key: tuple[Any, ...]) -> _KeptSlice | None:
    now = time.monotonic()
    for old in [k for k, v in _SLICES.items() if now - v.stored > SLICE_CACHE_SECONDS]:
        del _SLICES[old]
    hit = _SLICES.get(key)
    if hit is not None:
        _SLICES.move_to_end(key)
    return hit


def _keep(key: tuple[Any, ...], kept: _KeptSlice) -> None:
    if not kept.rows or len(kept.rows) > SLICE_CACHE_ROWS:
        return
    _SLICES[key] = kept
    _SLICES.move_to_end(key)
    while sum(len(v.rows) for v in _SLICES.values()) > SLICE_CACHE_ROWS:
        _SLICES.popitem(last=False)


def dimension_column(name: str, taken: set[str]) -> str:
    """A table dimension as a SQL column name: "Labour force characteristics" ->
    labour_force_characteristics; "_member" is added when it would shadow an obs column."""
    column = _NAME.sub("_", name.strip().lower()).strip("_") or "dimension"
    if column[0].isdigit():
        column = f"d_{column}"
    while column in taken:
        column = f"{column}_member"
    return column


def _ref_period(text: str) -> date | None:
    """REF_DATE as a date: 2020, 2020-01, 2020-01-15, or a period with two ends.

    The CSV writes a fiscal year or a span with both ends, "2019/2020", "2019-04/2020-03"
    or "2019-04-01/2020-03-31" (reproduce/wds_table.py's wds_ref_date, from WDS's refPer
    and refPer2): it is dated by its first side, so "2019/2020" is 1 January 2019, since
    that text holds no month. _from_wds dates the WDS route the same way, so both routes
    give one ref_period. None for anything else.
    """
    first, slash, rest = text.partition("/")
    if slash:
        return _ref_period(first) if first and "/" not in rest else None
    parts = text.split("-")
    try:
        if len(parts) == 1:
            return date(int(parts[0]), 1, 1)
        if len(parts) == 2:
            return date(int(parts[0]), int(parts[1]), 1)
        return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None


def _number(text: str) -> float | None:
    try:
        return float(text) if text not in ("", "..", "...", "x", "F") else None
    except ValueError:
        return None


class _Naming:
    """The two spellings of one dimension's members, and the one obs uses.

    StatCan's CSV writes "Manufacturing [31-33]" where the metadata has "Manufacturing" and
    keeps 31-33 in classificationCode. Until 2026-12-25 the rows were matched on the bare
    name alone, so a published member was answered with "no row of the table matches". obs
    holds the metadata name, on both routes; two members with the same name keep their code.
    """

    def __init__(self, members: Sequence[Mapping[str, Any]], geography: bool) -> None:
        names = [str(m.get("memberNameEn") or "") for m in members]
        repeated = {name for name, n in Counter(names).items() if n > 1}
        self.by_id: dict[str, str] = {}
        self.by_file: dict[str, str] = {}  # the CSV's spelling -> obs's
        self.coded: dict[str, str] = {}  # obs's spelling -> the CSV's
        for member, name in zip(members, names, strict=True):
            code = str(member.get("classificationCode") or "").strip()
            label = f"{name} [{code}]" if code and not geography else name
            used = label if name in repeated else name
            self.by_id[str(member.get("memberId"))] = used
            self.by_file[label] = used
            self.coded[used] = label


class _Slice:
    """The rows kept from the table, as obs rows plus one column per dimension."""

    def __init__(self, cube: Mapping[str, Any], dims: list[str], frequency: str | None) -> None:
        self.cube = cube
        self.dims = dims
        self.frequency = frequency
        self.title = str(cube.get("cubeTitleEn") or "")
        self.rows: list[tuple[Any, ...]] = []
        self.seen = 0
        # Whether a REF_DATE with two ends (2019/2020) was dated: the result says how.
        self.spans = False
        # One object per distinct text or period: a series repeats its member names,
        # title, unit and coordinate on every row, so a kept slice (SLICE_CACHE_ROWS)
        # holds each once instead of once per row.
        self._shared: dict[Any, Any] = {}

    def _one(self, value: Any) -> Any:
        return self._shared.setdefault(value, value)

    def _period(self, text: str) -> date | None:
        key = ("period", text)
        if key not in self._shared:
            self._shared[key] = _ref_period(text)
            if "/" in text and self._shared[key] is not None:
                self.spans = True
        return self._shared[key]

    def add(self, record: Mapping[str, str], pid: int, table_id: str) -> None:
        if len(self.rows) >= MAX_ROWS:
            raise _TooManyRows
        one = self._one
        names = [one(record.get("GEO", "")), *(one(record.get(d, "")) for d in self.dims[1:])]
        status = one(record.get("STATUS", "") or None)
        scalar = record.get("SCALAR_ID", "0") or "0"
        series_title = one(";".join(n for n in names if n))
        vector = record.get("VECTOR", "").lstrip("v")
        self.rows.append(
            (
                int(vector) if vector.isdigit() else 0,
                pid,
                table_id,
                one(record.get("COORDINATE", "")),
                self._period(record.get("REF_DATE", "")),
                _number(record.get("VALUE", "")),
                10 ** int(scalar) if scalar.isdigit() else 1,
                int(record["DECIMALS"]) if record.get("DECIMALS", "").isdigit() else None,
                status,
                one(record.get("SYMBOL", "") or None),
                None,
                series_title,
                self.title,
                one(record.get("UOM", "") or None),
                one(record.get("SCALAR_FACTOR", "") or None),
                self.frequency,
                one(record.get("GEO", "") or None),
                one(query_checks.adjustment(series_title, self.title)),
                status if status in ("E", "F", "x") else None,
                *names,
            )
        )


class _TooManyRows(Exception):
    pass


class _Blocked(Exception):
    """Statistics Canada answered the full-table file with its captcha."""


_LOOSE_PERIOD = re.compile(r"^(\d{4})-?(?:[Qq]([1-4])|(\d{1,2})(?:-(\d{1,2}))?)$")
# Months between two periods, by WDS frequencyCode (daily and weekly are counted in days).
_MONTHS_PER_PERIOD = {6: 1, 7: 2, 9: 3, 10: 4, 11: 6, 12: 12, 13: 24, 14: 36, 15: 48, 16: 60}


def _period_form(value: str | None, *, end: bool) -> str | None:
    """REF_DATE's form for "2026-1" and "2026-Q1" (as end_period, the quarter's last month);
    any other text unchanged, for _check_periods to judge."""
    if value is None or not (match := _LOOSE_PERIOD.match(value.strip())):
        return value
    year, quarter, month, day = match.groups()
    if quarter:
        return f"{year}-{int(quarter) * 3 - (0 if end else 2):02d}"
    return f"{year}-{int(month):02d}" + (f"-{int(day):02d}" if day else "")


def _latest_start(cube: Mapping[str, Any], end_period: str | None, latest_n: int) -> str | None:
    """A start_period early enough to hold the latest `latest_n` periods, or None.

    Twice as many periods as asked (and at least a year more), since a series may end
    before its table does; the rows are trimmed to the newest `latest_n` after reading.
    """
    code = int(cube.get("frequencyCode") or 0)
    last = _bounds(None, end_period)[1] or _ref_period(str(cube.get("cubeEndDate") or "")[:10])
    if last is None:
        return None
    periods = max(latest_n * 2, latest_n + 12)
    if code in (1, 2):
        first = date.fromordinal(max(1, last.toordinal() - periods * (7 if code == 2 else 1)))
        return first.isoformat()
    step = _MONTHS_PER_PERIOD.get(code)
    if step is None:
        return None
    months = last.year * 12 + last.month - 1 - periods * step
    return f"{max(1, months // 12):04d}-{months % 12 + 1:02d}"


def _extra_columns(
    sql: str, names: list[str], dim_columns: list[str], frequency_code: int
) -> list[tuple[str, str, Any]]:
    """Columns added to obs only when the SQL names them, as (name, type, value of a row):
    the CSV's own REF_DATE and GEO, and a dimension quoted by its name ("Age group")."""
    extras: list[tuple[str, str, Any]] = []
    if re.search(r"\bref_date\b", sql, re.IGNORECASE):
        width = 4 if 12 <= frequency_code <= 18 else 10 if frequency_code in (1, 2) else 7
        extras.append(
            ("ref_date", "VARCHAR", lambda r: None if r[4] is None else r[4].isoformat()[:width])
        )
    first_member = len(query.OBS_COLUMNS)
    if re.search(r"\bgeo\b", sql, re.IGNORECASE):
        extras.append(("geo", "VARCHAR", lambda r: r[first_member]))
    taken = {c.lower() for c, _, _ in query.OBS_COLUMNS} | set(dim_columns)
    for i, name in enumerate(names):
        if name.lower() not in taken and f'"{name}"'.lower() in sql.lower():
            extras.append((name, "VARCHAR", lambda r, i=i: r[first_member + i]))
    return extras


# Words a query may use for a dimension that is named otherwise.
_SYNONYMS = {"sex": "gender", "sexe": "gender", "industry": "naics", "occupation": "noc"}
_SQL_WORDS = frozenset(
    # One string is easier to read than a list of fifty words.
    """select from where group order by and or as obs on in not null desc asc limit sum avg max
    min count year month quarter round case when then else end distinct having with over
    partition like between is date cast first last all true false""".split()  # noqa: SIM905
)


def _dimension_aliases(sql: str, dim_columns: list[str]) -> dict[str, str]:
    """{word the query uses: the one dimension column it can only mean}, e.g. sex -> gender,
    industry -> north_american_industry_classification_system_naics."""
    bare = re.sub(r"'(?:[^']|'')*'", " ", sql.lower())
    words = set(re.findall(r"\b[a-z_][a-z0-9_]*\b", bare))
    words -= set(re.findall(r"\bas\s+([a-z_][a-z0-9_]*)", bare))
    words -= _SQL_WORDS | {name for name, _, _ in query.OBS_COLUMNS} | set(dim_columns)
    out: dict[str, str] = {}
    for word in words:
        for wanted in (word, _SYNONYMS.get(word, "")):
            found = [
                c
                for c in dim_columns
                if wanted and any(t in (wanted, wanted + "s") for t in c.split("_"))
            ]
            if len(found) == 1:
                out[word] = found[0]
                break
    return out


def _working_query(dim_columns: list[str]) -> str:
    """The table's own columns and a query over them, for a failed one."""
    columns = ["geography", *dim_columns[1:]]
    example = (
        f"SELECT ref_period, {', '.join(columns)}, value FROM obs ORDER BY ref_period DESC LIMIT 50"
    )
    return client._m(
        f"Fix: this table's columns are ref_period, value, {', '.join(columns)}, unit, scale, "
        f"status, vector_id. A working query: {example}",
        f"Solution : les colonnes de ce tableau sont ref_period, value, {', '.join(columns)}, "
        f"unit, scale, status, vector_id. Requête valide : {example}",
    )


async def _check_columns(text: str, columns: list[tuple[str, str]], dim_columns: list[str]) -> None:
    """Refuse SQL that cannot bind to obs before reading a table for it: a misspelled
    column used to be answered only after the whole file was downloaded."""
    empty = duck_sandbox.Table(name="obs", columns=columns, values=[[] for _ in columns])
    seconds = query.query_time_limit()
    try:
        await duck_sandbox.run_query(
            [empty],
            text,
            seconds=seconds,
            row_cap=1,
            max_chars=query.constants.QUERY_MAX_RESULT_CHARS,
            max_cell_chars=query.constants.QUERY_MAX_CELL_CHARS,
        )
    except duck_sandbox.SandboxError as exc:
        # Only a fault in the SQL itself; anything else is judged on the real rows.
        if exc.kind == "sql" and re.match(r"(Binder|Parser|Catalog) Error", exc.detail):
            raise query._sandbox_error(exc, seconds, hint=_working_query(dim_columns)) from exc


def _too_many_rows(
    cube: Mapping[str, Any],
    kept: list[list[dict[str, Any]]],
    literals: Sequence[tuple[str, str]],
    dim_columns: list[str],
) -> InvalidInput:
    """What to narrow, by name: the dimensions still whole, and the values the SQL filters on."""
    dimensions = sorted(cube.get("dimension") or [], key=lambda d: int(d["dimensionPositionId"]))
    names = [str(d.get("dimensionNameEn") or "") for d in dimensions]
    whole = ", ".join(
        f"{name} ({len(k)} members)" for name, k in zip(names, kept, strict=True) if len(k) > 1
    )
    columns = {"geography": 0, **{c: i for i, c in enumerate(dim_columns)}}
    wanted: dict[str, list[str]] = {}
    for column, value in literals:
        if column in columns:
            wanted.setdefault(names[columns[column]], []).append(value)
    example = json.dumps(wanted or {names[0]: ["<member>"]}, ensure_ascii=False)
    return InvalidInput(
        client._m(
            f"The slice holds more than {MAX_ROWS:,} rows. Fix: name members (members="
            f"{example}) or set latest_n / start_period. Not yet narrowed: {whole}. A filter "
            "in the SQL does not narrow the slice; `members` does.",
            f"La tranche dépasse {fr_number(MAX_ROWS)} lignes. Solution : nommez des membres "
            f"(members={example}) ou fixez latest_n / start_period. Encore entières : {whole}. "
            "Un filtre dans le SQL ne réduit pas la tranche ; `members` oui.",
        )
    )


def _check_periods(start_period: str | None, end_period: str | None, lang: str) -> None:
    for name, value in (("start_period", start_period), ("end_period", end_period)):
        if value is not None and _PERIOD.match(value) and _ref_period(value) is None:
            raise InvalidInput(
                client._m(
                    f"{name} {value!r} is not a valid date (like 2020-13 or 2020-02-30).",
                    f"{name} {value!r} n'est pas une date valide (comme 2020-13 ou 2020-02-30).",
                )
            )
        if value is not None and not _PERIOD.match(value):
            raise InvalidInput(
                client._m(
                    f"{name} must look like 2020, 2020-01 or 2020-01-15 (REF_DATE's form), "
                    f"got {value!r}.",
                    f"{name} doit ressembler à 2020, 2020-01 ou 2020-01-15 (forme de REF_DATE), "
                    f"reçu {value!r}.",
                )
            )


def _bounds(start: str | None, end: str | None) -> tuple[date | None, date | None]:
    """start_period's first day and end_period's last (end_period=2020 keeps December)."""
    first = _ref_period(start) if start else None
    last = _ref_period(end) if end else None
    if end and last is not None and end.count("-") < 2:
        # A year or a month: through its last day.
        last = period_end(last, 1 if end.count("-") == 0 else 12)
    return first, last


def _in_window(day: date | None, first: date | None, last: date | None) -> bool:
    """Compared as dates: as text, "2019/2020" sorted after "2019-06" ('/' > '-').
    A REF_DATE that is not a date is kept, with a NULL ref_period and a warning."""
    if day is None:
        return True
    return (first is None or day >= first) and (last is None or day <= last)


class _ParseState:
    """The CSV header and the rows kept so far, fed one block of lines at a time."""

    def __init__(
        self,
        dims: list[str],
        keep: list[set[str] | None],
        start: str | None,
        end: str | None,
        rows: _Slice,
        pid: int,
        url: str,
        naming: list[_Naming],
    ) -> None:
        self.dims, self.keep, self.naming = dims, keep, naming
        self.first, self.last = _bounds(start, end)
        self.rows, self.pid, self.url = rows, pid, url
        self.table_id = context.table_number(pid)
        self.header: list[str] | None = None
        self.positions: list[int] = []

    def feed(self, block: bytes) -> None:
        # Blocks end on a line break (zip_stream.MemberStream.blocks); the first one
        # starts with the header and a byte-order mark.
        text = block.decode("utf-8-sig" if self.header is None else "utf-8")
        for record in csv.reader(text.split("\n")):
            if not record:
                continue
            if self.header is None:
                self.header = record
                try:
                    self.positions = [record.index(d) for d in self.dims]
                except ValueError as exc:
                    if "Coordinate" in record and "Symbols" in record:
                        raise _census_layout(self.pid) from None
                    raise UpstreamError(
                        f"{self.url}: the CSV's columns ({', '.join(record)}) do not match "
                        "the table's dimensions."
                    ) from exc
                continue
            self.rows.seen += 1
            if not _in_window(self.rows._period(record[0]), self.first, self.last):
                continue
            for p, names in zip(self.positions, self.naming, strict=True):
                record[p] = names.by_file.get(record[p], record[p])
            if any(
                allowed is not None and record[p] not in allowed
                for p, allowed in zip(self.positions, self.keep, strict=True)
            ):
                continue
            self.rows.add(dict(zip(self.header, record, strict=False)), self.pid, self.table_id)


def _census_layout(pid: int) -> InvalidInput:
    """A 2021 Census table (98-10-0001, read 2026-12-26): one column per member of its last
    dimension, each followed by a 'Symbols' column, instead of one row per value."""
    table = context.table_number(pid)
    return InvalidInput(
        client._m(
            f"Table {table} is a census table: its file has another layout (one column per "
            "member, not one row per value), which this tool does not read. Use "
            "wds_get_data_from_cube_coord for the cells you need, or "
            "statcan_census_profile_get_data for one place's 2021 census figures.",
            f"Le tableau {table} est un tableau du recensement : son fichier a une autre "
            "structure (une colonne par membre, et non une ligne par valeur), que cet outil ne "
            "lit pas. Utilisez wds_get_data_from_cube_coord pour les cellules voulues, ou "
            "statcan_census_profile_get_data pour les chiffres du Recensement de 2021 d'un lieu.",
        )
    )


def _too_big(pid: int, size: int) -> InvalidInput:
    """A table over MAX_ZIP_BYTES zipped: its download alone would take minutes."""
    return InvalidInput(
        client._m(
            f"Table {context.table_number(pid)} is {size // 2**20} MB "
            f"zipped, over the {MAX_ZIP_BYTES // 2**20} MB this tool reads. Use "
            "wds_get_data_from_cube_coord for the series you need, or "
            "wds_get_full_table_download for the file.",
            f"Le tableau {context.table_number(pid)} pèse "
            f"{size // 2**20} Mo compressé, au-delà des "
            f"{MAX_ZIP_BYTES // 2**20} Mo que lit cet outil. Utilisez "
            "wds_get_data_from_cube_coord pour les séries voulues, ou "
            "wds_get_full_table_download pour le fichier.",
        )
    )


async def _from_file(
    pid: int,
    keep: list[set[str] | None],
    dims: list[str],
    start: str | None,
    end: str | None,
    rows: _Slice,
    seconds: float,
    naming: list[_Naming],
) -> str:
    """Stream the full-table CSV and keep the matching rows; the file's URL."""
    try:
        data = await client._get("getFullTableDownloadCSV", path_suffix=f"/{pid}/en")
        url = client._download_url(data, "getFullTableDownloadCSV")
    except CloudflareChallenge:
        raise
    except UpstreamUnavailable:
        # WDS only names the file, whose address is fixed: an outage of WDS does not
        # keep the table's own zip from being read.
        url = bulk_url(pid)

    def fresh() -> Callable[[bytes], None]:
        rows.rows.clear()
        rows.seen = 0
        return _ParseState(dims, keep, start, end, rows, pid, url, naming).feed

    await stream_table_csv(url, pid, fresh, seconds)
    return url


def bulk_url(pid: int) -> str:
    """The English full-table zip, the address getFullTableDownloadCSV answers with."""
    return f"https://www150.statcan.gc.ca/n1/tbl/csv/{pid}-eng.zip"


async def stream_table_csv(
    url: str, pid: int, fresh: Callable[[], Callable[[bytes], None]], seconds: float
) -> None:
    """Feed the data CSV of a full-table zip, block by block, to `fresh()`'s function.

    `fresh` is called again (and must drop what it kept) when the read starts over.
    Raises _Blocked at StatCan's captcha, which is never worked around.
    """
    # The range reader reports a captcha as a plain HTTP error; check_file knows it.
    if await client.check_file(url) == "blocked":
        raise _Blocked
    try:
        await _from_file_by_range(url, pid, fresh(), seconds)
        return
    except RangeRefused:
        # StatCan's file servers honoured one ranged request in six after its outage of
        # 2026-11-21, answering the rest with the whole file: read it once, in order.
        pass
    feed = fresh()
    stream = OnePassMember(
        url,
        lambda name: name.endswith(".csv") and "MetaData" not in name,
        max_bytes=MAX_ZIP_BYTES,
        max_inflated_bytes=MAX_ZIP_BYTES * 30,
        max_seconds=seconds,
        chunk_bytes=_CHUNK_BYTES,
    )
    blocks = stream.blocks()
    try:
        async for block in blocks:
            await run_in_pool(feed, block)
    except ScanLimitExceeded:
        if stream.length is not None and stream.length > MAX_ZIP_BYTES:
            raise _too_big(pid, stream.length) from None
        raise
    finally:
        await blocks.aclose()


async def _from_file_by_range(
    url: str, pid: int, feed: Callable[[bytes], None], seconds: float
) -> None:
    """The data CSV read by HTTP range, inflated as it arrives; RangeRefused when the host
    stops honouring ranges."""
    members, _ = await list_members(url)
    csv_member = next(
        (m for m in members if m.name.endswith(".csv") and "MetaData" not in m.name), None
    )
    if csv_member is None:
        raise UpstreamError(f"{url} holds no data CSV.")
    if csv_member.compressed_size > MAX_ZIP_BYTES:
        raise _too_big(pid, csv_member.compressed_size)
    stream = MemberStream(
        url,
        csv_member,
        chunk_bytes=_CHUNK_BYTES,
        max_scan_bytes=csv_member.compressed_size + 1024,
        max_inflated_bytes=int(csv_member.size * 1.25) + 16 * 1024 * 1024,
        max_seconds=seconds,
        first_chunk_bytes=_CHUNK_BYTES,
        before_fetch=_FILE_LIMITER.acquire,
        prefetch=2,
    )
    blocks = stream.blocks()
    try:
        async for block in blocks:
            # Parsing a block takes a few hundred milliseconds of CPU: off the event
            # loop, so other calls keep being served while a table streams.
            await run_in_pool(feed, block)
    finally:
        await blocks.aclose()


async def _from_wds(
    pid: int,
    cube: Mapping[str, Any],
    kept: list[list[dict[str, Any]]],
    start: str | None,
    end: str | None,
    rows: _Slice,
    codes: Mapping[str, Any] | None,
    seconds: float,
    naming: list[_Naming],
) -> str:
    """The slice rebuilt from WDS by coordinate, when the file is blocked; the WDS URL.

    `seconds` is the time budget the file route gets (ScanLimitExceeded when it is gone).
    """
    combinations = math.prod(len(k) for k in kept)
    if combinations > WDS_MAX_COORDINATES:
        raise UpstreamUnavailable(
            client._m(
                "Statistics Canada answered the full-table file with its captcha, and the "
                f"slice asked for holds {combinations} series, over the "
                f"{WDS_MAX_COORDINATES} this tool rebuilds from WDS. Narrow `members`.",
                "Statistique Canada a répondu au fichier du tableau complet par sa vérification "
                f"anti-robot, et la tranche demandée compte {combinations} séries, au-delà des "
                f"{WDS_MAX_COORDINATES} que cet outil reconstruit par le WDS. Réduisez `members`.",
            )
        )
    latest_n = wds_table.periods_to_ask(dict(cube), start)
    first, last = _bounds(start, end)
    # No refusal on an estimate of the rows (combinations or nbSeriesCube times periods):
    # both factors are upper bounds. Many member combinations are not series, and a
    # series that starts after cubeStartDate holds fewer than latest_n periods, so 500
    # combinations of a monthly table from 1976 (about 611 periods each, 305,500) can
    # hold a few thousand rows, which the file route reads. Metadata gives no lower bound
    # either, so nothing is refused before a call. _Slice.add refuses on the rows collected,
    # as the file route does (the same MAX_ROWS), and the time budget below stops a long
    # run of calls.
    ids = [[str(m["memberId"]) for m in k] for k in kept]
    coordinates = [".".join([*combo, *["0"] * (10 - len(combo))]) for combo in _product(ids)]
    # The file's UOM and SCALAR_FACTOR, from the member that carries the unit (the
    # dimension with hasUom) and the code sets, so both routes fill the same columns.
    units = {
        position: {str(m["memberId"]): m.get("memberUomCode") for m in k}
        for position, k in enumerate(kept)
        if (cube.get("dimension") or [{}] * (position + 1))[position].get("hasUom")
    }

    def text(key: str, field: str, stem: str, code: Any) -> str:
        if codes is None:
            return ""
        return context._code_text(dict(codes), key, field, stem, code, "en") or ""

    table_id = context.table_number(pid)
    # Annual and longer periods as the CSV writes them, a year: WDS dates a fiscal year
    # by its first day (refPer 1991-04-01 for 1991/1992), the CSV only by its years.
    yearly = 12 <= int(cube.get("frequencyCode") or 0) <= 18
    step = _batch_size(latest_n)
    unpublished: NotFound | None = None
    deadline = time.monotonic() + seconds
    for at in range(0, len(coordinates), step):
        batch = coordinates[at : at + step]
        remaining = deadline - time.monotonic()
        try:
            if remaining <= 0:
                raise TimeoutError
            data = await asyncio.wait_for(
                client.get_data_from_cube_pid_coords_and_latest_n_periods(pid, batch, latest_n),
                timeout=remaining,
            )
        except TimeoutError as exc:
            # Each call is one POST, and a slice of many series is many calls (one per
            # series for a history past QUERY_MAX_LATEST_N): stop at the budget the file
            # route has, with its "took too long, narrow the slice" error, not at the
            # tool timeout.
            raise ScanLimitExceeded(
                f"The WDS rebuild of table {pid} passed {seconds:.0f} s.", 0
            ) from exc
        except NotFound as exc:
            # The helper raises when none of the call's coordinates is a series (a lone
            # one included). Members combine freely in the product above, but the table
            # publishes only some combinations, so a whole call can be unpublished while
            # the next one holds data: keep going. When no call returns a row, the last
            # explanation is raised below.
            unpublished = exc
            continue
        # One coordinate comes back as the series itself; several, in `series`.
        for series in data.series or [data]:
            parts = series.coordinate.split(".")
            labels = [naming[p].by_id.get(parts[p], "") for p in range(len(kept))]
            for o in series.observations:
                # WDS pads a series up to the table's last period with ".." points that
                # have no release time; the file leaves them out (wds_table.wds_write).
                if o.release_time is None:
                    continue
                ref = str(o.ref_period.year) if yearly else o.ref_period.isoformat()
                if not _in_window(rows._period(ref), first, last):
                    continue
                rows.add(
                    {
                        "REF_DATE": ref,
                        "GEO": labels[0],
                        **dict(zip(rows.dims[1:], labels[1:], strict=False)),
                        "VECTOR": f"v{series.vector_id}",
                        "COORDINATE": ".".join(parts[: len(kept)]),
                        "VALUE": "" if o.value is None else repr(o.value),
                        "SCALAR_ID": str(o.scalar_factor_code or 0),
                        "SCALAR_FACTOR": text(
                            "scalar", "scalarFactorCode", "scalarFactorDesc", o.scalar_factor_code
                        ),
                        "UOM": next(
                            (
                                text("uom", "memberUomCode", "memberUom", unit_ids.get(parts[p]))
                                for p, unit_ids in units.items()
                                if unit_ids.get(parts[p]) is not None
                            ),
                            "",
                        ),
                        "DECIMALS": str(o.decimals),
                        "STATUS": (
                            {7: "E", 8: "F"}.get(o.status_code, "")
                            if codes is None
                            else text("status", "statusCode", "statusRepresentation", o.status_code)
                        )
                        or ("x" if o.security_level_code == 1 else ""),
                        "SYMBOL": text(
                            "symbol", "symbolCode", "symbolRepresentation", o.symbol_code
                        ),
                    },
                    pid,
                    table_id,
                )
    if unpublished is not None and not rows.rows:
        raise unpublished
    return f"{client.constants.BASE_URL}getDataFromCubePidCoordAndLatestNPeriods"


def _batch_size(latest_n: int) -> int:
    """Coordinates per WDS call, so that the call passes client.check_coordinates.

    That check refuses a call of several coordinates whose coordinates x latest_n is over
    INLINE_MAX_OBSERVATIONS, or whose latest_n is over QUERY_MAX_LATEST_N. A fixed 300
    coordinates tripped it for a slice well under WDS_MAX_COORDINATES: 150 monthly series
    since 1990 ask 434 periods each, 65,100 observations. One coordinate has no such
    limit, so a history longer than QUERY_MAX_LATEST_N is read one series per call.
    """
    if latest_n > client.constants.QUERY_MAX_LATEST_N:
        return 1
    return max(1, min(_WDS_BATCH, client.constants.INLINE_MAX_OBSERVATIONS // latest_n))


def _product(lists: list[list[str]]) -> list[list[str]]:
    out: list[list[str]] = [[]]
    for options in lists:
        out = [[*prefix, option] for prefix in out for option in options]
    return out


async def query_table(
    product_id: int | str,
    sql: str,
    *,
    members: dict[str, list[str]] | None = None,
    start_period: str | None = None,
    end_period: str | None = None,
    latest_n: int | None = None,
) -> TableQueryResult:
    """Read the slice of the table, check `sql` (query_checks.py), run it, return the result."""
    lang = client._LANG.get()
    text = query.check_sql(sql)
    if latest_n is not None and latest_n < 1:
        raise InvalidInput(
            client._m("latest_n must be 1 or more.", "latest_n doit être 1 ou plus.")
        )
    start_period = _period_form(start_period, end=False)
    end_period = _period_form(end_period, end=True)
    _check_periods(start_period, end_period, lang)
    pid = client.normalize_product_id(product_id)
    try:
        cube, _ = await client.cube_metadata_raw(pid)
    except NotFound as exc:
        raise NotFound(
            client._m(
                f"Table {context.table_number(pid)} has no WDS metadata (it is published as a "
                "file only), so it cannot be queried here; wds_get_full_table_download gives "
                "the file.",
                f"Le tableau {context.table_number(pid)} n'a pas de métadonnées WDS (publié "
                "seulement en fichier) : il ne peut pas être interrogé ici ; "
                "wds_get_full_table_download donne le fichier.",
            )
        ) from exc
    read_from = start_period
    if latest_n is not None and start_period is None:
        read_from = _latest_start(cube, end_period, latest_n)
    kept = client._kept_members(cube, members)
    dimensions = sorted(cube.get("dimension") or [], key=lambda d: int(d["dimensionPositionId"]))
    names = [str(d.get("dimensionNameEn") or "") for d in dimensions]
    # The CSV names the first (geography) dimension GEO and the others by their names.
    dims = ["GEO", *names[1:]]
    naming = [_Naming(d.get("member") or [], geography=i == 0) for i, d in enumerate(dimensions)]
    keep: list[set[str] | None] = [
        None
        if len(k) == len(d.get("member") or [])
        else {n.by_id[str(m.get("memberId"))] for m in k}
        for k, d, n in zip(kept, dimensions, naming, strict=True)
    ]
    codes: dict[str, Any] | None
    try:
        codes, _ = await client._code_sets_raw()
        frequency, _ = context.frequency_text(codes, cube.get("frequencyCode"), cube, [], "en")
    except (UpstreamError, UpstreamUnavailable, NotFound):
        codes, frequency = None, None
    taken = {name for name, _, _ in query.OBS_COLUMNS}
    dim_columns = []
    for name in names:
        column = dimension_column(name, taken)
        taken.add(column)
        dim_columns.append(column)
    # Member names are known before the download: a misspelled one fails now, not
    # after reading the whole file.
    known = {
        column: {n.by_id[str(m.get("memberId"))] for m in k}
        for column, k, n in zip(dim_columns, kept, naming, strict=True)
    }
    known["geography"] = known[dim_columns[0]]
    aliases = _dimension_aliases(text, dim_columns)
    for word, column in aliases.items():
        known[word] = known[column]
    literals = query_checks.plan(text, [*dim_columns, *aliases]).literals
    # A query that writes a member with its code gets that column spelled with codes.
    with_codes: dict[str, dict[str, str]] = {}
    for column, n in zip(dim_columns, naming, strict=True):
        written = {value for name, value in literals if aliases.get(name, name) == column}
        if written & (set(n.coded.values()) - known[column]):
            with_codes[column] = n.coded
            known[column] = {n.coded[name] for name in known[column]}
            known.update({w: known[column] for w, c in aliases.items() if c == column})
    query_checks.check_literals(literals, known)
    columns = [(name, kind) for name, kind, _ in query.OBS_COLUMNS]
    columns += [(c, "VARCHAR") for c in dim_columns]
    extras = _extra_columns(text, names, dim_columns, int(cube.get("frequencyCode") or 0))
    first_member = len(query.OBS_COLUMNS)
    for word, column in aliases.items():
        position = first_member + dim_columns.index(column)
        extras.append((word, "VARCHAR", operator.itemgetter(position)))
    columns += [(name, kind) for name, kind, _ in extras]
    await _check_columns(text, columns, dim_columns)
    datapoints = int(cube.get("nbDatapointsCube") or 0)
    narrowed = any(k is not None for k in keep) or read_from or end_period
    if not narrowed and datapoints > 2 * MAX_ROWS:
        raise _too_many_rows(cube, kept, literals, dim_columns)
    rows = _Slice(cube, dims, frequency)
    seconds = max(10.0, config.get_tool_timeout_seconds() - 40.0)
    slice_key = (
        pid,
        str(cube.get("releaseTime") or ""),
        tuple(None if k is None else frozenset(k) for k in keep),
        read_from,
        end_period,
    )
    hit = _kept(slice_key)
    combinations = math.prod(len(k) for k in kept)
    wds_first = (
        datapoints >= WDS_FIRST_DATAPOINTS
        and combinations <= WDS_MAX_COORDINATES
        and combinations * wds_table.periods_to_ask(dict(cube), read_from)
        <= client.constants.INLINE_MAX_OBSERVATIONS
    )
    blocked = False
    try:
        if hit is not None:
            rows.rows, rows.seen, rows.spans = list(hit.rows), hit.seen, hit.spans
            source, source_url = hit.source, hit.url
        else:
            source = source_url = ""
            if wds_first:
                try:
                    source_url = await _from_wds(
                        pid, cube, kept, read_from, end_period, rows, codes, seconds, naming
                    )
                    source = "WDS by coordinate"
                except (UpstreamError, UpstreamUnavailable, ScanLimitExceeded):
                    rows.rows.clear()
            if not source:
                try:
                    source_url = await _from_file(
                        pid, keep, dims, read_from, end_period, rows, seconds, naming
                    )
                    source = "full-table file"
                except _Blocked:
                    blocked = True
                    rows.rows.clear()
                    source_url = await _from_wds(
                        pid, cube, kept, read_from, end_period, rows, codes, seconds, naming
                    )
                    source = "WDS by coordinate"
    except _TooManyRows as exc:
        raise _too_many_rows(cube, kept, literals, dim_columns) from exc
    except ScanLimitExceeded as exc:
        raise UpstreamUnavailable(
            client._m(
                f"Reading table {context.table_number(pid)} took longer than this tool's "
                f"{seconds:.0f} s; narrow `members` or the periods, or retry.",
                f"La lecture du tableau {context.table_number(pid)} a dépassé les "
                f"{seconds:.0f} s de cet outil ; réduisez `members` ou les périodes, ou "
                "réessayez.",
            )
        ) from exc
    if not rows.rows:
        if read_from != start_period:
            # These members end long before the table does: read every period instead.
            return await query_table(
                pid,
                sql,
                members=members,
                start_period=str(cube.get("cubeStartDate"))[:10],
                end_period=end_period,
                latest_n=latest_n,
            )
        first = str(cube.get("cubeStartDate") or "")[:10]
        last = str(cube.get("cubeEndDate") or "")[:10]
        raise NotFound(
            client._m(
                "No row of the table matches `members` and the periods asked for. The table "
                f"covers {first} to {last}; leave out start_period, or pass latest_n.",
                "Aucune ligne du tableau ne correspond à `members` et aux périodes demandées. "
                f"Le tableau couvre {first} à {last} ; retirez start_period ou passez latest_n.",
            )
        )
    # Off the event loop: a slice may hold MAX_ROWS rows.
    used = rows.rows
    if latest_n is not None:
        newest = set(sorted({r[4] for r in used if r[4] is not None})[-latest_n:])
        used = [r for r in used if r[4] is None or r[4] in newest]
    kept_rows = list(rows.rows)
    if extras:
        used = [(*r, *(value(r) for _, _, value in extras)) for r in used]
    table = await run_in_pool(_obs_table, list(used), columns, with_codes)
    if hit is None:
        _keep(
            slice_key,
            _KeptSlice(kept_rows, rows.seen, source, source_url, time.monotonic(), rows.spans),
        )
    rows.rows = used
    findings = await _checks(table, text, rows, cube, [*dim_columns, *aliases], pid)
    seconds_sql = query.query_time_limit()
    try:
        result = await duck_sandbox.run_query(
            [table],
            text,
            seconds=seconds_sql,
            row_cap=query.constants.QUERY_ROW_CAP,
            max_chars=query.constants.QUERY_MAX_RESULT_CHARS,
            max_cell_chars=query.constants.QUERY_MAX_CELL_CHARS,
        )
    except duck_sandbox.SandboxError as exc:
        raise query._sandbox_error(exc, seconds_sql, hint=_working_query(dim_columns)) from exc
    if undated := sum(1 for r in rows.rows if r[4] is None):
        # Such a row cannot be placed in time: a date filter or ORDER BY ref_period
        # would drop or misplace it without saying so.
        count_fr = f"{undated:,}".replace(",", " ")  # as the coverage line writes counts
        findings.warn(
            client._m(
                (
                    "undated_rows: 1 row of obs has a REF_DATE this tool could not read as a "
                    "date, so its ref_period is NULL: a filter on ref_period leaves it out, and "
                    "ORDER BY ref_period puts it last."
                    if undated == 1
                    else f"undated_rows: {undated:,} rows of obs have a REF_DATE this tool "
                    "could not read as a date, so their ref_period is NULL: a filter on "
                    "ref_period leaves them out, and ORDER BY ref_period puts them last."
                ),
                (
                    "undated_rows : 1 ligne de obs a une REF_DATE que cet outil n'a pas pu lire "
                    "comme une date ; sa ref_period est NULL : un filtre sur ref_period l'écarte, "
                    "et ORDER BY ref_period la place en dernier."
                    if undated == 1
                    else f"undated_rows : {count_fr} lignes de obs ont une REF_DATE que cet "
                    "outil n'a pas pu lire comme une date ; leur ref_period est NULL : un filtre "
                    "sur ref_period les écarte, et ORDER BY ref_period les place en dernier."
                ),
            )
        )
    if rows.spans:
        # The vector and coordinate tools give WDS's refPer, a fiscal year's first day;
        # the CSV's 2019/2020 holds no month, so the two can differ by months.
        findings.warn(
            client._m(
                "span_periods: periods written with two ends, like 2019/2020, are dated by "
                "the first day of their first side (2019/2020 is 1 January 2019), whereas "
                "the vector and coordinate tools date a fiscal year by its first day (e.g. "
                "2019-04-01): year(ref_period) is the first year of the span.",
                "span_periods : les périodes écrites avec deux bornes, comme 2019/2020, sont "
                "datées du premier jour de leur première borne (2019/2020 est le 1er janvier "
                "2019), alors que les outils par vecteur et par coordonnée datent un exercice "
                "de son premier jour (p. ex. 2019-04-01) : year(ref_period) est la première "
                "année de la période.",
            )
        )
    release = str(cube.get("releaseTime") or "")[:10]
    citation = client._m(
        f"Statistics Canada. Table {context.table_number(pid)}, {rows.title}. Released {release}.",
        f"Statistique Canada. Tableau {context.table_number(pid)}, "
        f"{cube.get('cubeTitleFr') or rows.title}. Diffusé le {release}.",
    )
    return TableQueryResult(
        sql=text,
        columns=result.columns,
        column_types=result.types,
        rows=result.rows,
        row_count=len(result.rows),
        truncated=result.truncated,
        input_rows=len(rows.rows),
        rows_read=rows.seen,
        product_id=pid,
        table_id=f"{context.table_number(pid)}",
        table_title=rows.title,
        citation=citation,
        dimension_columns=dict(zip(names, dim_columns, strict=True)),
        source=source,
        warnings=findings.warnings,
        provenance=make_provenance(
            source="statcan-wds",
            url=source_url,
            cached=hit is not None,
            schema_name="statcan.wds.TableQueryResult",
            coverage=client._m(
                f"{len(rows.rows):,} rows of {rows.seen:,} read loaded into obs ({source})"
                + (
                    f"; the slice was read for an earlier call, at most "
                    f"{SLICE_CACHE_SECONDS // 60} minutes ago, and the table has had no "
                    "release since"
                    if hit is not None
                    else ""
                ),
                f"{fr_number(len(rows.rows))} lignes sur {fr_number(rows.seen)} lues chargées dans "
                f"obs ({source})"
                + (
                    f" ; la tranche a été lue pour un appel précédent, il y a au plus "
                    f"{SLICE_CACHE_SECONDS // 60} minutes, et le tableau n'a pas eu de "
                    "diffusion depuis"
                    if hit is not None
                    else ""
                ),
            ),
            limits=join_limits(
                client._m(
                    f"at most {MAX_ROWS:,} rows in obs and {query.constants.QUERY_ROW_CAP} in "
                    f"the result; tables over {MAX_ZIP_BYTES // 2**20} MB zipped are not read; "
                    "member and dimension names are in English",
                    f"au plus {fr_number(MAX_ROWS)} lignes dans obs et "
                    f"{query.constants.QUERY_ROW_CAP} "
                    f"dans le résultat ; les tableaux de plus de {MAX_ZIP_BYTES // 2**20} Mo "
                    "compressés ne sont pas lus ; noms des membres et des dimensions en "
                    "anglais",
                ),
                "result truncated at the row cap" if result.truncated else None,
                client._m(
                    "read by WDS coordinate: a slice too large for the row cap is refused only "
                    "after its rows are read, or when the time budget runs out, so narrow "
                    "`members` or the periods first for a long history over many members",
                    "lu par coordonnée WDS : une tranche trop grande pour le plafond de lignes "
                    "n'est refusée qu'après lecture de ses lignes ou à la fin du temps alloué ; "
                    "réduisez d'abord `members` ou les périodes pour un long historique sur "
                    "beaucoup de membres",
                )
                if blocked
                else None,
            ),
            lang=lang,
        ),
    )


def _obs_table(
    rows: list[Any], columns: list[tuple[str, str]], with_codes: Mapping[str, dict[str, str]]
) -> duck_sandbox.Table:
    # Sorted by series then period, so the sandbox's run-length encoding packs every
    # column that repeats within a series (titles, units, members).
    rows.sort(key=lambda r: (r[0], r[3], r[4] or date.min))
    values = [list(col) for col in zip(*rows, strict=True)]
    for i, (name, _) in enumerate(columns):
        if coded := with_codes.get(name):
            values[i] = [coded.get(v, v) for v in values[i]]
    return duck_sandbox.Table(name="obs", columns=columns, values=values)


async def _checks(
    table: duck_sandbox.Table,
    sql: str,
    rows: _Slice,
    cube: Mapping[str, Any],
    dim_columns: list[str],
    pid: int,
) -> query_checks.Findings:
    """query_checks.py on the slice: refuse a wrong query, warn about the rest."""
    text_columns = query_checks.TEXT_COLUMNS | set(dim_columns)
    held = {
        name: set(column)
        for (name, _), column in zip(table.columns, table.values, strict=True)
        if name in text_columns
    }
    planned = query_checks.plan(sql, dim_columns)
    query_checks.check_literals(planned.literals, held)
    if not planned.diagnostic_sql:
        return query_checks.Findings()
    try:
        result = await duck_sandbox.run_query(
            [table],
            planned.diagnostic_sql,
            seconds=query.query_time_limit(),
            row_cap=query_checks.MAX_GROUPS * len(planned.aggregates),
            max_chars=query.constants.QUERY_MAX_RESULT_CHARS,
            max_cell_chars=query.constants.QUERY_MAX_RESULT_CHARS,
        )
    except duck_sandbox.SandboxError:
        return query_checks.Findings()
    refs = {
        r[0]: query_checks.SeriesRef(vector_id=r[0], product_id=pid, coordinate=r[3], name=r[11])
        for r in {r[0]: r for r in rows.rows}.values()
    }
    findings = query_checks.evaluate(
        planned, result.rows, list(refs.values()), query_checks.hierarchy_from({pid: dict(cube)})
    )
    if findings.refusals:
        raise query_checks.refusal_error(findings)
    return findings
