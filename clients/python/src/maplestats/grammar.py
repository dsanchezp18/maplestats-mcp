"""Chainable, lazy queries: ms.table(...).filter(...).tail(12).collect().

A query holds its steps in the order written and sends nothing until it is
used: collect(), .citation, .code(), showing it, len(q), q["value"] or any
polars DataFrame method. What the server can select (table members, periods,
CMHC and Alberta filters) is asked of it; the other steps run here, in order.
With no tail() or between() the whole history comes back, read in pages when
the server trims it. What cannot be returned whole raises.
"""

from __future__ import annotations

import calendar
import copy
import datetime as dt
import difflib
import html
import itertools
import json
import math
import re
import unicodedata
import warnings
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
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

# The most series one query fetches, as in the R package.
MAX_SERIES = 300
MAX_PLACES = 50
MAX_PAGES = 30
FIRST_DAY = "1800-01-01"
LAST_DAY = "2100-12-31"

# Columns of a table result that are not dimensions.
_TABLE_COLUMNS = (
    "ref_date",
    "ref_period",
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

# Columns that differ from row to row within a series: a condition on one does
# not commute with tail().
_ROW_LEVEL = {
    "ref_date",
    "ref_period",
    "date",
    "period",
    "value",
    "transformed_value",
    "status",
    "symbol",
    "scale_multiplier",
    "decimals",
    "release_time",
    "flag",
    "quality",
}

_PROVINCES = (
    ("Newfoundland and Labrador", "Terre-Neuve-et-Labrador"),
    ("Prince Edward Island", "Île-du-Prince-Édouard"),
    ("Nova Scotia", "Nouvelle-Écosse"),
    ("New Brunswick", "Nouveau-Brunswick"),
    ("Quebec", "Québec"),
    ("Ontario", "Ontario"),
    ("Manitoba", "Manitoba"),
    ("Saskatchewan", "Saskatchewan"),
    ("Alberta", "Alberta"),
    ("British Columbia", "Colombie-Britannique"),
)

# The survey names the cmhc package uses, and the portal's.
_CMHC_SURVEYS = {
    "rms": "Primary Rental Market",
    "srms": "Secondary Rental Market",
    "scss": "New Housing Construction",
    "seniors": "Seniors' Rental Housing",
}

_TRANSFORMS = ("transform", "frequency", "aggregation", "window", "index_base")


def _fold(value: Any) -> str:
    """Lower case without accents, to compare names."""
    plain = unicodedata.normalize("NFKD", str(value))
    return "".join(c for c in plain if not unicodedata.combining(c)).casefold().strip()


_PROVINCE_NAMES = {_fold(name) for pair in _PROVINCES for name in pair}


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list | tuple | set | pl.Series):
        return list(value)
    return [value]


def _period(value: str | int | dt.date | None) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, dt.date) else str(value)


def _day(period: str, last: bool) -> str:
    """A year, quarter or month written out as its first or last day."""
    if re.fullmatch(r"\d{4}", period):
        return period + ("-12-31" if last else "-01-01")
    if quarter := re.fullmatch(r"(\d{4})-Q([1-4])", period):
        period = f"{quarter[1]}-{3 * int(quarter[2]) - (0 if last else 2):02d}"
    if not re.fullmatch(r"\d{4}-\d{2}", period):
        return period
    year, month = int(period[:4]), int(period[5:])
    day = calendar.monthrange(year, month)[1] if last else 1
    return f"{period}-{day:02d}"


def _quarter(day: str) -> str:
    """The quarter that holds a day, as "2026-Q1"."""
    return f"{day[:4]}-Q{(int(day[5:7]) + 2) // 3}"


def _with_dates(data: pl.DataFrame) -> pl.DataFrame:
    """ref_date as dates, when every value reads as one."""
    if "ref_date" in data.columns and data["ref_date"].dtype == pl.String:
        dates = data["ref_date"].str.slice(0, 10).str.to_date("%Y-%m-%d", strict=False)
        if dates.null_count() == data["ref_date"].null_count():
            data = data.with_columns(dates.alias("ref_date"))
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


def _column(name: str, columns: list[str]) -> str:
    """The column a name means: itself, geo, or its first words."""
    if name in columns:
        return name
    key = clean_name(name)
    aliases = {
        "geo": ("geography", "geo_name", "geographie"),
        "ref_period": ("ref_date",),
        "date": ("ref_date",),
    }
    wanted = (key, *aliases.get(key, ()))
    for candidate in wanted:
        for column in columns:
            if clean_name(column) == candidate:
                return column
    started = [c for c in columns if clean_name(c).startswith(key + "_")]
    if len(started) == 1:
        return started[0]
    raise MapleStatsError(f'No column "{name}". The result has: {", ".join(columns)}.')


def _unknown(what: str, missing: list[str], known: list[Any]) -> MapleStatsError:
    names = [str(v) for v in known]
    close = [
        match
        for value in missing
        for match in difflib.get_close_matches(value, names, n=3, cutoff=0.6)
    ]
    hint = close or names[:8]
    return MapleStatsError(
        f"No {what} called {', '.join(map(repr, missing))}. "
        f"{'Close' if close else 'It has'}: {', '.join(map(repr, hint))}."
    )


def _spelling(text: Any) -> str:
    """A name with case, accents and punctuation set aside, as the server compares."""
    return " ".join(re.sub(r"[^0-9a-z]+", " ", _fold(text)).split())


def _pick(asked: str, choices: list[str], what: str) -> str:
    """The one of `choices` that `asked` means: the same name, or the only one that
    starts with it ("Starts" is the actual count, not the annual rate)."""
    wanted = _spelling(asked)
    spelled = [_spelling(c) for c in choices]
    hit = [i for i, s in enumerate(spelled) if s == wanted]
    hit = hit or [i for i, s in enumerate(spelled) if s.startswith(wanted)]
    actual = [i for i in hit if spelled[i].endswith(" actual")]
    if len(hit) > 1 and len(actual) == 1:
        hit = actual
    found = list(dict.fromkeys(choices[i] for i in hit))
    if len(found) != 1:
        listed = ", ".join(f'"{c}"' for c in dict.fromkeys(choices))
        raise MapleStatsError(f'{what} = "{asked}" is not one of: {listed}.')
    return found[0]


# Reading a polars expression -----------------------------------------------------


def _node(expr: pl.Expr) -> dict[str, Any]:
    found = json.loads(expr.meta.serialize(format="json"))
    return found if isinstance(found, dict) else {}


def _split_and(expr: pl.Expr) -> list[pl.Expr]:
    """`a & b` as two conditions, so each can go where it can be done."""
    if _node(expr).get("BinaryExpr", {}).get("op") in ("And", "LogicalAnd"):
        return [part for side in expr.meta.pop()[::-1] for part in _split_and(side)]
    return [expr]


def _equality(expr: pl.Expr) -> tuple[str, list[str], bool] | None:
    """(column, strings, keeps) of `col == x`, `col != x` or `col.is_in([...])`."""
    node = _node(expr)
    op = node.get("BinaryExpr", {}).get("op")
    function = node.get("Function", {}).get("function", {})
    boolean = function.get("Boolean") if isinstance(function, dict) else None
    is_in = isinstance(boolean, dict) and "IsIn" in boolean
    if op not in ("Eq", "NotEq", "EqValidity", "NotEqValidity") and not is_in:
        return None
    sides = expr.meta.pop()
    columns = [side for side in sides if side.meta.root_names()]
    literals = [side for side in sides if not side.meta.root_names()]
    if len(columns) != 1 or len(literals) != 1:
        return None
    values = pl.select(literals[0]).to_series()
    if isinstance(values.dtype, pl.List | pl.Array):
        values = values.explode()
    if values.dtype != pl.String:
        return None
    keeps = is_in or str(op).startswith("Eq")
    return columns[0].meta.root_names()[0], values.drop_nulls().to_list(), keeps


