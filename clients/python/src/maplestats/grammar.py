"""Chainable, lazy queries: ms.table(...).filter(...).tail(12).collect().

A query holds what was asked and sends nothing until collect(), .result,
.citation or .code(). Each step returns a new query, so a base query can be
reused. What the server can select (table members, periods, CMHC and Alberta
filters) is asked of it; the rest is applied here to the rows. A result the
server had to cut raises, so a filtered answer is never silently partial.
"""

from __future__ import annotations

import calendar
import copy
import datetime as dt
import itertools
import re
import unicodedata
import warnings
from collections.abc import Iterable
from typing import Any, Self

import polars as pl

from maplestats.client import Client, MapleStatsError, Result
from maplestats.tidy import (
    _TRIMMED,
    _cut_text,
    citations,
    clean_name,
    provenance,
    resolve_shared_notes,
    with_computed_values,
)

_PERIOD_COLUMNS = ("ref_period", "ref_date", "date")

# Columns of a table result that are not dimensions.
_TABLE_COLUMNS = (
    *_PERIOD_COLUMNS,
    "value",
    "transformed_value",
    "unit",
    "scale",
    "scale_multiplier",
    "status",
    "symbol",
    "vector_id",
    "coordinate",
    "series_title",
    "decimals",
    "release_time",
)

_TRANSFORMS = ("transform", "frequency", "aggregation", "window", "index_base")


def _fold(value: Any) -> str:
    """Lower case without accents, to compare names."""
    plain = unicodedata.normalize("NFKD", str(value))
    return "".join(c for c in plain if not unicodedata.combining(c)).casefold().strip()


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list | tuple | set | pl.Series):
        return list(value)
    return [value]


def _period(value: str | int | dt.date | None) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, dt.date) else str(value)


def _day(period: str, last: bool) -> str:
    """A year or month written out as its first or last day."""
    if re.fullmatch(r"\d{4}", period):
        return period + ("-12-31" if last else "-01-01")
    if not re.fullmatch(r"\d{4}-\d{2}", period):
        return period
    year, month = int(period[:4]), int(period[5:])
    day = calendar.monthrange(year, month)[1] if last else 1
    return f"{period}-{day:02d}"


def _with_dates(data: pl.DataFrame) -> pl.DataFrame:
    """The period columns as dates, when every value reads as one."""
    for name in _PERIOD_COLUMNS:
        if name in data.columns and data[name].dtype == pl.String:
            dates = data[name].str.slice(0, 10).str.to_date("%Y-%m-%d", strict=False)
            if dates.null_count() == data[name].null_count():
                data = data.with_columns(dates.alias(name))
    return data


def _frame(rows: list[dict[str, Any]]) -> pl.DataFrame:
    names = list(dict.fromkeys(name for row in rows for name in row))
    data = pl.DataFrame(
        {name: [row.get(name) for row in rows] for name in names}, strict=False
    )
    for name in ("value", "transformed_value"):
        if name in data.columns and data[name].dtype != pl.String:
            data = data.with_columns(pl.col(name).cast(pl.Float64))
    return _with_dates(data)


def _latest_periods(data: pl.DataFrame, column: str, n: int) -> pl.DataFrame:
    """The rows of the n latest distinct values of `column`, order kept."""
    if column not in data.columns:
        return data.tail(n)
    newest = data[column].unique().sort(descending=True).head(n)
    return data.filter(pl.col(column).is_in(newest.implode()))


def _refuse_cut(tool: str, raw: Any, advice: str) -> None:
    """Raise when the server says it left rows out."""
    if not isinstance(raw, dict):
        return
    said = _cut_text(raw)
    limits = str(provenance(raw).get("limits") or "")
    if not said and _TRIMMED.search(limits):
        said = limits
    for name in ("complete", "scan_complete"):
        if raw.get(name) is False:
            said = f"{name} is false. {limits}"
    if said:
        raise MapleStatsError(
            f"{tool} could not return all the rows asked for: {said} {advice}"
        )


