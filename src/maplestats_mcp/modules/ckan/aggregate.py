"""Group-by totals over a CKAN DataStore resource, computed on the portal where it can.

`ckan_datastore_search` returns at most DATASTORE_ROWS_MAX rows a call, so a question
such as "which delay code cost the most minutes in March" over 50,000 rows could only
be answered by paging raw rows into the model. This module answers it on the server:

- where the portal answers `datastore_search_sql` (constants.Portal.has_datastore_sql),
  one SELECT with GROUP BY does the work on the portal's PostgreSQL. The statement is
  built here from validated parts only: every column must be one the DataStore lists
  and is quoted as an identifier, every value is a quoted literal, and the table is the
  resource id after the same id check the file reader applies. The portals' SQL guard
  allows a short list of functions; checked live 2026-12-05 on Montréal and BC,
  `CAST()` and `TRIM()` are refused while `::` casts, `ILIKE`, `~`, `CASE` and the
  aggregate functions pass, so only those are written. A text column holding numbers
  (Toronto's "Min Delay") is summed through a `CASE WHEN col ~ number-pattern`
  guard, so a stray word in it is left out instead of failing the whole query;
- elsewhere (federal, Ontario, Toronto, Regina), and when the portal refuses the
  SELECT, the rows are paged through `datastore_search` and totalled here. Only the
  columns needed are asked for, and the `=` and `in` conditions go to the portal as
  `filters`, so it sends only the rows they keep. The scan stays inside the existing
  per-request cap and refuses, rather than returns part of a total, when the rows
  left exceed AGGREGATE_SCAN_MAX_ROWS or the scan runs past aggregate_scan_seconds().
"""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from typing import Any, NoReturn

from maplestats_mcp.modules.ckan import client, constants, files
from maplestats_mcp.modules.ckan.schemas import Condition, DatastoreAggregateResult
from maplestats_mcp.shared import file_tables
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.ckan import to_bool
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.executor import check_deadline
from maplestats_mcp.shared.i18n import fr_number, pick
from maplestats_mcp.shared.json_utils import list_or_empty

_RESOURCE_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_HIDDEN = ("_full_text",)
_FUNCTIONS = ("sum", "avg", "min", "max", "count")
# Other ways a metric is written: "SUM(col)", "mean:col", "count(*)", "count:*".
_FUNCTION_NAMES = {"total": "sum", "mean": "avg", "average": "avg"}
# _parse_metrics trims the column, so the pattern does not.
_CALL_FORM = re.compile(r"^([A-Za-z]+)\s*\((.*)\)$", re.DOTALL)
_RESOURCE_URL = re.compile(r"^https?://\S*/resource/([A-Za-z0-9-]+)\S*$")
_RESOURCE_URL_MAX_CHARS = 1_000
_NUMERIC_TYPES = frozenset(
    {
        "int", "int2", "int4", "int8", "integer", "smallint", "bigint", "numeric", "float",
        "float4", "float8", "real", "double precision", "decimal",
    }
)  # fmt: skip
_DATE_TYPES = frozenset({"date", "timestamp", "timestamptz", "time", "timetz"})
# Numbers stored as text, in patterns that Python and PostgreSQL read alike. Laval's
# contracts hold "9743,14" beside "9743": reading only the plain form left half of the
# table's dollars out of a sum with no word about it (2026-12-25).
_SPACES = " \u00a0\u202f"
_NUMBER = r"^\s*[-+]?[0-9]+([.][0-9]+)?\s*$"
# 1,234 is a thousand in English and one and a bit in French: never guessed.
_AMBIGUOUS = r"^\s*[-+]?[1-9][0-9]{0,2},[0-9]{3}\s*$"
# 9743,14 and 1 234 567,89 and 1 234.5: spaces out, comma to point.
_FRENCH_NUMBER = rf"^\s*[-+]?([0-9]+,[0-9]+|[0-9]{{1,3}}([{_SPACES}][0-9]{{3}})+([.,][0-9]+)?)\s*$"
# 1,234,567 and 1,234.56: commas out.
_ENGLISH_NUMBER = r"^\s*[-+]?[0-9]{1,3}((,[0-9]{3})+[.][0-9]+|(,[0-9]{3}){2,})\s*$"
_MAX_GROUP_COLUMNS = 5
_MAX_METRICS = 10


class _Metric:
    def __init__(self, label: str, fn: str, column: str | None) -> None:
        self.label = label
        self.fn = fn
        self.column = column


def _err(lang: str, en: str, fr: str) -> NoReturn:
    raise_localized(
        InvalidInput, f"ckan_datastore_aggregate: {en}", f"ckan_datastore_aggregate : {fr}", lang
    )