def _compared(expr: pl.Expr) -> list[tuple[str, list[str]]]:
    """Every string the expression compares a column with, negated or not."""
    if found := _equality(expr):
        return [(found[0], found[1])]
    if not expr.meta.root_names():
        return []
    return [pair for side in expr.meta.pop() for pair in _compared(side)]


# Steps -----------------------------------------------------------------------------


@dataclass(frozen=True)
class _Where:
    """One condition of filter(): a name and value, or a polars expression."""

    name: str | None = None
    value: Any = None
    expr: pl.Expr | None = None

    @property
    def roots(self) -> list[str]:
        if self.expr is None:
            return [str(self.name)]
        return list(dict.fromkeys(self.expr.meta.root_names()))

    def __str__(self) -> str:
        if self.expr is None:
            return f"filter {self.name} = {self.value!r}"
        return f"filter {self.expr}"


@dataclass(frozen=True)
class _Tail:
    n: int

    def __str__(self) -> str:
        return f"tail {self.n}"


@dataclass(frozen=True)
class _Span:
    start: str | None
    end: str | None

    def __str__(self) -> str:
        return f"between {self.start} and {self.end}"


_Step = _Where | _Tail | _Span


class Query:
    """A request that has not been sent. See ms.table, ms.series and ms.query."""

    _tool = ""
    _can_tail = True
    _can_span = True
    # Whether tail() is asked of the server as a latest-n.
    _sends_tail = True

    def __init__(
        self, arguments: dict[str, Any], client: Client, lang: str = "en"
    ) -> None:
        if lang == "fr":
            arguments["lang"] = "fr"
        self._arguments = arguments
        self._client = client
        self._lang = lang
        self._steps: list[_Step] = []
        self._reset()

    def _reset(self) -> None:
        self._cache: Result | None = None
        self._failed: str | None = None
        # The requests a script would repeat, and the steps it would not do.
        self._requests: list[tuple[str, dict[str, Any]]] = []
        self._unapplied: list[str] = []

    def _with(self, *steps: _Step) -> Self:
        query = copy.copy(self)
        query._steps = [*self._steps, *steps]
        query._reset()
        return query

    # The grammar ---------------------------------------------------------------

    def filter(self, *predicates: pl.Expr, **named: Any) -> Self:
        """Narrow the query. Steps apply in the order written.

        `name=value` picks a table dimension, a source's filter or a column:
        `geo="Canada"`, a list for several, "all" for every member,
        `geo="provinces"` for the ten provinces, or a function of the name.
        Polars expressions work too (`pl.col("gender") == "Women+"`): one on a
        table dimension picks its members, like the keyword. A member that does
        not exist is an error, also in `!=` and `~is_in`.
        """
        added = [_Where(expr=part) for p in predicates for part in _split_and(p)]
        added += [_Where(name, value) for name, value in named.items()]
        return self._with(*added)

    def tail(self, n: int) -> Self:
        """Keep the n latest periods of each series (polars' tail, by period)."""
        if not self._can_tail:
            raise MapleStatsError(f"tail() does not apply to {self._tool}.")
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise MapleStatsError("tail() takes one positive whole number.")
        return self._with(_Tail(n))

    def between(
        self,
        start: str | int | dt.date | None = None,
        end: str | int | dt.date | None = None,
    ) -> Self:
        """Keep the periods from start to end, both included.

        "2024", "2024-Q1", "2024-03" or a date; leave one out for an open range.
        """
        if not self._can_span:
            raise MapleStatsError(f"between() does not apply to {self._tool}.")
        return self._with(_Span(_period(start), _period(end)))

    # Running -------------------------------------------------------------------

    def collect(self) -> pl.DataFrame:
        """Run the query (once) and return its rows."""
        return self.result.data

    @property
    def result(self) -> Result:
        """The rows with citation, provenance and the raw answer."""
        if self._cache is None:
            self._requests, self._unapplied = [], []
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

        language is "python", "r", "stata", "julia", "sas", "spss", "matlab" or
        "excel"; not every
        source has every one. Steps done on your machine are listed at its top.
        """
        self.result  # noqa: B018 - the requests made are what the script repeats
        if len(self._requests) != 1:
            raise MapleStatsError(
                "This query took several requests; narrow each filter to one "
                "value to get its script."
            )
        tool, arguments = self._requests[0]
        written = self._client.reproduce_code(tool, arguments, language, lang)
        scripts = written.get("scripts") or []
        if not scripts:
            notes = " ".join(map(str, written.get("notes") or []))
            raise MapleStatsError(f"No {language} script for {tool}. {notes}")
        script = scripts[0]["code"]
        if self._unapplied:
            mark = {
                "stata": "*",
                "julia": "#",
                "sas": "*",
                "spss": "*",
                "matlab": "%",
                "excel": "//",
            }
            note = "; ".join(self._unapplied)
            script = (
                f"{mark.get(language, '#')} Not in this script, apply after it: "
                f"{note}\n{script}"
            )
        return script

    # Used as a DataFrame -------------------------------------------------------

    def __len__(self) -> int:
        return self.collect().height

    def __bool__(self) -> bool:
        return True

    def __getitem__(self, key: Any) -> Any:
        return self.collect()[key]

    def __iter__(self) -> Any:
        return iter(self.collect())

    def __getattr__(self, name: str) -> Any:
        """Any other DataFrame method or attribute runs the query and uses it."""
        if not name.startswith("_") and hasattr(pl.DataFrame, name):
            return getattr(self.collect(), name)
        raise AttributeError(
            f"A maplestats query has no attribute {name!r}; .collect() gives its "
            "polars DataFrame."
        )

    # Display -------------------------------------------------------------------

    def _shown(self) -> Result | None:
        """The result for display. A failed query is not sent again to show it."""
        if self._cache is None and self._failed is None:
            try:
                return self.result
            except Exception as error:  # noqa: BLE001 - shown, not raised
                self._failed = f"{type(error).__name__}: {error}"
        return self._cache

    def __repr__(self) -> str:
        """The query, then its data: showing a query runs it, once."""
        lines = [f"<maplestats query: {self._tool}>"]
        lines += [f"  {k} = {v!r}" for k, v in self._arguments.items()]
        lines += [f"  {step}" for step in self._steps]
        result = self._shown()
        if result is None:
            lines.append(str(self._failed))
        else:
            lines.append(repr(result.data))
            lines += result.citation
        return "\n".join(lines)

    def _repr_html_(self) -> str:
        """The same in a notebook: the data table and its source lines."""
        result = self._shown()
        if result is None:
            return f"<pre>{html.escape(repr(self))}</pre>"
        cited = "".join(f"<p>{html.escape(line)}</p>" for line in result.citation)
        return result.data._repr_html_() + cited

    # Planning and applying the steps -------------------------------------------

    def _plan(
        self, server: Callable[[_Where], bool]
    ) -> tuple[list[_Step], int | None, str | None, str | None]:
        """The steps left to run here, and the latest-n or span to ask for.

        `server` takes a condition into the request and says so. A latest-n or a
        span is asked of the server only when no step before it could change
        which rows it keeps.
        """
        local = [s for s in self._steps if not (isinstance(s, _Where) and server(s))]
        first = next((i for i, s in enumerate(local) if isinstance(s, _Tail)), None)
        before = local[:first] if first is not None else local
        blocked = any(
            isinstance(s, _Span)
            or not s.roots
            or {clean_name(r) for r in s.roots} & _ROW_LEVEL
            for s in before
            if not isinstance(s, _Tail)
        )
        tail = local[first] if first is not None else None
        # The Bank of Canada's `recent` counts published observations, before
        # they are combined: with `frequency` the periods are cut here.
        combined = self._tool == "boc_get_observations"
        combined = combined and "frequency" in self._arguments
        pushed = isinstance(tail, _Tail) and not blocked and not combined
        pushed = pushed and self._sends_tail
        latest = tail.n if isinstance(tail, _Tail) and pushed else None
        spans = [] if latest else [s for s in before if isinstance(s, _Span)]
        start = max((_day(s.start, False) for s in spans if s.start), default=None)
        end = min((_day(s.end, True) for s in spans if s.end), default=None)
        self._unapplied = [
            str(s)
            for s in local
            if not (s in spans and self._sends_span(s)) and not (latest and s is tail)
        ]
        return local, latest, start, end

    def _sends_span(self, span: _Span) -> bool:
        """Whether the request holds exactly this between()."""
        return True

    def _keys(self, data: pl.DataFrame) -> list[str]:
        """The columns that tell one series from another."""
        return []

    def _checked(self, column: str) -> bool:
        """Whether a value this column does not have is a mistake."""
        return True

    def _apply(self, data: pl.DataFrame, steps: list[_Step]) -> pl.DataFrame:
        fetched = data
        for step in steps:
            if not data.width:
                break
            if isinstance(step, _Tail):
                rank = pl.col("ref_date").rank("dense", descending=True)
                if keys := self._keys(data):
                    rank = rank.over(keys)
                data = data.filter(rank <= step.n)
            elif isinstance(step, _Span):
                # OSFI's fiscal quarters are text ("2026-Q1"), not dates.
                bound = dt.date.fromisoformat
                if data["ref_date"].dtype == pl.String:
                    bound = _quarter
                if step.start:
                    start = bound(_day(step.start, False))
                    data = data.filter(pl.col("ref_date") >= start)
                if step.end:
                    end = bound(_day(step.end, True))
                    data = data.filter(pl.col("ref_date") <= end)
            elif step.expr is None:
                data = self._match_column(data, fetched, str(step.name), step.value)
            else:
                data = self._evaluate(data, fetched, step.expr)
        return data

    def _evaluate(
        self, data: pl.DataFrame, fetched: pl.DataFrame, expr: pl.Expr
    ) -> pl.DataFrame:
        """An expression, its column names read as filter(name=) reads them."""
        aliases = {
            root: _column(root, data.columns)
            for root in expr.meta.root_names()
            if root not in data.columns
        }
        for root, values in _compared(expr):
            column = aliases.get(root, root)
            if not (self._checked(column) and fetched[column].dtype == pl.String):
                continue
            known = fetched[column].drop_nulls().unique(maintain_order=True).to_list()
            if (missing := [v for v in values if v not in known]) and fetched.height:
                raise _unknown(f'"{column}"', missing, known)
        named = data.with_columns(pl.col(c).alias(r) for r, c in aliases.items())
        return named.filter(expr).drop(list(aliases))

    def _match_column(
        self, data: pl.DataFrame, fetched: pl.DataFrame, name: str, wanted: Any
    ) -> pl.DataFrame:
        """Rows whose column passes; a value that matches nothing is an error."""
        column = _column(name, data.columns)
        found = fetched[column].drop_nulls().unique(maintain_order=True).to_list()
        folded = [_fold(v) for v in found]
        if callable(wanted):
            keep = [v for v in found if wanted(v)]
        elif wanted == "all" and "all" not in folded:
            return data
        elif wanted == "provinces" and "provinces" not in folded:
            keep = [v for v in found if _fold(v) in _PROVINCE_NAMES]
        else:
            asked = [_fold(v) for v in _as_list(wanted)]
            keep = [v for v in found if _fold(v) in asked]
            missing = [str(v) for v in _as_list(wanted) if _fold(v) not in folded]
            if missing and fetched.height:
                raise _unknown(f'"{column}"', missing, found)
        return data.filter(
            pl.col(column).is_in(pl.Series(keep, strict=False).implode())
        )

    def _finish(self, data: pl.DataFrame, raws: list[Any]) -> Result:
        """The frame with the source of every request."""
        cited = list(dict.fromkeys(line for raw in raws for line in citations(raw)))
        about = dict(provenance(raws[0]))
        if len(raws) > 1:
            about.pop("limits", None)
        tool, arguments = self._requests[0]
        return Result(
            data=data,
            citation=cited,
            provenance=about,
            left_out={},
            tool=tool,
            arguments=arguments,
            raw=raws[0] if len(raws) == 1 else raws,
        )

    # Requests ------------------------------------------------------------------

    def _pages(
        self,
        tool: str,
        arguments: dict[str, Any],
        rows_of: Callable[[Any], list[dict[str, Any]]],
        older: Callable[[dict[str, Any], str], tuple[str, dict[str, Any]]],
        latest: int | None,
    ) -> tuple[list[dict[str, Any]], list[Any]]:
        """One request, then older pages until whole or `latest` periods are in."""
        rows: list[dict[str, Any]] = []
        raws: list[Any] = []
        advice = "Narrow it with tail() or between()."
        for _ in range(MAX_PAGES):
            try:
                raw = self._client.call_tool(tool, **arguments)
            except MapleStatsError as error:
                # Paged past the first period of the series.
                if raws and re.search("no observation|latest_n must be", str(error)):
                    return rows, raws
                raise
            raws.append(raw)
            page = rows_of(raw)
            rows = page + rows
            trimmed = _TRIMMED.search(str(provenance(raw).get("limits") or ""))
            if not trimmed:
                _refuse_cut(tool, raw, advice)
                return rows, raws
            if latest and len({r["ref_date"] for r in rows}) >= latest:
                return rows, raws
            if not page or set(_TRANSFORMS) & set(arguments):
                _refuse_cut(tool, raw, advice)
            before = dt.date.fromisoformat(str(min(r["ref_date"] for r in page))[:10])
            day = (before - dt.timedelta(days=1)).isoformat()
            tool, arguments = older(arguments, day)
        raise MapleStatsError(f"{tool} needs more than {MAX_PAGES} requests. {advice}")

    def _run(self) -> Result:
        raise NotImplementedError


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


# The statuses that say nothing of a value, in both languages.
_PLAIN = {"", "normal", "normale", "none", "aucun"}


def _series_rows(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Tidy rows: the period, one column per dimension, the value and its codes."""
    payload = resolve_shared_notes(raw)
    rows: list[dict[str, Any]] = []
    for series in payload.get("series") or [payload]:
        series = with_computed_values(series)
        context = series.get("context") or {}
        dimensions = {
            clean_name(m["dimension"]): m["member"]
            for m in context.get("members") or []
        }
        for point in series.get("observations") or []:
            # A value withheld for confidentiality (x) has the status "normal": the
            # reason is its security level.
            status = point.get("status")
            if point.get("security_level_code") and _fold(status or "") in _PLAIN:
                status = point.get("security_level") or "suppressed"
            row = {"ref_date": point.get("ref_period") or point.get("ref_date")}
            row |= dimensions
            row["value"] = point.get("value")
            computed = point.get("transformed") or {}
            if "value" in computed:
                row["transformed_value"] = computed["value"]
            row |= {
                "unit": context.get("unit"),
                "scale": context.get("scale"),
                "scale_multiplier": point.get("scale_multiplier"),
                "status": status,
                "symbol": point.get("symbol"),
                "vector_id": series.get("vector_id"),
                "coordinate": series.get("coordinate"),
                "series_title": context.get("series_title"),
                "decimals": point.get("decimals"),
                "release_time": point.get("release_time"),
            }
            rows.append(row)
    if failed := payload.get("failed"):
        warnings.warn(f"Series not returned: {failed}", stacklevel=2)
    return rows