class Query:
    """A request that has not been sent. See ms.table, ms.series and ms.query."""

    _tool = ""
    _can_tail = True
    _can_span = True

    def __init__(
        self, arguments: dict[str, Any], client: Client, lang: str = "en"
    ) -> None:
        if lang == "fr":
            arguments["lang"] = "fr"
        self._arguments = arguments
        self._client = client
        self._lang = lang
        self._named: list[tuple[str, Any]] = []
        self._where: list[pl.Expr] = []
        self._tail: int | None = None
        self._start: str | None = None
        self._end: str | None = None
        self._cache: Result | None = None
        self._calls: list[tuple[str, dict[str, Any]]] = []

    def _copy(self) -> Self:
        query = copy.copy(self)
        query._named = list(self._named)
        query._where = list(self._where)
        query._cache = None
        query._calls = []
        return query

    # The grammar ---------------------------------------------------------------

    def filter(self, *predicates: pl.Expr, **named: Any) -> Self:
        """Narrow the query. Calls add up, as polars filters do.

        `name=value` picks a table dimension, a source's filter or a column
        (`geo="Canada"`, a list for several, a function of the name for
        conditions). Polars expressions, such as `pl.col("value") > 100`, are
        applied to the rows after they arrive, within the periods of tail() or
        between() (the whole history when neither is given).
        """
        query = self._copy()
        query._where += list(predicates)
        query._named += list(named.items())
        return query

    def tail(self, n: int) -> Self:
        """Keep the n latest periods of each series (polars' tail, by period)."""
        if not self._can_tail:
            raise MapleStatsError(f"tail() does not apply to {self._tool}.")
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise MapleStatsError("tail() takes one positive whole number.")
        query = self._copy()
        query._tail = n
        return query

    def between(
        self,
        start: str | int | dt.date | None = None,
        end: str | int | dt.date | None = None,
    ) -> Self:
        """Keep the periods from start to end, both included.

        "2024", "2024-03", "2024-03-01" or a date; leave one out for an open range.
        """
        if not self._can_span:
            raise MapleStatsError(f"between() does not apply to {self._tool}.")
        query = self._copy()
        query._start, query._end = _period(start), _period(end)
        return query

    # Running -------------------------------------------------------------------

    def collect(self) -> pl.DataFrame:
        """Run the query (once) and return its rows."""
        return self.result.data

    @property
    def result(self) -> Result:
        """The rows with citation, provenance and the raw answer."""
        if self._cache is None:
            self._cache = self._run()
        return self._cache

    @property
    def citation(self) -> list[str]:
        """The source lines to carry with the values. Runs the query if needed."""
        return self.result.citation

    @property
    def provenance(self) -> dict[str, Any]:
        """Source, URL, dates, licence and caveats. Runs the query if needed."""
        return self.result.provenance

    def code(self, language: str = "python", lang: str = "en") -> str:
        """A script that fetches the same data straight from the publisher.

        language is "python", "r", "stata", "julia", "sas" or "excel"; not every
        source has every one. Filters applied here to the rows are not in it.
        """
        self.result  # noqa: B018 - the calls made are what the script repeats
        if len(self._calls) != 1:
            raise MapleStatsError(
                "This query took several calls; narrow each filter to one value "
                "to get its script."
            )
        if self._where:
            warnings.warn(
                "The script does not apply the polars expressions of filter().",
                stacklevel=2,
            )
        tool, arguments = self._calls[0]
        written = self._client.reproduce_code(tool, arguments, language, lang)
        scripts = written.get("scripts") or []
        if not scripts:
            notes = " ".join(map(str, written.get("notes") or []))
            raise MapleStatsError(f"No {language} script for {tool}. {notes}")
        return scripts[0]["code"]

    def __repr__(self) -> str:
        lines = [f"<maplestats query: {self._tool}>"]
        lines += [f"  {k} = {v!r}" for k, v in self._arguments.items()]
        lines += [f"  filter {k} = {v!r}" for k, v in self._named]
        lines += [f"  filter {expr}" for expr in self._where]
        if self._tail:
            lines.append(f"  tail {self._tail}")
        if self._start or self._end:
            lines.append(f"  between {self._start} and {self._end}")
        lines.append("Run with .collect().")
        return "\n".join(lines)

    def _fetch(self, tool: str, arguments: dict[str, Any]) -> Any:
        self._calls.append((tool, arguments))
        return self._client.call_tool(tool, **arguments)

    def _result_of(self, data: pl.DataFrame, raws: list[Any]) -> Result:
        """Apply the polars expressions and attach the source of each call."""
        for expr in self._where:
            data = data.filter(expr)
        cited = list(dict.fromkeys(line for raw in raws for line in citations(raw)))
        tool, arguments = self._calls[0]
        return Result(
            data=data,
            citation=cited,
            provenance=provenance(raws[0]),
            left_out={},
            tool=tool,
            arguments=arguments,
            raw=raws[0] if len(raws) == 1 else raws,
        )

    def _match_column(self, data: pl.DataFrame, name: str, wanted: Any) -> pl.DataFrame:
        """Rows whose column passes; a value that matches nothing is an error."""
        if not data.width:
            return data
        key = clean_name(name)
        if key == "geo" and "geo" not in data.columns:
            key = "geography"
        column = next((c for c in data.columns if c == name), None) or next(
            (c for c in data.columns if clean_name(c) == key), None
        )
        if column is None:
            raise MapleStatsError(
                f'No column "{name}". The result has: {", ".join(data.columns)}.'
            )
        found = data[column].drop_nulls().unique(maintain_order=True).to_list()
        if callable(wanted):
            keep = [v for v in found if wanted(v)]
        else:
            asked = [_fold(v) for v in _as_list(wanted)]
            keep = [v for v in found if _fold(v) in asked]
            missing = set(asked) - {_fold(v) for v in keep}
            if missing and data.height:
                shown = ", ".join(map(str, found[:12]))
                raise MapleStatsError(
                    f'No "{column}" equal to {sorted(missing)}. It has: {shown}.'
                )
        return data.filter(
            pl.col(column).is_in(pl.Series(keep, strict=False).implode())
        )

    def _run(self) -> Result:
        raise NotImplementedError