def _number(value: Any) -> float | None:
    """A cell or argument as a number: JSON numbers, and text that is a plain number."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return float(value) if math.isfinite(value) else None
    if not isinstance(value, str) or re.match(_AMBIGUOUS, value):
        return None
    if re.match(_NUMBER, value):
        return float(value)
    if re.match(_FRENCH_NUMBER, value):
        return float(re.sub(rf"[{_SPACES}]", "", value).replace(",", "."))
    if re.match(_ENGLISH_NUMBER, value):
        return float(value.replace(",", ""))
    return None


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _parse_metrics(metrics: Sequence[str] | None, lang: str) -> list[_Metric]:
    asked = list(metrics or ["count"])
    if not asked or len(asked) > _MAX_METRICS:
        _err(
            lang,
            f"give 1 to {_MAX_METRICS} metrics.",
            f"indiquez de 1 à {_MAX_METRICS} mesures.",
        )
    parsed: list[_Metric] = []
    for raw in asked:
        text = str(raw).strip()
        if call := _CALL_FORM.match(text):
            fn, column = call[1], call[2]
        else:
            fn, _, column = text.partition(":")
        fn = fn.strip().lower()
        fn = _FUNCTION_NAMES.get(fn, fn)
        column = column.strip().strip("\"'")
        if column == "*" and fn == "count":
            column = ""
        if fn == "count" and not column:
            parsed.append(_Metric("count", "count", None))
            continue
        if fn not in _FUNCTIONS or not column:
            _err(
                lang,
                f"metric {raw!r} is not understood; write 'count' or '<function>:<column>' "
                "with sum, avg, min, max or count, e.g. 'sum:Min Delay'.",
                f"la mesure {raw!r} n'est pas comprise ; écrivez 'count' ou "
                "'<fonction>:<colonne>' avec sum, avg, min, max ou count, par exemple "
                "'sum:NB_VICTIMES_VELO'.",
            )
        parsed.append(_Metric(f"{fn}:{column}", fn, column))
    labels = [m.label for m in parsed]
    if len(set(labels)) != len(labels):
        _err(lang, "a metric is listed twice.", "une mesure est donnée deux fois.")
    return parsed


def _check_conditions(where: Sequence[Condition], lang: str) -> None:
    if len(where) > constants.AGGREGATE_CONDITIONS_MAX:
        _err(
            lang,
            f"at most {constants.AGGREGATE_CONDITIONS_MAX} conditions.",
            f"au plus {constants.AGGREGATE_CONDITIONS_MAX} conditions.",
        )
    for cond in where:
        if cond.op in ("is_null", "not_null"):
            continue
        if cond.value is None:
            _err(
                lang,
                f"the condition on {cond.column!r} ({cond.op}) needs a value.",
                f"la condition sur {cond.column!r} ({cond.op}) demande une valeur.",
            )
        if cond.op in ("in", "not_in"):
            if not isinstance(cond.value, list) or not cond.value:
                _err(
                    lang,
                    f"'{cond.op}' on {cond.column!r} takes a non-empty list of values.",
                    f"'{cond.op}' sur {cond.column!r} demande une liste de valeurs non vide.",
                )
        elif isinstance(cond.value, list):
            _err(
                lang,
                f"'{cond.op}' on {cond.column!r} takes one value; use 'in' for a list.",
                f"'{cond.op}' sur {cond.column!r} prend une seule valeur ; utilisez 'in' "
                "pour une liste.",
            )
        values = cond.value if isinstance(cond.value, list) else [cond.value]
        if any(isinstance(v, str) and "\x00" in v for v in values):
            _err(
                lang,
                "values must not hold NUL characters.",
                "les valeurs ne doivent pas contenir de caractère NUL.",
            )


# --- SQL ---------------------------------------------------------------------------


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _literal(value: Any) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _like(value: Any) -> str:
    escaped = str(value).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return escaped.replace("'", "''")


def _num_literal(value: float) -> str:
    return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)


def _numeric_expr(column: str, kind: str) -> str:
    if kind in _NUMERIC_TYPES:
        return _ident(column)
    # Text holding numbers: only cells read as one number are cast, as in _number().
    col = f"{_ident(column)}::text"
    french = col
    for space in _SPACES:
        french = f"REPLACE({french}, '{space}', '')"
    return (
        f"CASE WHEN {col} ~ '{_AMBIGUOUS}' THEN NULL "
        f"WHEN {col} ~ '{_NUMBER}' THEN {col}::numeric "
        f"WHEN {col} ~ '{_FRENCH_NUMBER}' THEN REPLACE({french}, ',', '.')::numeric "
        f"WHEN {col} ~ '{_ENGLISH_NUMBER}' THEN REPLACE({col}, ',', '')::numeric END"
    )


def _reads_text(metric: _Metric, kinds: dict[str, str]) -> bool:
    """Whether the metric reads numbers out of a text column, where a cell can be left out."""
    if metric.column is None or metric.fn == "count":
        return False
    return kinds[metric.column] not in _NUMERIC_TYPES | _DATE_TYPES


def _unread_sql(column: str, kind: str) -> str:
    """True for a cell that holds something and is not read as a number."""
    col = _ident(column)
    return f"({col}::text ~ '[^[:space:]]' AND ({_numeric_expr(column, kind)}) IS NULL)"


def _orders_text(cond: Condition, kind: str) -> bool:
    """Whether the condition orders the numbers held in a text column."""
    return (
        cond.op in (">", ">=", "<", "<=")
        and _number(cond.value) is not None
        and kind not in _NUMERIC_TYPES | _DATE_TYPES
    )


def _value_sql(column: str, kind: str, value: Any, lang: str) -> str:
    if kind in _NUMERIC_TYPES:
        number = _number(value)
        if number is None:
            _err(
                lang,
                f"{column!r} is a numeric column; {value!r} is not a number.",
                f"{column!r} est une colonne numérique ; {value!r} n'est pas un nombre.",
            )
        return _num_literal(number)
    return _literal(value)


def _condition_sql(cond: Condition, kind: str, lang: str) -> str:
    col = _ident(cond.column)
    op = cond.op
    if op == "is_null":
        return f"({col} IS NULL OR {col}::text = '')"
    if op == "not_null":
        return f"({col} IS NOT NULL AND {col}::text <> '')"
    if op == "contains":
        return f"{col}::text ILIKE '%{_like(cond.value)}%'"
    if op == "starts_with":
        return f"{col}::text ILIKE '{_like(cond.value)}%'"
    if op in ("in", "not_in"):
        values = cond.value if isinstance(cond.value, list) else [cond.value]
        listed = ", ".join(_value_sql(cond.column, kind, v, lang) for v in values)
        return f"{col} {'IN' if op == 'in' else 'NOT IN'} ({listed})"
    sql_op = "<>" if op == "!=" else op
    if op in ("=", "!="):
        return f"{col} {sql_op} {_value_sql(cond.column, kind, cond.value, lang)}"
    # Ordering: a number compares as a number, also against text holding numbers.
    number = _number(cond.value)
    if number is not None and kind not in _DATE_TYPES:
        return f"{_numeric_expr(cond.column, kind)} {sql_op} {_num_literal(number)}"
    if kind in _NUMERIC_TYPES:
        _value_sql(cond.column, kind, cond.value, lang)  # raises: not a number
    return f"{col} {sql_op} {_literal(cond.value)}"


def _metric_sql(metric: _Metric, kinds: dict[str, str]) -> str:
    if metric.column is None:
        return "COUNT(*)"
    col = _ident(metric.column)
    kind = kinds[metric.column]
    if metric.fn == "count":
        return f"COUNT(CASE WHEN {col} IS NOT NULL AND {col}::text <> '' THEN 1 END)"
    if metric.fn in ("min", "max") and kind in _DATE_TYPES:
        return f"{metric.fn.upper()}({col})"
    return f"{metric.fn.upper()}({_numeric_expr(metric.column, kind)})"


def build_sql(
    resource_id: str,
    group_by: list[str],
    metrics: list[_Metric],
    where: list[Condition],
    kinds: dict[str, str],
    order: str,
    limit: int,
    lang: str = "en",
) -> str:
    select = [_ident(c) for c in group_by]
    select += [f'{_metric_sql(m, kinds)} AS "m{i}"' for i, m in enumerate(metrics)]
    # Cells left out, over the whole table: the window sums the groups LIMIT cuts too.
    for i, m in enumerate(metrics):
        if m.column is not None and _reads_text(m, kinds):
            unread = f"SUM(CASE WHEN {_unread_sql(m.column, kinds[m.column])} THEN 1 ELSE 0 END)"
            select.append(f'{f"SUM({unread}) OVER ()" if group_by else unread} AS "u{i}"')
    sql = f"SELECT {', '.join(select)} FROM {_ident(resource_id)}"
    if where:
        sql += " WHERE " + " AND ".join(_condition_sql(c, kinds[c.column], lang) for c in where)
    if group_by:
        sql += " GROUP BY " + ", ".join(str(i + 1) for i in range(len(group_by)))
        groups = ", ".join(_ident(c) for c in group_by)
        if order == "groups":
            sql += f" ORDER BY {groups}"
        else:
            sql += f' ORDER BY "m0" {order.upper()} NULLS LAST, {groups}'
        sql += f" LIMIT {limit + 1}"
    return sql


# --- scan --------------------------------------------------------------------------


def _matches(cond: Condition, cell: Any, kind: str) -> bool:
    op = cond.op
    if op == "is_null":
        return _blank(cell)
    if op == "not_null":
        return not _blank(cell)
    if op == "contains":
        return not _blank(cell) and str(cond.value).lower() in str(cell).lower()
    if op == "starts_with":
        return not _blank(cell) and str(cell).lower().startswith(str(cond.value).lower())
    if op in ("in", "not_in"):
        values = cond.value if isinstance(cond.value, list) else [cond.value]
        hit = any(_equal(cell, v, kind) for v in values)
        # SQL's NOT IN and <> leave out a NULL cell; the scan must count the same rows.
        return hit if op == "in" else cell is not None and not hit
    if op == "=":
        return _equal(cell, cond.value, kind)
    if op == "!=":
        return cell is not None and not _equal(cell, cond.value, kind)
    a, b = _number(cell), _number(cond.value)
    if a is not None and b is not None and kind not in _DATE_TYPES:
        return _ordered(op, a, b)
    if kind in _DATE_TYPES:
        left, right = _moment(cell), _moment(cond.value)
        if left is not None and right is not None:
            return _ordered(op, left, right)
    if not _blank(cell) and isinstance(cond.value, str) and _number(cond.value) is None:
        # Text against text: ISO dates ("2025-03-01") order correctly as strings.
        return _ordered(op, str(cell), cond.value)
    return False


def _ordered[T: (float, str, datetime)](op: str, left: T, right: T) -> bool:
    if op == ">":
        return left > right
    if op == ">=":
        return left >= right
    if op == "<":
        return left < right
    return left <= right


def _moment(value: Any) -> datetime | None:
    """A date or timestamp as PostgreSQL reads it: a bare date is that day's midnight.

    CKAN returns a timestamp cell as "1948-11-15T00:00:00" and its filter matches that
    row to "1948-11-15" (Toronto, live 2026-12-21); compared as text they differ, so
    the scan dropped every row the portal had matched. A value with no offset is read as
    UTC, so a timestamptz cell ("...+00:00") compares with a bare date too.
    """
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _equal(cell: Any, value: Any, kind: str) -> bool:
    if kind in _NUMERIC_TYPES:
        a, b = _number(cell), _number(value)
        return a is not None and b is not None and math.isclose(a, b, rel_tol=0, abs_tol=1e-9)
    if kind in _DATE_TYPES:
        left, right = _moment(cell), _moment(value)
        if left is not None and right is not None:
            return left == right
    return ("" if cell is None else str(cell)) == str(value)


class _Totals:
    def __init__(self, metrics: list[_Metric]) -> None:
        self.rows = 0
        self.sums: dict[str, float] = {m.label: 0.0 for m in metrics}
        self.counts: dict[str, int] = {m.label: 0 for m in metrics}
        self.low: dict[str, Any] = {}
        self.high: dict[str, Any] = {}


def _add(
    totals: _Totals,
    record: dict[str, Any],
    metrics: list[_Metric],
    kinds: dict[str, str],
    skipped: dict[str, int],
) -> None:
    totals.rows += 1
    for m in metrics:
        if m.column is None:
            continue
        cell = record.get(m.column)
        if _blank(cell):
            continue
        if m.fn == "count":
            totals.counts[m.label] += 1
            continue
        kind = kinds[m.column]
        value: Any = _number(cell)
        if value is None and m.fn in ("min", "max") and kind in _DATE_TYPES:
            value = str(cell)
        if value is None:
            skipped[m.label] = skipped.get(m.label, 0) + 1
            continue
        totals.counts[m.label] += 1
        if m.fn in ("sum", "avg"):
            totals.sums[m.label] += value
        elif m.fn == "min":
            if m.label not in totals.low or value < totals.low[m.label]:
                totals.low[m.label] = value
        elif m.label not in totals.high or value > totals.high[m.label]:
            totals.high[m.label] = value


def _finish(totals: _Totals, metrics: list[_Metric]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for m in metrics:
        n = totals.counts[m.label]
        if m.column is None:
            out[m.label] = totals.rows
        elif m.fn == "count":
            out[m.label] = n
        elif m.fn == "sum":
            out[m.label] = totals.sums[m.label] if n else None
        elif m.fn == "avg":
            out[m.label] = totals.sums[m.label] / n if n else None
        elif m.fn == "min":
            out[m.label] = totals.low.get(m.label)
        else:
            out[m.label] = totals.high.get(m.label)
    return out


def _tidy(value: Any) -> Any:
    """Whole-number floats as ints, others to 6 decimals; text and None as they are."""
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return int(value)
        return round(value, 6)
    return value


def _sort_key(row: dict[str, Any], label: str) -> tuple[int, Any]:
    value = row.get(label)
    if value is None:
        return (1, 0)
    return (0, value)


# --- entry point ---------------------------------------------------------------------


async def _fields(portal: str, resource_id: str, lang: str) -> tuple[dict[str, str], int]:
    schema, _ = await client._call(
        portal,
        "datastore_search",
        {"resource_id": resource_id, "limit": 0},
        constants.CACHE_TTL_DATASTORE_SECONDS,
        f"{resource_id}:full-schema",
        lang,
    )
    kinds = {
        str(f["id"]): str(f.get("type") or "text").lower()
        for f in list_or_empty(schema, "fields")
        if isinstance(f, dict) and f.get("id") not in _HIDDEN
    }
    total = schema.get("total") if isinstance(schema, dict) else None
    return kinds, total if isinstance(total, int) else 0


async def _check_resource(portal: str, resource_id: str, lang: str) -> dict[str, Any]:
    shown, _ = await client._call(
        portal,
        "resource_show",
        {"id": resource_id},
        constants.CACHE_TTL_RESOURCE_SECONDS,
        resource_id,
        lang,
    )
    if not isinstance(shown, dict):
        raise_localized(
            UpstreamError,
            f"resource_show for {resource_id!r} returned no resource record, so its dataset "
            "cannot be checked before reading rows.",
            f"resource_show n'a renvoyé aucune fiche pour {resource_id!r} : son jeu de "
            "données ne peut pas être vérifié avant la lecture des lignes.",
            lang,
        )
    if client.excluded_resource(portal, shown):
        client.refuse_excluded(lang)
    return shown


def _unknown_columns(unknown: list[str], names: list[str], lang: str) -> NoReturn:
    suggestion = file_tables.column_suggestions(unknown, names)
    hint_en = f" Closest match: {suggestion}." if suggestion else ""
    hint_fr = f" Correspondance la plus proche : {suggestion}." if suggestion else ""
    _err(
        lang,
        f"unknown column(s) {unknown}; columns are {names}.{hint_en}",
        f"colonne(s) inconnue(s) {unknown} ; les colonnes sont {names}.{hint_fr}",
    )


def _file_rows(
    names: list[str],
    rows: Iterator[list[str]],
    group_by: list[str],
    metrics: list[_Metric],
    where: list[Condition],
    lang: str,
) -> tuple[list[dict[str, Any]], int, int, dict[str, int]]:
    """The scan of _scan, over every row of a file; its columns are all text."""
    at = {name.strip().casefold(): i for i, name in enumerate(names)}
    referenced = [*group_by, *(m.column for m in metrics if m.column), *(c.column for c in where)]
    unknown = sorted({c for c in referenced if c.strip().casefold() not in at})
    if unknown:
        _unknown_columns(unknown, names, lang)
    used = {c: at[c.strip().casefold()] for c in referenced}
    kinds = dict.fromkeys(used, "text")
    groups: dict[tuple[str, ...], tuple[dict[str, Any], _Totals]] = {}
    skipped: dict[str, int] = {}
    scanned = matched = 0
    for row in rows:
        if not any(row):
            continue
        scanned += 1
        if scanned > file_tables.MAX_SCAN_ROWS:
            _err(
                lang,
                f"the file has more than {file_tables.MAX_SCAN_ROWS:,} rows; nothing is "
                "returned rather than totals over part of it.",
                f"le fichier compte plus de {fr_number(file_tables.MAX_SCAN_ROWS)} lignes ; "
                "rien n'est renvoyé plutôt que des totaux sur une partie.",
            )
        if not scanned % 1000:
            check_deadline()
        record = {c: row[i] if i < len(row) else "" for c, i in used.items()}
        if not all(_matches(c, record[c.column], "text") for c in where):
            continue
        matched += 1
        key = tuple(record[c] for c in group_by)
        if key not in groups:
            groups[key] = ({c: record[c] for c in group_by}, _Totals(metrics))
        _add(groups[key][1], record, metrics, kinds, skipped)
    if not group_by and not groups:
        groups[()] = ({}, _Totals(metrics))
    out = [{**values, **_finish(totals, metrics)} for values, totals in groups.values()]
    return out, scanned, matched, skipped


def _order_rows(
    rows: list[dict[str, Any]], columns: list[str], label: str, order: str
) -> list[dict[str, Any]]:
    """Groups by their values, or by the first metric with empty totals last."""
    if order == "groups":
        return sorted(
            rows, key=lambda r: tuple("" if r.get(c) is None else str(r[c]) for c in columns)
        )
    present = [r for r in rows if r.get(label) is not None]
    present.sort(key=lambda r: _sort_key(r, label), reverse=order == "desc")
    return present + [r for r in rows if r.get(label) is None]


async def _from_file(
    portal: str,
    resource_id: str,
    columns: list[str],
    metrics: list[_Metric],
    conditions: list[Condition],
    order: str,
    limit: int,
    member: str | None,
    sheet: str | None,
    lang: str,
) -> DatastoreAggregateResult:
    """Group-by totals over the resource's own CSV or Excel file (or a ZIP member)."""

    def consume(names: list[str], rows: Iterator[list[str]]):
        return _file_rows(names, rows, columns, metrics, conditions, lang)

    (rows, scanned, matched, skipped), source, member, sheet = await files.scan_resource(
        portal, resource_id, member, sheet, consume, lang
    )
    if columns:
        rows = _order_rows(rows, columns, metrics[0].label, order)
    rows = [{k: _tidy(v) for k, v in r.items()} for r in rows]
    more = len(rows) > limit
    rows = rows[:limit]
    read = ", ".join(
        x for x in (member and f"member {member!r}", sheet and f"sheet {sheet!r}") if x
    )
    limits = [
        pick(
            lang,
            "totalled from the resource's file, not the DataStore",
            "calculé à partir du fichier de la ressource, et non du DataStore",
        )
        + (f" ({read})" if read else ""),
        pick(
            lang,
            f"{len(rows)} group(s) shown; more were left out (raise limit, up to "
            f"{constants.AGGREGATE_GROUPS_MAX})",
            f"{len(rows)} groupe(s) affiché(s) ; d'autres ont été omis (augmentez limit, "
            f"jusqu'à {constants.AGGREGATE_GROUPS_MAX})",
        )
        if more
        else None,
        pick(
            lang,
            f"{sum(skipped.values()):,} cell(s) not read as a number and left out of the totals",
            f"{fr_number(sum(skipped.values()))} cellule(s) non lue(s) comme un nombre et "
            "exclue(s) des totaux",
        )
        if skipped
        else None,
        source.licence_warning,
    ]
    return DatastoreAggregateResult(
        portal=portal,
        resource_id=resource_id,
        group_by=columns,
        metrics=[m.label for m in metrics],
        where=conditions,
        groups=rows,
        returned_groups=len(rows),
        more_groups=more,
        rows_matched=matched,
        rows_scanned=scanned,
        method="scan",
        sql=None,
        skipped_values=skipped,
        provenance=make_provenance(
            source=f"ckan-{portal}",
            url=source.source_url,
            cached=False,
            schema_name="DatastoreAggregateResult",
            coverage=source.citation,
            limits="; ".join(x for x in limits if x),
            lang=lang,
        ),
    )