def _missing_members(message: str, table: Any, given: dict[str, Any]) -> str | None:
    """The server's list of unnamed dimensions, with a call to paste."""
    found = re.search(r"needs one member named for: (.*?)\. Fix:", message, re.DOTALL)
    if not found:
        return None
    lines, call = [], {clean_name(k): v for k, v in given.items()}
    for part in found[1].split(" | "):
        name, _, listed = part.partition(': "')
        members = re.findall(r'"([^"]*)"', '"' + listed)
        total = re.search(r"\((\d[\d,]*) members", listed)
        more = f" ({total[1]} in all)" if total else ""
        lines.append(f"  {clean_name(name)}: {', '.join(map(repr, members[:4]))}{more}")
        call[clean_name(name)] = members[0] if members else "..."
    pasted = ", ".join(
        f"{k}={v!r}" if k.isidentifier() else f"**{{{k!r}: {v!r}}}"
        for k, v in call.items()
    )
    return (
        f"Table {table} needs a member for {len(lines)} more dimension(s):\n"
        + "\n".join(lines)
        + f'\nFor example:\n  ms.table("{table}").filter({pasted})'
    )


class TableQuery(Query):
    """A Statistics Canada table: one row per series and period."""

    _tool = "wds_get_data_from_cube_coord"

    def _keys(self, data: pl.DataFrame) -> list[str]:
        return [c for c in ("vector_id", "coordinate") if c in data.columns]

    def _checked(self, column: str) -> bool:
        return column not in _TABLE_COLUMNS

    def _dimensions(self) -> list[dict[str, Any]]:
        """The table's dimensions with every member's name and id."""
        found: dict[str, dict[str, Any]] = {}
        offset = 0
        while True:
            raw = self._client.call_tool(
                "wds_get_cube_metadata",
                product_id=self._arguments["product_id"],
                member_limit=2000,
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
                    (m[f"member_name_{self._lang}"], m.get("member_id"))
                    for m in dimension["members"]
                ]
                more |= dimension["member_count"] > offset + 2000
            if not more:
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
        if key in _TABLE_COLUMNS:
            return None
        start = "geo" if key == "geo" else key + "_"
        unique = list(
            {d["en"]: d for d, full in names if full.startswith(start)}.values()
        )
        if len(unique) > 1:
            listed = ", ".join(d[self._lang] for d in unique)
            raise MapleStatsError(f'"{name}" could be {listed}: name one in full.')
        if unique:
            return unique[0]
        listed = ", ".join(d[self._lang] for d in dimensions)
        raise MapleStatsError(
            f'The table has no dimension or column "{name}". '
            f"Its dimensions are: {listed}."
        )

    def _pick(self, where: _Where, label: str, names: list[str]) -> list[str]:
        """The members a condition on one dimension keeps."""
        what = f'member of "{label}"'
        if where.expr is not None:
            for _, values in _compared(where.expr):
                if missing := [v for v in values if v not in names]:
                    raise _unknown(what, missing, names)
            table = pl.DataFrame({root: names for root in where.roots})
            return table.filter(where.expr)[where.roots[0]].to_list()
        value = where.value
        folded = {_fold(n): n for n in names}
        if callable(value):
            return [n for n in names if value(n)]
        if value == "all" and "all" not in folded:
            return names
        if value == "provinces" and "provinces" not in folded:
            return [n for n in names if _fold(n) in _PROVINCE_NAMES]
        asked = [str(v) for v in _as_list(value)]
        if missing := [v for v in asked if _fold(v) not in folded]:
            raise _unknown(what, missing, names)
        return [folded[_fold(v)] for v in asked]

    def _members(
        self,
    ) -> tuple[dict[str, list[Any]], list[_Step], int | None, str | None, str | None]:
        """The members to ask for, the steps left, the latest-n and the span."""
        conditions = [s for s in self._steps if isinstance(s, _Where)]
        roots = [clean_name(r) for s in conditions for r in s.roots]
        dimensions = (
            self._dimensions() if any(r not in _TABLE_COLUMNS for r in roots) else []
        )
        chosen: dict[str, list[str]] = {}
        needed: dict[str, list[str]] = {}
        labelled = {d[self._lang] or d["en"]: d for d in dimensions}

        def server(where: _Where) -> bool:
            if not dimensions:
                return False
            found = {r: self._find_dimension(r, dimensions) for r in where.roots}
            hit = {d[self._lang] or d["en"]: d for d in found.values() if d}
            if len(hit) == 1 and all(found.values()):
                label, dimension = next(iter(hit.items()))
                names = [name for name, _ in dimension["members"]]
                keep = self._pick(where, label, names)
                before = chosen.get(label, keep)
                chosen[label] = [n for n in dict.fromkeys(before) if n in keep]
                if not chosen[label]:
                    raise MapleStatsError(f'No member of "{label}" passes: {where}.')
                return True
            # Across dimensions: all their members are asked for, filtered here.
            for label, dimension in hit.items():
                needed[label] = [name for name, _ in dimension["members"]]
            if where.expr is not None:
                for root, values in _compared(where.expr):
                    if dimension := found.get(root):
                        names = [name for name, _ in dimension["members"]]
                        if missing := [v for v in values if v not in names]:
                            raise _unknown(f'member of "{root}"', missing, names)
            return False

        local, latest, start, end = self._plan(server)
        for label, names in needed.items():
            chosen.setdefault(label, list(dict.fromkeys(names)))
        wanted = math.prod(len(v) for v in chosen.values())
        if wanted > MAX_SERIES:
            product = self._arguments["product_id"]
            raise MapleStatsError(
                f"That is {wanted} series, more than the {MAX_SERIES} a query "
                f"fetches. Narrow the filter, or use ms.download({product!r})."
            )
        # A name several members share is sent as their ids.
        members: dict[str, list[Any]] = {}
        for label, names in chosen.items():
            every = labelled[label]["members"]
            members[label] = []
            for name in names:
                ids = [str(i) for n, i in every if n == name]
                members[label] += ids if len(ids) > 1 else [name]
        return members, local, latest, start, end

    def _run(self) -> Result:
        members, local, latest, start, end = self._members()
        arguments = dict(self._arguments)
        if latest:
            arguments["latest_n"] = latest
        else:
            arguments["start_period"] = start or FIRST_DAY
            if end:
                arguments["end_period"] = end

        def call(picked: dict[str, list[Any]]) -> dict[str, Any]:
            # An empty `members` makes the server list the dimensions it needs.
            one = {k: v[0] if len(v) == 1 else v for k, v in picked.items()}
            return arguments | {"members": one}

        def older(sent: dict[str, Any], day: str) -> tuple[str, dict[str, Any]]:
            sent = {k: v for k, v in sent.items() if k != "latest_n"}
            sent.setdefault("start_period", FIRST_DAY)
            return self._tool, sent | {"end_period": day}

        def fetch(picked: dict[str, list[Any]]) -> tuple[list[Any], list[Any]]:
            return self._pages(self._tool, call(picked), _series_rows, older, latest)

        self._requests.append((self._tool, call(members)))
        try:
            if math.prod(len(v) for v in members.values()) == 1:
                rows, raws = fetch(members)
            else:
                # All series in one request; one at a time only when trimmed.
                raw = self._client.call_tool(self._tool, **call(members))
                if _TRIMMED.search(str(provenance(raw).get("limits") or "")):
                    rows, raws = [], []
                    for combination in itertools.product(*members.values()):
                        one = {
                            k: [v] for k, v in zip(members, combination, strict=True)
                        }
                        more, seen = fetch(one)
                        rows, raws = rows + more, raws + seen
                else:
                    _refuse_cut(self._tool, raw, "Name fewer members.")
                    rows, raws = _series_rows(raw), [raw]
        except MapleStatsError as error:
            table = self._arguments["product_id"]
            if said := _missing_members(str(error), table, call(members)["members"]):
                raise MapleStatsError(said) from None
            raise
        return self._finish(self._apply(_frame(rows), local), raws)