class TableQuery(Query):
    """A Statistics Canada table: one row per series and period."""

    _tool = "wds_get_data_from_cube_coord"

    def _dimensions(self, members: bool) -> list[dict[str, Any]]:
        """The table's dimensions, with every member name when asked."""
        found: dict[str, dict[str, Any]] = {}
        offset = 0
        while True:
            raw = self._client.call_tool(
                "wds_get_cube_metadata",
                product_id=self._arguments["product_id"],
                member_limit=2000 if members else 1,
                member_offset=offset,
                footnote_limit=0,
            )
            more = False
            for dimension in raw["dimensions"]:
                entry = found.setdefault(
                    dimension["dimension_name_en"],
                    {
                        "en": dimension["dimension_name_en"],
                        "fr": dimension.get("dimension_name_fr") or "",
                        "members": [],
                    },
                )
                entry["members"] += [
                    m[f"member_name_{self._lang}"] for m in dimension["members"]
                ]
                more |= dimension["member_count"] > offset + 2000
            if not (members and more):
                return list(found.values())
            offset += 2000

    def _find_dimension(
        self, name: str, dimensions: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        """By full name (English or French), else its first word(s), else geo."""
        key = clean_name(name)
        names = [(d, clean_name(d[lang])) for d in dimensions for lang in ("en", "fr")]
        for dimension, full in names:
            if full == key:
                return dimension
        if key == "geo":
            found = [d for d, full in names if full.startswith("geo")]
        else:
            found = [d for d, full in names if full.startswith(key + "_")]
        unique = list({d["en"]: d for d in found}.values())
        if len(unique) > 1:
            listed = ", ".join(d[self._lang] for d in unique)
            raise MapleStatsError(f'"{name}" could be {listed}: name one in full.')
        return unique[0] if unique else None

    def _members(self) -> tuple[dict[str, list[Any]], list[tuple[str, Any]]]:
        """The members to ask the server for, and the filters left for the rows."""
        members: dict[str, list[Any]] = {}
        kept: list[tuple[str, Any]] = []
        if not self._named:
            return members, kept
        full = any(callable(value) for _, value in self._named)
        dimensions = self._dimensions(full)
        for name, value in self._named:
            dimension = self._find_dimension(name, dimensions)
            if dimension is None:
                if clean_name(name) not in _TABLE_COLUMNS:
                    listed = ", ".join(d[self._lang] for d in dimensions)
                    raise MapleStatsError(
                        f'The table has no dimension or column "{name}". '
                        f"Its dimensions are: {listed}."
                    )
                kept.append((name, value))
                continue
            label = dimension[self._lang] or dimension["en"]
            if callable(value):
                chosen = [m for m in dimension["members"] if value(m)]
            else:
                chosen = _as_list(value)
            if label in members:
                narrower = {_fold(v) for v in chosen}
                chosen = [v for v in members[label] if _fold(v) in narrower]
            if not chosen:
                raise MapleStatsError(f'No member of "{label}" passes the filters.')
            members[label] = chosen
        return members, kept

    def _series_rows(self, raw: dict[str, Any]) -> list[dict[str, Any]]:
        """Tidy rows: the period, one column per dimension, the value and its codes."""
        payload = resolve_shared_notes(raw)
        listed = payload.get("series") or [payload]
        rows: list[dict[str, Any]] = []
        for series in listed:
            series = with_computed_values(series)
            context = series.get("context") or {}
            dimensions = {
                clean_name(m["dimension"]): m["member"]
                for m in context.get("members") or []
            }
            for point in series.get("observations") or []:
                row = {"ref_period": point.get("ref_period") or point.get("ref_date")}
                row |= dimensions
                row["value"] = point.get("value")
                computed = point.get("transformed") or {}
                if "value" in computed:
                    row["transformed_value"] = computed["value"]
                row |= {
                    "unit": context.get("unit"),
                    "scale": context.get("scale"),
                    "scale_multiplier": point.get("scale_multiplier"),
                    "status": point.get("status"),
                    "symbol": point.get("symbol"),
                    "vector_id": series.get("vector_id"),
                    "coordinate": series.get("coordinate"),
                    "series_title": context.get("series_title"),
                    "decimals": point.get("decimals"),
                    "release_time": point.get("release_time"),
                }
                rows.append(row)
        failed = payload.get("failed")
        if failed:
            warnings.warn(f"Series not returned: {failed}", stacklevel=2)
        return rows

    def _run(self) -> Result:
        members, kept = self._members()
        arguments = dict(self._arguments)
        # An empty `members` makes the server list the dimensions it needs.
        arguments["members"] = {
            k: v[0] if len(v) == 1 else v for k, v in members.items()
        }
        start, end = self._start, self._end
        # Filters on the rows are over the whole history unless a span says otherwise.
        if (kept or self._where) and not (start or end or self._tail):
            start = "1800"
        if start:
            arguments["start_period"] = start
        if end:
            arguments["end_period"] = end
        if self._tail and not (start or end):
            arguments["latest_n"] = self._tail
        product = self._arguments["product_id"]
        advice = f"Narrow it with filter(), tail() or between(), or use ms.download({product!r})."
        try:
            raw = self._fetch(self._tool, arguments)
        except MapleStatsError as error:
            if "needs one member" in str(error):
                raise MapleStatsError(
                    f"{error}\nIn Python, add them with filter(), for example "
                    'filter(**{"Dimension name": "member"}).'
                ) from None
            if "one call takes" in str(error):
                raise MapleStatsError(f"{error} {advice}") from None
            raise
        _refuse_cut(self._tool, raw, advice)
        data = _frame(self._series_rows(raw))
        for name, value in kept:
            data = self._match_column(data, name, value)
        if self._tail and (start or end):
            data = _latest_periods(data, "ref_period", self._tail)
        return self._result_of(data, [raw])


class VectorQuery(TableQuery):
    """Statistics Canada series by vector number."""

    _tool = "wds_get_data_from_vectors"

    def _run(self) -> Result:
        tool, arguments = self._tool, dict(self._arguments)
        start, end = self._start, self._end
        if (self._named or self._where) and not (start or end or self._tail):
            start = "1800"
        if start or end:
            # This tool wants both ends.
            tool = "wds_get_data_by_reference_period_range"
            arguments["start_ref_period"] = _day(start or "1800", last=False)
            arguments["end_ref_period"] = _day(
                end or dt.date.today().isoformat(), last=True
            )
        elif self._tail:
            arguments["latest_n"] = self._tail
        raw = self._fetch(tool, arguments)
        _refuse_cut(tool, raw, "Narrow it with tail() or between().")
        data = _frame(self._series_rows(raw))
        for name, value in self._named:
            data = self._match_column(data, name, value)
        if self._tail and (start or end):
            data = _latest_periods(data, "ref_period", self._tail)
        return self._result_of(data, [raw])


class SeriesQuery(Query):
    """Bank of Canada series: one row per series and date."""

    _tool = "boc_get_observations"

    def _run(self) -> Result:
        arguments = dict(self._arguments)
        start, end = self._start, self._end
        if (self._named or self._where) and not (start or end or self._tail):
            start = "1800"
        if start:
            arguments["start_date"] = _day(start, last=False)
        if end:
            arguments["end_date"] = _day(end, last=True)
        if self._tail and not (start or end):
            arguments["recent"] = self._tail
        raw = self._fetch(self._tool, arguments)
        _refuse_cut(self._tool, raw, "Narrow it with tail() or between().")
        payload = with_computed_values(resolve_shared_notes(raw))
        about = payload.get("series") or {}
        rows = []
        for point in payload.get("observations") or []:
            values = point.get("values") or {}
            computed = point.get("transformed") or {}
            for name in dict.fromkeys([*values, *computed]):
                row = {"date": point.get("ref_date"), "series": name}
                row["value"] = values.get(name)
                if computed:
                    row["transformed_value"] = computed.get(name)
                row["label"] = (about.get(name) or {}).get("label")
                row["unit"] = (about.get(name) or {}).get("unit")
                rows.append(row)
        data = _frame(rows)
        if data.height:
            data = data.sort("series", "date", maintain_order=True)
        for name, value in self._named:
            data = self._match_column(data, name, value)
        if self._tail and (start or end):
            data = _latest_periods(data, "date", self._tail)
        return self._result_of(data, [raw])


class ToolQuery(Query):
    """Any tool of the server. filter() applies to the rows that come back."""

    _can_tail = False
    _can_span = False

    def __init__(
        self, tool: str, arguments: dict[str, Any], client: Client, lang: str = "en"
    ) -> None:
        super().__init__(arguments, client, lang)
        self._tool = tool

    def _run(self) -> Result:
        self._calls.append((self._tool, dict(self._arguments)))
        result = self._client.get_data(self._tool, **self._arguments)
        if self._named or self._where:
            _refuse_cut(
                self._tool, result.raw, "Ask the tool for less, or for more rows."
            )
        data = result.data
        for name, value in self._named:
            data = self._match_column(data, name, value)
        for expr in self._where:
            data = data.filter(expr)
        result.data = data
        return result


class CmhcQuery(Query):
    """A CMHC Housing Market Information Portal table, one row per cell."""

    _tool = "cmhc_get_table_data"
    # Filters the server applies itself.
    _SERVER = ("dwelling_type", "dwelling_type_desc_en", "season")

    def __init__(
        self,
        arguments: dict[str, Any],
        by: str,
        over: str,
        client: Client,
        lang: str = "en",
    ) -> None:
        super().__init__(arguments, client, lang)
        self._by = clean_name(by)
        self._series = clean_name(over) in ("historical_time_periods", "timeseries")
        self._over = "period" if self._series else clean_name(over)
        self._can_tail = self._can_span = self._series

    def _geography(self, kind: str, name: str) -> dict[str, str]:
        """The server's geography for a name; `geo` must be one kind only."""
        if kind == "geo" and _fold(name) == "canada":
            return {}
        if kind == "province":
            return {"geography_type": "Province", "geography_id": name}
        if kind == "geo":
            raw = self._client.call_tool("cmhc_list_provinces")
            province = [p for p in raw["provinces"] if _fold(p["name"]) == _fold(name)]
            if province:
                found = self._client.call_tool(
                    "cmhc_list_metropolitan_areas", name=name
                )
                if any(_fold(a["name"]) == _fold(name) for a in found["areas"]):
                    raise MapleStatsError(
                        f'"{name}" is a province and a city: use province= or metro=.'
                    )
                return {
                    "geography_type": "Province",
                    "geography_id": province[0]["id"],
                }
        return {"geography_type": "MetropolitanMajorArea", "geography_id": name}

    def _run(self) -> Result:
        arguments = dict(self._arguments)
        places: list[tuple[str, Any]] = []
        server: dict[str, str] = {}
        local: list[tuple[str, Any]] = []
        for name, value in self._named:
            key = clean_name(name)
            if key in ("geo", "geography", "province", "metro", "cma"):
                kind = {"geography": "geo", "cma": "metro"}.get(key, key)
                places += [(kind, v) for v in _as_list(value)]
            elif key in (self._by, self._over, "value", "flag"):
                local.append((name, value))
            elif key in self._SERVER:
                if callable(value) or len(_as_list(value)) != 1:
                    raise MapleStatsError(f"CMHC takes one value of {name} a query.")
                server[key] = str(_as_list(value)[0])
            else:
                raise MapleStatsError(
                    f'CMHC has no filter "{name}" here: use geo, province, metro, '
                    f"dwelling_type, season, {self._by} or {self._over}."
                )
        if server:
            arguments["filters"] = server
        raws, rows = [], []
        for kind, place in places or [("geo", "Canada")]:
            raw = self._fetch(self._tool, arguments | self._geography(kind, str(place)))
            raws.append(raw)
            for line in raw["rows"]:
                period = line["period"]
                for column, cell in line["values"].items():
                    row: dict[str, Any] = {self._over: period}
                    if self._series:
                        row["date"] = _cmhc_date(period)
                    row["geography"] = raw.get("geography_name")
                    if raw.get("dwelling_type"):
                        row.setdefault("dwelling_type", raw["dwelling_type"])
                    row[self._by] = column
                    row["value"] = cell.get("value")
                    row["flag"] = cell.get("flag")
                    rows.append(row)
        data = _frame(rows)
        if self._start:
            data = data.filter(pl.col("date") >= _as_date(self._start, last=False))
        if self._end:
            data = data.filter(pl.col("date") <= _as_date(self._end, last=True))
        for name, value in local:
            data = self._match_column(data, name, value)
        if self._tail:
            data = _latest_periods(data, "date", self._tail)
        return self._result_of(data, raws)


_MONTHS = {name.casefold(): i for i, name in enumerate(calendar.month_name) if name}
_MONTHS |= {name.casefold(): i for i, name in enumerate(calendar.month_abbr) if name}


def _cmhc_date(period: str) -> str | None:
    """The first day of a period CMHC writes as "2026 October" or "2026"."""
    year = re.search(r"\b(19|20)\d{2}\b", period)
    if not year:
        return None
    month = next((_MONTHS[w] for w in _fold(period).split() if w in _MONTHS), 1)
    return f"{year[0]}-{month:02d}-01"


def _as_date(period: str, last: bool) -> dt.date:
    return dt.date.fromisoformat(_day(period, last))


class AlbertaQuery(Query):
    """An Alberta Economic Dashboard table."""

    _tool = "ab_economic_get_data"

    def _columns(self) -> list[str]:
        raw = self._client.call_tool(
            "ab_economic_get_table_fields", table=self._arguments["table"]
        )
        return [column["name"] for column in raw["columns"]]

    def _choices(self) -> tuple[dict[str, list[Any]], list[tuple[str, Any]]]:
        """Column values the server filters on, and functions applied here."""
        choices: dict[str, list[Any]] = {}
        local: list[tuple[str, Any]] = []
        if not self._named:
            return choices, local
        columns = self._columns()
        for name, value in self._named:
            key = clean_name(name)
            key = "geo_name" if key == "geo" else key
            column = next((c for c in columns if clean_name(c) == key), None)
            if column is None:
                listed = ", ".join(columns)
                raise MapleStatsError(f'No column "{name}". The table has: {listed}.')
            if callable(value) or column in ("Date", "Value"):
                local.append((column, value))
                continue
            chosen = _as_list(value)
            if column in choices:
                chosen = [v for v in choices[column] if v in chosen]
            if not chosen:
                raise MapleStatsError(f'No value of "{column}" passes the filters.')
            choices[column] = chosen
        return choices, local

    def _run(self) -> Result:
        choices, local = self._choices()
        arguments = dict(self._arguments, limit=2000)
        if self._start:
            arguments["start_date"] = _day(self._start, last=False)
        if self._end:
            arguments["end_date"] = _day(self._end, last=True)
        raws, rows = [], []
        for combination in itertools.product(*choices.values()):
            call = dict(arguments)
            if choices:
                call["filters"] = dict(zip(choices, map(str, combination), strict=True))
            raw = self._fetch(self._tool, call)
            raws.append(raw)
            found = raw["rows"]
            if raw["total_rows"] > raw["returned_count"]:
                # The oldest date returned may be incomplete; newer ones are whole.
                dates = {row["Date"] for row in found}
                if not self._tail or len(dates) <= self._tail or local or self._where:
                    raise MapleStatsError(
                        f"{raw['total_rows']:,} rows match and one call returns "
                        f"{raw['returned_count']:,}: filter to fewer series, or "
                        "narrow with between()."
                    )
            rows += found
        data = _frame([{clean_name(k): v for k, v in row.items()} for row in rows])
        for name, value in local:
            data = self._match_column(data, clean_name(name), value)
        if self._tail:
            data = _latest_periods(data, "date", self._tail)
        return self._result_of(data, raws)


class IsqQuery(Query):
    """A table of the Institut de la statistique du Québec, read whole."""

    _tool = "isq_get_table"
    _can_tail = False
    _can_span = False

    def _run(self) -> Result:
        raws, rows, offset = [], [], 0
        while True:
            raw = self._fetch(
                self._tool, dict(self._arguments, offset=offset, max_rows=5000)
            )
            raws.append(raw)
            found = raw.get("rows") or []
            # ISQ's signs (r revised, p provisional, F unreliable) stay with the row.
            flags = raw.get("flags") or []
            for row, signs in itertools.zip_longest(found, flags[: len(found)]):
                rows.append(row | {f"{k} flag": v for k, v in (signs or {}).items()})
            offset += raw.get("returned_count") or 0
            if not raw.get("returned_count") or offset >= raw.get("total_rows", 0):
                break
        if raws[0].get("kind") == "static":
            raise MapleStatsError(
                "This ISQ table is a fixed layout, not rows: use "
                'ms.get_data("isq_get_table", table=...) for its cells.'
            )
        del self._calls[1:]
        data = _frame(rows)
        for name, value in self._named:
            data = self._match_column(data, name, value)
        return self._result_of(data, raws[:1])


# Entry points ------------------------------------------------------------------


def _transforms(asked: dict[str, Any]) -> dict[str, Any]:
    unknown = [name for name in asked if name not in _TRANSFORMS]
    if unknown:
        raise TypeError(f"Unknown argument {unknown[0]!r}.")
    return {
        name: value
        for name, value in asked.items()
        if value is not None and (name, value) != ("transform", "level")
    }


def table_query(
    table: str | int, client: Client, lang: str, asked: dict[str, Any]
) -> TableQuery:
    return TableQuery({"product_id": table} | _transforms(asked), client, lang)


def series_query(
    series: str | int | Iterable[str | int],
    source: str | None,
    client: Client,
    lang: str,
    asked: dict[str, Any],
) -> SeriesQuery | VectorQuery:
    wanted = [series] if isinstance(series, str | int) else list(series)
    vectors = all(
        isinstance(s, int) or re.fullmatch(r"v\d{5,}", str(s)) for s in wanted
    )
    source = source or ("statcan" if vectors else "boc")
    if source == "boc":
        arguments = {"series_names": [str(s) for s in wanted]} | _transforms(asked)
        return SeriesQuery(arguments, client, lang)
    if source != "statcan":
        raise MapleStatsError(f'source is "boc" or "statcan", not {source!r}.')
    numbers = [re.sub(r"^[vV]", "", str(s)) for s in wanted]
    if not all(n.isdigit() for n in numbers):
        raise MapleStatsError(
            'A StatCan series is a vector number such as 41690973 or "v41690973"; '
            "use ms.table() to pick a series by its members."
        )
    arguments = {"vector_ids": [int(n) for n in numbers]} | _transforms(asked)
    return VectorQuery(arguments, client, lang)