async def _run_sql(portal: str, sql: str, lang: str) -> list[dict[str, Any]]:
    info = client._portal(portal, lang)

    async def fetch() -> Any:
        return await client.action(
            client._config(portal, info), "datastore_search_sql", lang=lang, json_body={"sql": sql}
        )

    result, _ = await cached_fetch(
        f"ckan:{portal}:datastore_search_sql:{sql}", constants.CACHE_TTL_DATASTORE_SECONDS, fetch
    )
    return [r for r in list_or_empty(result, "records") if isinstance(r, dict)]


async def _scan(
    portal: str,
    resource_id: str,
    group_by: list[str],
    metrics: list[_Metric],
    where: list[Condition],
    kinds: dict[str, str],
    lang: str,
) -> tuple[list[dict[str, Any]], int, int, dict[str, int], dict[str, Any] | None]:
    needed = list(
        dict.fromkeys(
            [*group_by, *(m.column for m in metrics if m.column), *(c.column for c in where)]
        )
    )
    # The portal applies '=' and 'in' (exactly, as the scan does); the rest is checked here.
    filters: dict[str, Any] = {}
    for cond in where:
        if cond.column in filters:
            continue
        if cond.op == "=" or cond.op == "in":
            filters[cond.column] = cond.value
    page_size = constants.DATASTORE_ROWS_MAX
    ceiling = constants.aggregate_scan_seconds()
    started = time.monotonic()
    groups: dict[tuple[str, ...], tuple[dict[str, Any], _Totals]] = {}
    skipped: dict[str, int] = {}
    scanned = matched = 0
    offset = 0
    total: int | None = None
    first_params: dict[str, Any] | None = None
    while total is None or offset < total:
        params: dict[str, Any] = {
            "resource_id": resource_id,
            "limit": page_size,
            "offset": offset,
            "sort": "_id",
        }
        if needed:
            params["fields"] = ",".join(needed)
        if filters:
            params["filters"] = json.dumps(filters, ensure_ascii=False)
        if first_params is None:
            first_params = params
        result, _ = await client._call(
            portal,
            "datastore_search",
            params,
            constants.CACHE_TTL_DATASTORE_SECONDS,
            f"aggregate:{json.dumps(params, sort_keys=True, ensure_ascii=False)}",
            lang,
        )
        if total is None:
            reported = result.get("total") if isinstance(result, dict) else None
            total = reported if isinstance(reported, int) else 0
            if total > constants.AGGREGATE_SCAN_MAX_ROWS:
                _err(
                    lang,
                    f"this portal has no datastore_search_sql, and {total:,} rows are left "
                    f"after the '=' and 'in' conditions; the scan reads at most "
                    f"{constants.AGGREGATE_SCAN_MAX_ROWS:,}. Add '=' or 'in' conditions "
                    "(they are applied by the portal) to narrow it, e.g. a year column.",
                    f"ce portail n'a pas datastore_search_sql, et il reste {fr_number(total)} "
                    "lignes après les conditions '=' et 'in' ; le parcours lit au plus "
                    f"{fr_number(constants.AGGREGATE_SCAN_MAX_ROWS)} lignes. Ajoutez des "
                    "conditions '=' ou 'in' (appliquées par le portail) pour réduire, par exemple "
                    "sur une colonne d'année.",
                )
        records = [r for r in list_or_empty(result, "records") if isinstance(r, dict)]
        for record in records:
            scanned += 1
            if not all(_matches(c, record.get(c.column), kinds[c.column]) for c in where):
                continue
            matched += 1
            key = tuple("" if record.get(c) is None else str(record.get(c)) for c in group_by)
            if key not in groups:
                groups[key] = ({c: record.get(c) for c in group_by}, _Totals(metrics))
            _add(groups[key][1], record, metrics, kinds, skipped)
        if not records and offset < total:
            raise_localized(
                UpstreamError,
                f"The portal returned no rows at offset {offset}, fewer than "
                f"expected from its reported total of {total}; no partial totals were returned.",
                f"Le portail n'a renvoyé aucune ligne à la position {offset}, moins que "
                f"prévu selon son total de {total} ; aucun total partiel n'a été renvoyé.",
                lang,
            )
        if not records:
            break
        offset += len(records)
        elapsed = time.monotonic() - started
        if offset < total and elapsed > ceiling:
            _err(
                lang,
                f"the scan read {scanned:,} of {total:,} rows in {elapsed:.0f} s and stopped "
                f"at this server's {ceiling:.0f}-second limit; nothing is returned rather "
                "than totals over part of the table. Add '=' or 'in' conditions to narrow "
                "it; pages already read are kept 15 minutes.",
                f"le parcours a lu {fr_number(scanned)} des {fr_number(total)} lignes en "
                f"{elapsed:.0f} s et s'est arrêté à la limite de {ceiling:.0f} secondes de ce "
                "serveur ; rien n'est renvoyé plutôt que des totaux sur une partie du tableau. "
                "Ajoutez des conditions '=' ou 'in' pour réduire ; les pages déjà lues sont "
                "gardées 15 minutes.",
            )
    if not group_by and not groups:
        groups[()] = ({}, _Totals(metrics))
    rows = [{**values, **_finish(totals, metrics)} for values, totals in groups.values()]
    return rows, scanned, matched, skipped, first_params