class VectorQuery(TableQuery):
    """Statistics Canada series by vector number."""

    _tool = "wds_get_data_from_vectors"

    def _keys(self, data: pl.DataFrame) -> list[str]:
        return ["vector_id"]

    def _run(self) -> Result:
        local, latest, start, end = self._plan(lambda where: False)
        ids = self._arguments["vector_ids"]
        by_range = "wds_get_data_by_reference_period_range"

        def call(some: list[int]) -> tuple[str, dict[str, Any]]:
            arguments = dict(self._arguments, vector_ids=some)
            if latest:
                return self._tool, arguments | {"latest_n": latest}
            # This tool wants both ends.
            return by_range, arguments | {
                "start_ref_period": start or FIRST_DAY,
                "end_ref_period": end or LAST_DAY,
            }

        def older(sent: dict[str, Any], day: str) -> tuple[str, dict[str, Any]]:
            sent = {k: v for k, v in sent.items() if k != "latest_n"}
            sent.setdefault("start_ref_period", FIRST_DAY)
            return by_range, sent | {"end_ref_period": day}

        def fetch(some: list[int]) -> tuple[list[Any], list[Any]]:
            return self._pages(*call(some), _series_rows, older, latest)

        self._requests.append(call(ids))
        if len(ids) == 1:
            rows, raws = fetch(ids)
        else:
            tool, arguments = call(ids)
            raw = self._client.call_tool(tool, **arguments)
            if _TRIMMED.search(str(provenance(raw).get("limits") or "")):
                rows, raws = [], []
                for one in ids:
                    more, seen = fetch([one])
                    rows, raws = rows + more, raws + seen
            else:
                _refuse_cut(tool, raw, "Ask for fewer series.")
                rows, raws = _series_rows(raw), [raw]
        data = _frame(rows)
        if data.height:
            data = data.sort("vector_id", "ref_date", maintain_order=True)
        return self._finish(self._apply(data, local), raws)


def _boc_rows(raw: Any) -> list[dict[str, Any]]:
    payload = with_computed_values(resolve_shared_notes(raw))
    about = payload.get("series") or {}
    rows = []
    for point in payload.get("observations") or []:
        values = point.get("values") or {}
        computed = point.get("transformed") or {}
        for name in dict.fromkeys([*values, *computed]):
            row = {"ref_date": point.get("ref_date"), "series": name}
            row["value"] = values.get(name)
            if computed:
                row["transformed_value"] = computed.get(name)
            row["label"] = (about.get(name) or {}).get("label")
            row["unit"] = (about.get(name) or {}).get("unit")
            rows.append(row)
    return rows


class SeriesQuery(Query):
    """Bank of Canada series: one row per series and date."""

    _tool = "boc_get_observations"

    def _keys(self, data: pl.DataFrame) -> list[str]:
        return ["series"]

    def _run(self) -> Result:
        local, latest, start, end = self._plan(lambda where: False)
        names = self._arguments["series_names"]

        def call(some: list[str]) -> dict[str, Any]:
            arguments = dict(self._arguments, series_names=some)
            if latest:
                return arguments | {"recent": latest}
            arguments["start_date"] = start or FIRST_DAY
            return arguments | ({"end_date": end} if end else {})

        def older(sent: dict[str, Any], day: str) -> tuple[str, dict[str, Any]]:
            sent = {k: v for k, v in sent.items() if k != "recent"}
            sent.setdefault("start_date", FIRST_DAY)
            return self._tool, sent | {"end_date": day}

        def fetch(some: list[str]) -> tuple[list[Any], list[Any]]:
            return self._pages(self._tool, call(some), _boc_rows, older, latest)

        self._requests.append((self._tool, call(names)))
        if len(names) == 1:
            rows, raws = fetch(names)
        else:
            raw = self._client.call_tool(self._tool, **call(names))
            if _TRIMMED.search(str(provenance(raw).get("limits") or "")):
                rows, raws = [], []
                for one in names:
                    more, seen = fetch([one])
                    rows, raws = rows + more, raws + seen
            else:
                _refuse_cut(self._tool, raw, "Ask for fewer series.")
                rows, raws = _boc_rows(raw), [raw]
        data = _frame(rows)
        if data.height:
            data = data.sort("series", "ref_date", maintain_order=True)
        return self._finish(self._apply(data, local), raws)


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
        self._requests.append((self._tool, dict(self._arguments)))
        local = self._plan(lambda where: False)[0]
        result = self._client.get_data(self._tool, **self._arguments)
        advice = "Ask the tool for less, or for more rows."
        if local:
            _refuse_cut(self._tool, result.raw, advice)
        elif isinstance(result.raw, dict):
            limits = str(provenance(result.raw).get("limits") or "")
            if _TRIMMED.search(limits):
                _refuse_cut(self._tool, result.raw, advice)
        data = result.data
        if "ref_period" in data.columns and "ref_date" not in data.columns:
            data = data.rename({"ref_period": "ref_date"})
        result.data = self._apply(data, local)
        return result