async def datastore_aggregate(
    portal: str,
    resource_id: str,
    *,
    group_by: list[str] | None = None,
    metrics: list[str] | None = None,
    where: list[Condition] | None = None,
    order: str = "desc",
    limit: int = constants.AGGREGATE_GROUPS_DEFAULT,
    lang: str = "en",
    member: str | None = None,
    sheet: str | None = None,
) -> DatastoreAggregateResult:
    info = client._portal(portal, lang)
    # A resource's page or download URL holds its id after "/resource/".
    rid = resource_id.strip()
    if len(rid) <= _RESOURCE_URL_MAX_CHARS and (found := _RESOURCE_URL.match(rid)):
        rid = found[1]
    if not _RESOURCE_ID.match(rid):
        _err(
            lang,
            "resource_id must be a resource id from ckan_get_dataset (letters, digits, hyphens).",
            "resource_id doit être un identifiant de ressource obtenu avec ckan_get_dataset "
            "(lettres, chiffres, traits d'union).",
        )
    columns = [c.strip() for c in (group_by or []) if c and c.strip()]
    if len(columns) > _MAX_GROUP_COLUMNS or len(set(columns)) != len(columns):
        _err(
            lang,
            f"group_by takes up to {_MAX_GROUP_COLUMNS} different columns.",
            f"group_by prend jusqu'à {_MAX_GROUP_COLUMNS} colonnes différentes.",
        )
    if order not in ("desc", "asc", "groups"):
        _err(lang, "order is 'desc', 'asc' or 'groups'.", "order vaut 'desc', 'asc' ou 'groups'.")
    if not 1 <= limit <= constants.AGGREGATE_GROUPS_MAX:
        _err(
            lang,
            f"limit must be 1 to {constants.AGGREGATE_GROUPS_MAX}.",
            f"limit doit être entre 1 et {constants.AGGREGATE_GROUPS_MAX}.",
        )
    parsed = _parse_metrics(metrics, lang)
    conditions = list(where or [])
    _check_conditions(conditions, lang)

    shown = await _check_resource(portal, rid, lang)
    # No DataStore table: total the file itself (most federal, Ontario and BC datasets).
    active = shown.get("datastore_active")
    if not info.has_datastore or (active is not None and not to_bool(active)):
        return await _from_file(
            portal, rid, columns, parsed, conditions, order, limit, member, sheet, lang
        )
    try:
        kinds, _ = await _fields(portal, rid, lang)
    except NotFound:
        # CKAN can still mark a resource active after its DataStore table is dropped.
        return await _from_file(
            portal, rid, columns, parsed, conditions, order, limit, member, sheet, lang
        )
    # A column written in another case is that column, when only one reads so.
    folded: dict[str, list[str]] = {}
    for name in kinds:
        folded.setdefault(name.strip().casefold(), []).append(name)

    def actual(name: str) -> str:
        found = folded.get(name.strip().casefold(), [])
        return found[0] if name not in kinds and len(found) == 1 else name

    columns = [actual(c) for c in columns]
    for m in parsed:
        if m.column and m.column != actual(m.column):
            m.column = actual(m.column)
            m.label = f"{m.fn}:{m.column}"
    conditions = [c.model_copy(update={"column": actual(c.column)}) for c in conditions]
    referenced = [
        *columns,
        *(m.column for m in parsed if m.column),
        *(c.column for c in conditions),
    ]
    unknown = sorted({c for c in referenced if c not in kinds})
    if unknown:
        listed = [c for c in kinds if c != "_id"]
        _unknown_columns(unknown, listed, lang)
    for m in parsed:
        if m.column and m.fn in ("sum", "avg") and kinds[m.column] in _DATE_TYPES:
            _err(
                lang,
                f"{m.label}: a date column cannot be summed or averaged.",
                f"{m.label} : une colonne de dates ne peut pas être additionnée ni moyennée.",
            )

    sql: str | None = None
    sql_note: str | None = None
    rows: list[dict[str, Any]] | None = None
    scanned: int | None = None
    matched: int | None = None
    skipped: dict[str, int] = {}
    if info.has_datastore_sql:
        sql = build_sql(rid, columns, parsed, conditions, kinds, order, limit, lang)
        try:
            records = await _run_sql(portal, sql, lang)
        except NotFound:
            raise
        except (InvalidInput, UpstreamError) as exc:
            # A portal's SQL guard can refuse a construct (a function it does not allow);
            # the scan computes the same totals within its own caps.
            sql_note = pick(
                lang,
                f"the portal refused the SQL ({exc}); the rows were scanned instead",
                f"le portail a refusé le SQL ({exc}) ; les lignes ont été parcourues à la place",
            )
            sql = None
        else:
            rows = [
                {
                    **{c: r.get(c) for c in columns},
                    **{m.label: r.get(f"m{i}") for i, m in enumerate(parsed)},
                }
                for r in records
            ]
            for i, m in enumerate(parsed):
                unread = int(records[0].get(f"u{i}") or 0) if records else 0
                if unread:
                    skipped[m.label] = unread
    method = "sql" if rows is not None else "scan"
    first_params: dict[str, Any] | None = None
    if rows is None:
        rows, scanned, matched, skipped, first_params = await _scan(
            portal, rid, columns, parsed, conditions, kinds, lang
        )
        if columns:
            rows = _order_rows(rows, columns, parsed[0].label, order)

    rows = [{k: _tidy(v) for k, v in r.items()} for r in rows]
    more = len(rows) > limit
    rows = rows[:limit]
    if matched is None and not columns and rows and "count" in rows[0]:
        matched = rows[0]["count"]
    elif matched is None and "count" in [m.label for m in parsed] and not more:
        matched = sum(int(r.get("count") or 0) for r in rows)

    # A text cell that is not a number fails ">" and "<" whatever it says.
    ordered = sorted({c.column for c in conditions if _orders_text(c, kinds[c.column])})
    limits = [
        pick(
            lang,
            f"{len(rows)} group(s) shown; more were left out (raise limit, up to "
            f"{constants.AGGREGATE_GROUPS_MAX})",
            f"{len(rows)} groupe(s) affiché(s) ; d'autres ont été omis (augmentez limit, "
            f"jusqu'à {constants.AGGREGATE_GROUPS_MAX})",
        )
        if more
        else None,
        sql_note,
        pick(
            lang,
            f"{sum(skipped.values()):,} cell(s) not read as a number and left out of the totals "
            "(text, or a form such as 1,234 that is a thousand in English and a decimal in "
            "French)",
            f"{fr_number(sum(skipped.values()))} cellule(s) non lue(s) comme un nombre et "
            "exclue(s) des totaux (du texte, ou une forme comme 1,234, un millier en anglais et "
            "une décimale en français)",
        )
        if skipped
        else None,
        pick(
            lang,
            f"rows whose {ordered} is not readable as a number do not meet the > or < condition",
            f"les lignes dont {ordered} ne se lit pas comme un nombre ne remplissent pas la "
            "condition > ou <",
        )
        if ordered
        else None,
    ]
    path = "datastore_search_sql" if method == "sql" else "datastore_search"
    params: dict[str, Any] | None = {"sql": sql} if method == "sql" else first_params
    return DatastoreAggregateResult(
        portal=portal,
        resource_id=rid,
        group_by=columns,
        metrics=[m.label for m in parsed],
        where=conditions,
        groups=rows,
        returned_groups=len(rows),
        more_groups=more,
        rows_matched=matched,
        rows_scanned=scanned,
        method=method,
        sql=sql,
        skipped_values=skipped,
        provenance=client._provenance(
            portal,
            path,
            False,
            "DatastoreAggregateResult",
            params=params,
            lang=lang,
            limits="; ".join(x for x in limits if x) or None,
        ),
    )