class CmhcQuery(Query):
    """A CMHC Housing Market Information Portal table, one row per cell."""

    _tool = "cmhc_get_table_data"
    _sends_tail = False

    def _sends_span(self, span: _Span) -> bool:
        return False

    # Filters the server applies itself.
    _SERVER = ("dwelling_type", "dwelling_type_desc_en", "season")
    _PLACES = ("geo", "geography", "province", "metro", "cma")

    def __init__(
        self, arguments: dict[str, Any], client: Client, lang: str = "en"
    ) -> None:
        super().__init__(arguments, client, lang)
        over = _spelling(arguments["breakdown"])
        self._history = "historical time periods".startswith(over)
        self._series = self._history or over == "series chronologiques"
        self._can_tail = self._can_span = self._series
        # Known once the table's options are read.
        self._by = ""
        self._over = "ref_date"

    def _keys(self, data: pl.DataFrame) -> list[str]:
        keys = ("geography", "dwelling_type", self._by)
        return [c for c in keys if c in data.columns]

    def _geography(self, kind: str, name: str) -> dict[str, str]:
        """The server's geography for a name; `geo` must be one kind only."""
        if kind in ("geo", "geography") and _fold(name) == "canada":
            return {"geography_type": "Country", "geography_id": "1"}
        if kind == "province":
            return {"geography_type": "Province", "geography_id": name}
        if kind in ("geo", "geography"):
            raw = self._ask("cmhc_list_provinces")
            province = [p for p in raw["provinces"] if _fold(p["name"]) == _fold(name)]
            if province:
                # The geography argument means the province, as in R and Julia.
                areas = (
                    self._ask("cmhc_list_metropolitan_areas", name=name)["areas"]
                    if kind == "geo"
                    else []
                )
                if any(_fold(a["name"]) == _fold(name) for a in areas):
                    raise MapleStatsError(
                        f'"{name}" is a province and a city: use province= or metro=.'
                    )
                return {
                    "geography_type": "Province",
                    "geography_id": province[0]["id"],
                }
        return {"geography_type": "MetropolitanMajorArea", "geography_id": name}

    def _ask(self, tool: str, **arguments: Any) -> Any:
        if self._lang == "fr":
            arguments["lang"] = "fr"
        return self._client.call_tool(tool, **arguments)

    def _table(self, place: dict[str, str]) -> dict[str, Any]:
        """The arguments of cmhc_get_table_data, found from the names given."""
        asked = self._arguments
        categories = self._ask("cmhc_list_categories", **place)["categories"]
        surveys = [c["category_level_1"] for c in categories]
        series, survey = str(asked["series"]), asked.get("survey")
        # The id of a ms.search() row is "survey/series". A series name may hold a
        # slash itself, so only a survey's name before the first one splits it.
        prefix, slash, rest = series.partition("/")
        if slash and _spelling(prefix) in map(_spelling, surveys):
            survey, series = survey or prefix, rest
        if survey is not None:
            wanted = _CMHC_SURVEYS.get(str(survey).lower(), str(survey))
            found = _pick(wanted, surveys, "survey")
            categories = [c for c in categories if c["category_level_1"] == found]
        names = [c["category_level_2"] for c in categories]
        chosen = _pick(series, names, "series")
        source = list(
            dict.fromkeys(
                c["category_level_1"]
                for c in categories
                if c["category_level_2"] == chosen
            )
        )
        if len(source) > 1:
            listed = ", ".join(f'"{s}"' for s in source)
            raise MapleStatsError(
                f'"{chosen}" is in several surveys; give survey: {listed}.'
            )
        category = {"category_level_1": source[0], "category_level_2": chosen}
        options = self._ask("cmhc_get_table_options", **category, **place)
        columns, rows = (
            {
                o["label"]: o
                for o in options["field_options"]
                if o.get("breakdown") == side
            }
            for side in ("column", "row")
        )
        # The time series row is found by its field, whatever the language calls it.
        series_rows = [n for n, o in rows.items() if o["row_field"] == "TIMESERIES"]
        if self._history and len(series_rows) == 1:
            over = series_rows[0]
        else:
            over = _pick(asked["breakdown"], list(rows), "breakdown")
        # Some tables have no column breakdown of their own: the row's field is it.
        if not columns and "dimension" not in asked:
            by, column_field = "Category", rows[over]["column_field"]
        else:
            by = asked.get("dimension") or next(iter(columns), "")
            by = _pick(by, list(columns), "dimension")
            column_field = columns[by]["column_field"]
        self._by = clean_name(by)
        self._over = "ref_date" if self._series else clean_name(over)
        arguments = category | {
            "column_field": column_field,
            "row_field": rows[over]["row_field"],
        }
        arguments |= {k: asked[k] for k in ("year", "month", "lang") if k in asked}
        return arguments

    def _run(self) -> Result:
        asked: dict[str, list[str]] = {}

        def server(where: _Where) -> bool:
            keys = [clean_name(r) for r in where.roots]
            if not set(keys) & {*self._PLACES, *self._SERVER}:
                return False
            if where.expr is None:
                if callable(where.value):
                    raise MapleStatsError(f"CMHC takes names for {keys[0]}.")
                values = [str(v) for v in _as_list(where.value)]
            else:
                found = _equality(where.expr)
                if len(keys) != 1 or not found or not found[2]:
                    raise MapleStatsError(
                        f"CMHC picks {' and '.join(keys)} by name: use "
                        "filter(name=...), == or is_in()."
                    )
                values = found[1]
            key = {"geography": "geo", "cma": "metro"}.get(keys[0], keys[0])
            if key in asked:
                kept = [v for v in asked[key] if _fold(v) in map(_fold, values)]
                if not kept:
                    raise MapleStatsError(f"No {key} passes both filters.")
                values = kept
            asked[key] = values
            return True

        local = self._plan(server)[0]
        filters: dict[str, str] = dict(self._arguments.get("filters") or {})
        places: list[tuple[str, str]] = []
        for key, values in asked.items():
            if key in self._SERVER:
                if len(values) != 1:
                    raise MapleStatsError(f"CMHC takes one value of {key} a query.")
                filters[key] = values[0]
            elif values == ["provinces"]:
                raw = self._client.call_tool("cmhc_list_provinces")
                places += [
                    ("province", p["id"])
                    for p in raw["provinces"]
                    if _fold(p["name"]) in _PROVINCE_NAMES
                ]
            else:
                places += [(key, v) for v in values]
        geography = str(self._arguments["geography"])
        if places and _fold(geography) != "canada":
            raise MapleStatsError("Give geography= or filter(geo=), not both.")
        if len(places) > MAX_PLACES:
            raise MapleStatsError(f"Ask for at most {MAX_PLACES} places.")
        where = [self._geography(*p) for p in places or [("geography", geography)]]
        arguments = self._table(where[0])
        if filters:
            arguments["filters"] = filters
        raws, rows = [], []
        for place in where:
            call = arguments | place
            self._requests.append((self._tool, call))
            raw = self._client.call_tool(self._tool, **call)
            _refuse_cut(self._tool, raw, "Ask for less.")
            raws.append(raw)
            for line in raw["rows"]:
                period = line["period"]
                for column, cell in line["values"].items():
                    row: dict[str, Any] = {self._over: period}
                    row["geography"] = raw.get("geography_name")
                    if raw.get("dwelling_type"):
                        row["dwelling_type"] = raw["dwelling_type"]
                    row[self._by] = column
                    row["value"] = cell.get("value")
                    row["quality"] = cell.get("flag")
                    rows.append(row)
        if self._series:
            rows = self._dated(rows, local)
        return self._finish(self._apply(_frame(rows), local), raws)

    def _dated(
        self, rows: list[dict[str, Any]], local: list[_Step]
    ) -> list[dict[str, Any]]:
        """The rows with ref_date as a day, or the periods as CMHC's text.

        A period in a form not known is never given a date: the column is then named
        after the breakdown, as in the R and Julia clients.
        """
        days = {row["ref_date"]: _cmhc_date(row["ref_date"]) for row in rows}
        unknown = [period for period, day in days.items() if day is None]
        if not unknown:
            return [row | {"ref_date": days[row["ref_date"]]} for row in rows]
        if any(isinstance(step, _Tail | _Span) for step in local):
            raise MapleStatsError(
                f'CMHC writes a period as "{unknown[0]}", which is not read as a '
                "date: collect() without tail() or between()."
            )
        name = clean_name(str(self._arguments["breakdown"]))
        return [
            {name if key == "ref_date" else key: value for key, value in row.items()}
            for row in rows
        ]


_ENGLISH_MONTHS = (
    "january february march april may june july august september october "
    "november december"
)
_FRENCH_MONTHS = (
    "janvier fevrier mars avril mai juin juillet aout septembre octobre "
    "novembre decembre"
)
_MONTHS = [
    *enumerate(_ENGLISH_MONTHS.split(), 1),
    *enumerate(_FRENCH_MONTHS.split(), 1),
]


def _cmhc_date(period: str) -> str | None:
    """The first day of a period as CMHC writes them, or None for any other text.

    Seen live on 2027-01-01: "2026 October", "Oct 2026", "2026/Q3" and "2009"; in
    French "2026 octobre", "oct. 2026" and "2026/T3".
    """
    text = _spelling(period)
    found = re.fullmatch(r"(\d{4})(?: ([a-z]\w+))?|([a-z]{3,}) (\d{4})", text)
    if not found:
        return None
    year, word = found[1] or found[4], found[2] or found[3]
    if word is None:
        return f"{year}-01-01"
    if quarter := re.fullmatch(r"[qt]([1-4])", word):
        return f"{year}-{3 * int(quarter[1]) - 2:02d}-01"
    months = {n for n, name in _MONTHS if len(word) > 2 and name.startswith(word)}
    return f"{year}-{months.pop():02d}-01" if len(months) == 1 else None


class AlbertaQuery(Query):
    """An Alberta Economic Dashboard table."""

    _tool = "ab_economic_get_data"
    _sends_tail = False

    def _keys(self, data: pl.DataFrame) -> list[str]:
        return [c for c in data.columns if c not in ("ref_date", "value")]

    def _run(self) -> Result:
        table = self._arguments["table"]
        columns: list[str] = []
        if any(isinstance(s, _Where) for s in self._steps):
            fields = self._client.call_tool("ab_economic_get_table_fields", table=table)
            columns = [column["name"] for column in fields["columns"]]
        choices: dict[str, list[str]] = {}

        def server(where: _Where) -> bool:
            names = {clean_name(c): c for c in columns}
            found = []
            for root in where.roots:
                key = {"geo": "geo_name", "ref_date": "date"}.get(
                    clean_name(root), clean_name(root)
                )
                if key not in names:
                    listed = ", ".join(columns)
                    raise MapleStatsError(f'No column "{root}". It has: {listed}.')
                found.append(names[key])
            if len(found) != 1 or found[0] in ("Date", "Value"):
                return False
            column = found[0]
            if where.expr is None:
                if callable(where.value) or where.value == "provinces":
                    return False
                if where.value == "all":
                    return True
                values = [str(v) for v in _as_list(where.value)]
            else:
                equal = _equality(where.expr)
                if not equal or not equal[2]:
                    return False
                values = equal[1]
            if column in choices:
                values = [v for v in choices[column] if v in values]
            if not values:
                raise MapleStatsError(f'No value of "{column}" passes: {where}.')
            choices[column] = values
            return True

        local, _, start, end = self._plan(server)
        arguments = dict(self._arguments, limit=2000)
        if start:
            arguments["start_date"] = start
        if end:
            arguments["end_date"] = end
        wanted = math.prod(len(v) for v in choices.values())
        if wanted > MAX_SERIES:
            raise MapleStatsError(f"That is {wanted} requests; narrow the filter.")
        raws, rows = [], []
        for combination in itertools.product(*choices.values()):
            call = dict(arguments)
            if choices:
                call["filters"] = dict(zip(choices, combination, strict=True))
            self._requests.append((self._tool, call))
            rows += self._whole(call, raws)
        data = _frame(
            [
                {
                    ("ref_date" if k == "Date" else clean_name(k)): v
                    for k, v in row.items()
                }
                for row in rows
            ]
        )
        if data.height:
            data = data.sort("ref_date", maintain_order=True)
        return self._finish(self._apply(data, local), raws)

    def _whole(self, call: dict[str, Any], raws: list[Any]) -> list[dict[str, Any]]:
        """Every row of one request, paged back by date when the dashboard cuts."""
        rows: list[dict[str, Any]] = []
        page_call = call
        for _ in range(MAX_PAGES):
            raw = self._client.call_tool(self._tool, **page_call)
            raws.append(raw)
            page = raw["rows"]
            if raw["total_rows"] <= raw["returned_count"]:
                if not rows and not page and "filters" in call:
                    # No rows at all, at any date, means a value that is not there.
                    probe: dict[str, Any] = {
                        k: call[k] for k in ("table", "filters")
                    } | {"limit": 1}
                    if not self._client.call_tool(self._tool, **probe)["total_rows"]:
                        raise MapleStatsError(
                            f"No rows for {call['filters']}: check the values with "
                            "ab_economic_get_table_fields."
                        )
                return page + rows
            # The oldest date of a cut page may be incomplete: read it again.
            oldest = min(row["Date"] for row in page)
            whole = [row for row in page if row["Date"] > oldest]
            if not whole:
                break
            rows = whole + rows
            page_call = call | {"end_date": str(oldest)[:10]}
        raise MapleStatsError(
            "This is more than the dashboard sends: filter to fewer series, or "
            "narrow with between()."
        )


class IsqQuery(Query):
    """A table of the Institut de la statistique du Québec, read whole."""

    _tool = "isq_get_table"
    _can_tail = False
    _can_span = False

    def __init__(
        self, arguments: dict[str, Any], client: Client, lang: str = "fr"
    ) -> None:
        super().__init__(arguments | {"lang": lang}, client, lang)

    def _run(self) -> Result:
        local = self._plan(lambda where: False)[0]
        raws, rows, offset = [], [], 0
        self._requests.append(
            (self._tool, dict(self._arguments, offset=0, max_rows=5000))
        )
        for _ in range(MAX_PAGES):
            call: dict[str, Any] = dict(self._arguments, offset=offset, max_rows=5000)
            raw = self._client.call_tool(self._tool, **call)
            raws.append(raw)
            found = raw.get("rows") or []
            # ISQ's signs (r revised, p provisional, F unreliable) stay with the row.
            flags = raw.get("flags") or []
            for row, signs in itertools.zip_longest(found, flags[: len(found)]):
                rows.append(row | {f"{k} flag": v for k, v in (signs or {}).items()})
            offset += raw.get("returned_count") or 0
            if not raw.get("returned_count") or offset >= raw.get("total_rows", 0):
                break
        else:
            raise MapleStatsError("This table is too long to read in one query.")
        if raws[0].get("kind") == "static":
            raise MapleStatsError(
                "This ISQ table is a fixed layout, not rows: use "
                'ms.get_data("isq_get_table", table=...) for its cells.'
            )
        return self._finish(self._apply(_frame(rows), local), raws[:1])


# OSFI, IRCC and CRTC ------------------------------------------------------------

# IRCC's columns that are not dimensions.
_IRCC_MEASURES = ("ref_date", "value", "cells", "suppressed_cells")


def _asked_values(where: _Where) -> list[str] | None:
    """The strings a condition keeps a column to, or None."""
    if where.expr is not None:
        found = _equality(where.expr)
        return found[1] if found and found[2] else None
    value = where.value
    if callable(value) or value in ("all", "provinces"):
        return None
    return [str(v) for v in _as_list(value)]


def _refuse_trimmed(tool: str, raw: dict[str, Any]) -> None:
    """A reply that left rows out is never passed on."""
    limits = str(provenance(raw).get("limits") or "")
    if _TRIMMED.search(limits):
        raise MapleStatsError(
            f"{tool} could not return all the rows asked for: {limits} "
            "Narrow the query with filter(), tail() or between()."
        )


def _years(
    start: str | None, end: str | None, names: tuple[str, str]
) -> dict[str, int]:
    bounds = zip(names, (start, end), strict=True)
    return {name: int(day[:4]) for name, day in bounds if day}


def _whole_years(span: _Span) -> bool:
    start = _day(span.start, False) if span.start else "-01-01"
    end = _day(span.end, True) if span.end else "-12-31"
    return start.endswith("-01-01") and end.endswith("-12-31")


def _refuse_partial(
    query: Query, data: pl.DataFrame, months: int, steps: list[_Step]
) -> None:
    """Raise when a condition holds for only some months of a summed row.

    Every condition is tried with ref_date moved to each month of the period, so
    between(), is_between, comparisons and functions are all caught.
    """
    if "ref_date" not in data.columns or not data.height:
        return
    numbered = data.with_row_index(".row")
    name = "year" if months == 12 else "quarter"
    refused = (
        f"keeps only part of a {name}, and each row is the total of all of it. "
        "Use period='month', or bounds on whole periods."
    )
    for step in steps:
        if isinstance(step, _Tail):
            continue
        kept = []
        for by in range(months):
            moved = numbered.with_columns(pl.col("ref_date").dt.offset_by(f"{by}mo"))
            try:
                kept.append(query._apply(moved, [step])[".row"].to_list())
            except MapleStatsError as error:
                # A period named by its first day is not there once moved. Any
                # other condition has its own error, such as an unknown name.
                dated = {"ref_date", "ref_period", "date"}
                if isinstance(step, _Where) and not dated & {
                    clean_name(root) for root in step.roots
                }:
                    raise
                raise MapleStatsError(f"{step} {refused}") from error
        if any(rows != kept[0] for rows in kept):
            raise MapleStatsError(f"{step} {refused}")


class OsfiQuery(Query):
    """An OSFI financial return: one row per period, institution and data point."""

    _tool = "osfi_get_data"

    def _keys(self, data: pl.DataFrame) -> list[str]:
        return ["institution", "data_point"]

    def _run(self) -> Result:
        asked = self._arguments
        chosen: dict[str, list[str]] = {}

        def server(where: _Where) -> bool:
            keys = [clean_name(r) for r in where.roots]
            if len(keys) != 1 or keys[0] not in ("data_point", "institution"):
                return False
            key = keys[0]
            given = asked.get(key)
            if key in chosen or not (
                given is None or (key == "institution" and given == "all")
            ):
                return False
            values = _asked_values(where)
            if not values:
                return False
            chosen[key] = list(dict.fromkeys(values))
            return True

        local, latest, start, end = self._plan(server)
        points = chosen.get("data_point") or _as_list(asked.get("data_point") or [])
        if not points:
            raise MapleStatsError(
                "Give data_point, or filter(data_point=). Find addresses with "
                f'ms.query("osfi_search_data_points", return_id="{asked["return_id"]}",'
                ' query="total assets").'
            )
        # A test run here, such as a function, needs every institution's rows.
        tested = any(
            isinstance(s, _Where) and "institution" in map(clean_name, s.roots)
            for s in local
        )
        given = asked.get("institution") or ("all" if tested else None)
        institutions = chosen.get("institution") or [given]
        if len(points) * len(institutions) > MAX_SERIES:
            raise MapleStatsError(
                "That is more series than a query fetches; narrow it."
            )

        # latest_n counts the periods of the whole request, so for every
        # institution the history is read and the latest of each is cut here.
        everyone = any(str(who).lower() == "all" for who in institutions)
        tails = any(isinstance(s, _Tail) for s in local)
        history = everyone and (tails or tested) and not (start or end)
        if history:
            latest = None

        # A quarterly return takes fiscal quarters, not days.
        if start or end:
            listed = self._client.call_tool("osfi_list_returns")["returns"]
            wanted = str(asked["return_id"]).upper()
            quarterly = any(
                r["return_id"].upper() == wanted and r["frequency"] == "quarterly"
                for r in listed
            )
            if quarterly:
                start = _quarter(start) if start else None
                end = _quarter(end) if end else None
        raws, rows = [], []
        # One request per series, so that latest_n counts the periods of each.
        for who, point in itertools.product(institutions, points):
            call = {"return_id": asked["return_id"], "data_point": point}
            extra = {
                "institution": who,
                "latest_n": latest,
                "start": start,
                "end": end,
                "lang": asked.get("lang"),
            }
            call |= {k: v for k, v in extra.items() if v is not None}
            found = self._history(call) if history else [self._one(call)]
            raws += found
            rows += [row for raw in found for row in raw["rows"]]
        # No unit, and the newest period of a total can be incomplete.
        notes = dict.fromkeys(
            f"{provenance(r).get('coverage')} ({r.get('period_basis')})" for r in raws
        )
        warnings.warn(" ".join(notes), stacklevel=4)
        names = ("ref_date", "institution", "data_point", "label", "value")
        keys = Counter(
            (row.get("ref_date"), row.get("institution"), row.get("data_point"))
            for row in rows
        )
        if twice := sorted({str(k[0]) for k, n in keys.items() if n > 1}):
            warnings.warn(
                f"{len(twice)} period(s) have two or more rows for one institution and "
                f"data point, under different labels, as OSFI publishes them "
                f"({', '.join(twice[:3])}): pick by label before summing or plotting.",
                stacklevel=4,
            )
        data = _frame([{name: row.get(name) for name in names} for row in rows])
        return self._finish(self._apply(data, local), raws)

    def _one(self, call: dict[str, Any]) -> dict[str, Any]:
        self._requests.append((self._tool, call))
        raw = self._client.call_tool(self._tool, **call)
        _refuse_trimmed(self._tool, raw)
        return raw

    def _history(self, call: dict[str, Any]) -> list[dict[str, Any]]:
        """Every row of a data point, a calendar year a request, newest year back."""
        newest = self._one(call | {"latest_n": 1})["rows"][0]["ref_date"]
        low, high = ("-Q1", "-Q4") if "Q" in newest else ("-01", "-12")
        raws: list[dict[str, Any]] = []
        for year in range(int(newest[:4]), 1900, -1):
            try:
                raw = self._one(
                    call | {"start": f"{year}{low}", "end": f"{year}{high}"}
                )
            except MapleStatsError as error:
                # The first year with no rows is before the data begins.
                if re.search("no (rows|periods) in|aucune (ligne|période)", str(error)):
                    break
                raise
            raws.insert(0, raw)
        return raws


def _period_start(period: str | None) -> str | None:
    """The first day of "2024-03", "2024-Q1" or "2024"."""
    if period is None:
        return None
    day = _day(period, False)
    return day if len(day) == 10 else f"{day}-01-01"


class IrccQuery(Query):
    """An IRCC monthly table: one row per period and group."""

    _tool = "ircc_monthly_query"
    _sends_tail = False

    def _sends_span(self, span: _Span) -> bool:
        return _whole_years(span)

    def _keys(self, data: pl.DataFrame) -> list[str]:
        return [c for c in data.columns if c not in _IRCC_MEASURES]

    def _run(self) -> Result:
        asked = self._arguments
        filters: dict[str, str] = dict(asked.get("filters") or {})

        def server(where: _Where) -> bool:
            keys = [clean_name(r) for r in where.roots]
            if len(keys) != 1 or keys[0] in (*_IRCC_MEASURES, *filters):
                return False
            values = _asked_values(where)
            if not values or len(values) != 1:
                return False
            filters[keys[0]] = values[0]
            return True

        local, _, start, end = self._plan(server)
        arguments: dict[str, Any] = {"table_id": asked["table"]}
        if filters:
            arguments["filters"] = filters
        for name in ("group_by", "period", "lang"):
            if name in asked:
                arguments[name] = asked[name]
        arguments |= _years(start, end, ("year_from", "year_to"))
        arguments |= {"sort": "period", "limit": 5000}
        self._requests.append((self._tool, arguments))

        # The server sends at most 5,000 rows, the newest ones: older years are
        # asked for again until every matching row is in.
        raws, rows = [], []
        for _ in range(MAX_PAGES):
            raw = self._client.call_tool(self._tool, **arguments)
            raws.append(raw)
            got = raw["rows"]
            if raw["total_matched"] <= len(got):
                rows = got + rows
                break
            years = [str(r.get("period") or "")[:4] for r in got]
            later = [r for r, y in zip(got, years, strict=True) if y > min(years)]
            if "" in years or not later:
                raw_total = raw["total_matched"]
                raise MapleStatsError(
                    f"{raw_total} rows match, more than one call returns. Narrow it "
                    "with filter() on a dimension, fewer group_by dimensions or "
                    "period='year'."
                )
            rows = later + rows
            arguments = arguments | {"year_to": int(min(years))}
        else:
            raise MapleStatsError("This is too long to fetch: narrow it.")

        # A quarter or year summed from fewer months reads as a drop.
        partial = re.search(
            r"(Partial periods?|Périodes? partielles?)[\s\S]*?"
            r"(with no counts\.|sans effectif\.)",
            raws[0].get("note") or "",
        )
        if partial:
            warnings.warn(partial[0], stacklevel=4)
        keys = dict.fromkeys(k for r in rows for k in r.get("dimensions") or {})
        data = _frame(
            [
                {"ref_date": _period_start(r.get("period"))}
                | {k: (r.get("dimensions") or {}).get(k) for k in keys}
                | {
                    "value": r.get("value"),
                    "cells": r.get("cells"),
                    "suppressed_cells": r.get("suppressed_cells"),
                }
                for r in rows
            ]
        )
        if data.height and data["ref_date"].null_count() == data.height:
            data = data.drop("ref_date")
        months = {"year": 12, "quarter": 3}.get(str(raws[0].get("period")))
        if months:
            _refuse_partial(self, data, months, local)
        return self._finish(self._apply(data, local), raws[:1])


class CrtcQuery(Query):
    """A CRTC sector market table: one row per year and series."""

    _tool = "telecom_get_market_table"
    _sends_tail = False

    def _sends_span(self, span: _Span) -> bool:
        return _whole_years(span)

    def _keys(self, data: pl.DataFrame) -> list[str]:
        return ["block", "series", "qualifier"]

    def _run(self) -> Result:
        local, _, start, end = self._plan(lambda where: False)
        arguments = dict(self._arguments)
        internet = str(arguments["table"]).upper().startswith("N-")
        arguments.setdefault("sector", "internet" if internet else "mobile")
        arguments |= _years(start, end, ("from_year", "to_year"))
        self._requests.append((self._tool, arguments))
        raw = self._client.call_tool(self._tool, **arguments)
        _refuse_trimmed(self._tool, raw)

        # Years that do not compare, and shares written as fractions.
        if note := provenance(raw).get("limits"):
            warnings.warn(str(note), stacklevel=4)
        names = ("block", "series", "qualifier", "value", "as_published")
        data = _frame(
            [
                {"ref_date": f"{o['year']}-01-01"}
                | {name: o.get(name) for name in names}
                | {"mobile_phone_only": o.get("mobile_phone_only")}
                for o in raw["observations"]
            ]
        )
        return self._finish(self._apply(data, local), [raw])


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
        isinstance(s, int) or re.fullmatch(r"v\d{5,}|V\d{7,}", str(s)) for s in wanted
    )
    source = source or ("statcan" if vectors else "boc")
    if len(wanted) > MAX_SERIES:
        raise MapleStatsError(f"Ask for at most {MAX_SERIES} series.")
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
