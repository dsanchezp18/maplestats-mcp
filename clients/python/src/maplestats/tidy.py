"""Turn a tool result into rows, the way the server's reproduce_workbook does.

A line-for-line port of `rows_and_left_out` in
`src/maplestats_mcp/modules/reproduce/workbook.py`; keep the two in step.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import deque
from typing import Any

Record = dict[str, Any]

# Fields that describe the result, never its rows: the search does not enter them.
_NOT_SEARCHED = {"provenance", "context", "failed"}

_NOTE_REFERENCE = re.compile(r"shared_notes\[(\d+)\]")


def resolve_shared_notes(payload: Any) -> Any:
    """The payload with each "shared_notes[i]" replaced by its text.

    The server states a note, caveat, footnote or licence shared by two or more
    items of a list once, in a top-level `shared_notes` list, and puts
    "shared_notes[i]" in each item (shared/brief.py, share_repeated_notes), in
    brief and in full results alike. The references are replaced wherever they
    stand as a whole value or list item, and `shared_notes` is dropped, so it is
    not reported as left out. A payload without `shared_notes` comes back as it is.
    """
    notes = payload.get("shared_notes") if isinstance(payload, dict) else None
    if not isinstance(notes, list):
        return payload

    def swap(node: Any) -> Any:
        if isinstance(node, str):
            found = _NOTE_REFERENCE.fullmatch(node)
            if found and int(found[1]) < len(notes):
                return notes[int(found[1])]
            return node
        if isinstance(node, list):
            return [swap(v) for v in node]
        if isinstance(node, dict):
            return {k: swap(v) for k, v in node.items()}
        return node

    return swap({k: v for k, v in payload.items() if k != "shared_notes"})


def _all_matched(computed: Record, periods: set[Any]) -> bool:
    """Whether each computed value has its own published row, among `periods`.

    A quarter's average does not: its date is the quarter's first month.
    """
    combined = computed.get("aggregation") is not None and (
        computed.get("periods_per_year") != computed.get("source_periods_per_year")
    )
    return not combined and all(
        point.get("value") is None or not periods.isdisjoint(_periods(point))
        for point in computed["points"]
    )


def _periods(row: Record) -> list[Any]:
    """The ways a row names its period: WDS and the Bank by date, SDMX by period."""
    return [row[k] for k in ("ref_period", "ref_date", "period") if row.get(k)]


def _with_computed(node: Record) -> Record:
    """One object whose `transformed` values are put on its rows."""
    computed, rows = node.get("transformed"), node.get("observations") or []
    if not isinstance(computed, dict) or not _is_record_list(rows):
        return node
    # StatCan has one computed series per object, the Bank one per series code.
    one = "points" in computed
    parts = {"value": computed} if one else computed
    if not all(
        isinstance(part, dict) and _is_record_list(part.get("points"))
        for part in parts.values()
    ):
        return node
    out = {k: v for k, v in node.items() if k != "transformed"}
    for name, part in parts.items():
        about = {k: v for k, v in part.items() if k != "points"}
        out |= _flatten(about, "transformed." if one else f"transformed.{name}.")

    def holds(row: Record, name: str) -> bool:
        return one or name in (row.get("values") or {})

    published = {
        name: {p for row in rows if holds(row, name) for p in _periods(row)}
        for name in parts
    }
    if all(_all_matched(part, published[name]) for name, part in parts.items()):
        values = {
            (name, period): point.get("value")
            for name, part in parts.items()
            for point in part["points"]
            for period in _periods(point)
        }
        out["observations"] = [
            {
                **row,
                "transformed": {
                    name: next(
                        (values[name, p] for p in _periods(row) if (name, p) in values),
                        None,
                    )
                    for name in parts
                    if holds(row, name)
                },
            }
            for row in rows
        ]
        return out
    # Quarters or years made of months: the computed periods are the rows.
    if one:
        out["observations"] = [
            {
                "ref_date": point.get("ref_date"),
                "transformed": {k: v for k, v in point.items() if k != "ref_date"},
            }
            for point in computed["points"]
        ]
        return out
    dates: dict[Any, Record] = {}
    for name, part in parts.items():
        for point in part["points"]:
            dates.setdefault(point["ref_date"], {})[name] = point.get("value")
    out["observations"] = [
        {"ref_date": day, "transformed": dates[day]} for day in sorted(dates)
    ]
    return out


def with_computed_values(payload: Any) -> Any:
    """The payload with the values of `transform` or `frequency` on its rows.

    The server states them apart from the published ones, in `transformed.points`,
    which the row rule would write as text. Each goes on its published row, as
    `transformed.value` (or `transformed.<series code>` for the Bank's series),
    and `value` stays as published. Quarters or years combined from shorter periods
    have no published row: they are the rows then, without a published `value`.
    """
    if not isinstance(payload, dict):
        return payload
    series = payload.get("series")
    if isinstance(series, list) and _is_record_list(series):
        payload = {**payload, "series": [_with_computed(item) for item in series]}
    return _with_computed(payload)


def _number_repeats(names: list[str]) -> list[str]:
    """The names, with a repeated one given the first free number from 2."""
    taken: set[str] = set()
    out: list[str] = []
    for name in names:
        candidate, suffix = name, 2
        while candidate in taken:
            candidate = f"{name}_{suffix}"
            suffix += 1
        taken.add(candidate)
        out.append(candidate)
    return out


def _is_record_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(v, dict) for v in value)
    )


def _is_query_table(node: Any) -> bool:
    """Whether an object holds a query result: its column names once, each row as cells.

    `rows` may be empty: the query then matched nothing.
    """
    if not isinstance(node, dict):
        return False
    columns, rows = node.get("columns"), node.get("rows")
    return (
        isinstance(columns, list)
        and bool(columns)
        and all(isinstance(name, str) for name in columns)
        and isinstance(rows, list)
        and all(isinstance(row, list) and len(row) == len(columns) for row in rows)
    )


def _query_table(payload: Any) -> Record | None:
    """The query result with most rows in the payload or up to two levels inside it.

    The first met wins a tie, the outer levels first.
    """
    found: list[Record] = []
    frontier: list[Any] = [payload]
    for _ in range(3):
        nodes = [node for node in frontier if isinstance(node, dict)]
        found += [node for node in nodes if _is_query_table(node)]
        frontier = [
            v for node in nodes for k, v in node.items() if k not in _NOT_SEARCHED
        ]
    return max(found, key=lambda table: len(table["rows"]), default=None)


def _record_lists(payload: Any) -> list[list[Record]]:
    """Every list of objects in the payload, three levels deep, _NOT_SEARCHED aside."""
    found: list[list[Record]] = []
    frontier: list[Any] = [payload]
    for _ in range(4):
        next_frontier: list[Any] = []
        for node in frontier:
            if _is_record_list(node):
                found.append(node)
            elif isinstance(node, dict):
                next_frontier += [v for k, v in node.items() if k not in _NOT_SEARCHED]
        frontier = next_frontier
    return found


def _flatten(record: Record, prefix: str = "") -> Record:
    """Nested objects become dotted names; lists become text."""
    flat: Record = {}
    for key, value in record.items():
        if key == "provenance":
            continue
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            flat.update(_flatten(value, f"{name}."))
        elif isinstance(value, list):
            scalar = all(not isinstance(v, dict | list) for v in value)
            flat[name] = (
                "; ".join("" if v is None else str(v) for v in value)
                if scalar
                else json.dumps(value, ensure_ascii=False, default=str)
            )
        else:
            flat[name] = value
    return flat


def _holds(node: Any, best: list[Record]) -> bool:
    if node is best:
        return True
    if isinstance(node, dict):
        return any(_holds(v, best) for k, v in node.items() if k != "provenance")
    return False


def _left_out(node: Any, best: list[Record], prefix: str = "") -> Record:
    """The result's fields outside the rows, by dotted name.

    `failed` (the series the source refused, with the reasons) is kept whole;
    any other list or object is named only.
    """
    left: Record = {}
    if not isinstance(node, dict):
        return left
    for key, value in node.items():
        name = f"{prefix}{key}"
        if key == "provenance" or value is best:
            continue
        if key == "columns" and _is_query_table(node):
            continue  # the rows hold the names
        if key == "failed":
            left[name] = value
        elif isinstance(value, dict) and _holds(value, best):
            left.update(_left_out(value, best, f"{name}."))
        elif isinstance(value, dict):
            left[name] = "[object]"
        elif isinstance(value, list):
            left[name] = "[list]"
        else:
            left[name] = value
    return left


# The names tools give the list that is the data, whatever describes it beside it (its
# columns, flags, files or series), best first.
_TABLES = (
    "rows",
    "records",
    "observations",
    "ranked",
    "awards",
    "projects",
    "occurrences",
    "candidates",
    "groups",
    "averages",
)


def _main_list(payload: Any, lists: list[list[Record]]) -> list[Record] | None:
    """The list the result names as its data, else its longest list of objects.

    Until 2026-12-25 a short result lost to the longer list that describes it: two rows
    of a dataset came back as its twelve column descriptions. A named list that is empty
    means that nothing was found.
    """
    named = payload if isinstance(payload, dict) else {}
    for name in _TABLES:
        rows = named.get(name)
        if isinstance(rows, list) and _is_record_list(rows):
            return rows
    by_series = _is_record_list(named.get("series"))
    if any(
        named.get(n) == [] for n in _TABLES[:3] if n != "observations" or not by_series
    ):
        return []
    return max(lists, key=len, default=None)


def _unwrapped(payload: Any) -> Any:
    """The result itself, with a sheet's `header` and rows of cells as a query result.

    FastMCP wraps a list result under "result". A cell without a heading is column_N,
    and a short row is filled with blanks.
    """
    if not isinstance(payload, dict):
        return payload
    if isinstance(payload.get("result"), list):
        return payload["result"]
    cells = payload.get("cells")
    if (
        payload.get("rows") == []
        and isinstance(cells, list)
        and cells
        and all(isinstance(row, list) for row in cells)
    ):
        # A static ISQ table: its lines are `cells`, and none of them is the heading.
        payload = {k: v for k, v in payload.items() if k not in ("cells", "columns")}
        payload |= {"rows": cells, "header": [None]}
    rows, above = payload.get("rows"), payload.get("header_rows")
    header = payload.get("header") or (
        above[-1] if isinstance(above, list) and above else None
    )
    if (
        payload.get("columns")
        or not isinstance(header, list)
        or not isinstance(rows, list)
    ):
        return payload
    if not all(isinstance(row, list) for row in rows):
        return payload
    width = max(map(len, [header, *rows]))
    names = [str(name or f"column_{i}") for i, name in enumerate(header, 1)]
    names += [f"column_{i}" for i in range(len(header) + 1, width + 1)]
    kept = {k: v for k, v in payload.items() if k not in ("header", "header_rows")}
    filled = [row + [None] * (width - len(row)) for row in rows]
    return {**kept, "columns": names, "rows": filled}


def rows_and_left_out(payload: Any) -> tuple[list[Record], Record]:
    """The table a result holds and what it leaves out.

    A query result (`columns` with `rows` as lists of cells) is the table when there
    is one, else the result's `rows`, else its largest list of objects. When each object holds its own list of
    objects (a series and its observations), every inner object is one row carrying
    the outer object's other fields; an outer object without any keeps one row. A
    result whose only filled list is `failed` has no rows.
    """
    payload = _unwrapped(payload)
    table = _query_table(payload)
    main = _main_list(payload, _record_lists(payload)) if table is None else None
    if table is not None:
        # A query result is the data, however long the lists beside it, and even empty.
        source = table["rows"]
        names = _number_repeats(table["columns"])
        best = [dict(zip(names, row, strict=True)) for row in source]
    elif main is not None:
        source = best = main
    elif not isinstance(payload, dict):
        return [], {}
    elif _is_record_list(payload.get("failed")):
        # The source refused every series: there is no row, and `failed` says why.
        return [], _left_out(payload, [])
    else:
        single = {k: v for k, v in payload.items() if k != "provenance"}
        return ([_flatten(single)] if single else []), {}
    left = _left_out(payload, source)
    # Any object may hold the inner list: the first series can be the empty one.
    child_keys = list(
        dict.fromkeys(k for row in best for k, v in row.items() if _is_record_list(v))
    )
    if not child_keys:
        return [_flatten(row) for row in best], left

    def children(row: Record, key: str) -> list[Record]:
        return row[key] if _is_record_list(row.get(key)) else []

    key = max(child_keys, key=lambda k: sum(len(children(row, k)) for row in best))
    outers = [
        _flatten({k: v for k, v in parent.items() if k != key}) for parent in best
    ]
    taken = {name for outer in outers for name in outer}
    rows: list[Record] = []
    for parent, outer in zip(best, outers, strict=True):
        inner = [
            # An inner field that shares an outer field's name is told apart by its list.
            {f"{key}.{k}" if k in taken else k: v for k, v in _flatten(child).items()}
            for child in children(parent, key)
        ]
        # An object with no inner rows keeps one row, so the series stays visible.
        rows += [{**outer, **child} for child in inner] or [outer]
    return rows, left


# Inner lists that are the data of their parent: a repeated parent is what is wanted.
_DATA_LISTS = {"observations", "values", "points", "data", "rows", "series"}


def repeated_text(payload: Any) -> str | None:
    """The warning that a figure of the outer objects is on several rows, or None.

    An award listed once per co-applicant has its amount on each of those rows: a sum
    counts it that many times.
    """
    payload = _unwrapped(payload)
    lists = _record_lists(payload) if _query_table(payload) is None else []
    best = _main_list(payload, lists)
    if not best:
        return None
    sizes: dict[str, int] = {}
    for row in best:
        for key, value in row.items():
            if _is_record_list(value):
                sizes[key] = sizes.get(key, 0) + len(value)
    if not sizes:
        return None
    key = max(sizes, key=lambda k: sizes[k])
    figures = [
        name
        for name in dict.fromkeys(k for row in best for k in row)
        if any(
            isinstance(row.get(name), int | float)
            and not isinstance(row[name], bool)
            and _is_record_list(row.get(key))
            and len(row[key]) > 1
            for row in best
        )
    ]
    if key in _DATA_LISTS or not figures:
        return None
    return (
        f"Each of the {len(best)} items has one row per entry of its `{key}`, so its own "
        f"figures ({', '.join(figures[:3])}) repeat: keep one row per item before a sum."
    )


def column_names(payload: Any, rows: list[Record]) -> list[str]:
    """The rows' field names in first-seen order; a query without rows still has them."""
    table = _query_table(_unwrapped(payload)) if not rows else None
    if table is not None:
        return _number_repeats(table["columns"])
    return list(dict.fromkeys(name for row in rows for name in row))


def clean_name(name: str) -> str:
    """snake_case, ASCII only, as janitor::clean_names does."""
    plain = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    split = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", plain)
    return re.sub(r"[^0-9a-z]+", "_", split.lower()).strip("_") or "x"


def clean_names(names: list[str]) -> list[str]:
    """clean_name for each, with names that clean alike numbered."""
    return _number_repeats([clean_name(name) for name in names])


def provenance(payload: Any) -> Record:
    """The result's provenance, or its first item's for a list result."""
    if isinstance(payload, dict) and isinstance(payload.get("result"), list):
        payload = payload["result"]
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        payload = payload[0]
    found = payload.get("provenance") if isinstance(payload, dict) else None
    return found if isinstance(found, dict) else {}


# The fields that say rows were cut, as the server's result models name them. A flag
# decides alone; without one, the count of matches is compared with the rows returned.
_CUT_FLAGS = (
    "truncated",
    "has_more",
    "more_groups",
    "more_hits",
    "exceeded_transfer_limit",
)
_MATCHED = (
    "matching_rows",
    "total_matched",
    "total_matches",
    "total_matching",
    "rows_matched",
    "records_matched",
    "number_matched",
    "matched_count",
    "reports_matched",
    "total_count",
    "total_rows",
)
_RETURNED = (
    "returned_count",
    "returned",
    "rows_returned",
    "records_returned",
    "number_returned",
)


# False when the server stopped before the end of the source, or a period asked for is
# not published: what is missing is not in its counts.
_COMPLETE = ("complete", "scan_complete")


# The server's words for rows it left out, in either language, as the Stata client
# reads them: a full result trimmed to the response budget says so only in `limits`.
_TRIMMED = re.compile(
    r"Trimmed to fit|Returned the most recent|cut at|Réponse réduite|Seules les",
    re.IGNORECASE,
)


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _cut_text(payload: Record) -> str | None:
    """How the result says that rows were cut, or None when it does not."""
    flags = [name for name in _CUT_FLAGS if isinstance(payload.get(name), bool)]
    if flags:
        cut = [name for name in flags if payload[name]]
        return f"The server cut the result ({cut[0]} is true)." if cut else None
    matched = [payload[name] for name in _MATCHED if _is_count(payload.get(name))]
    returned = [payload[name] for name in _RETURNED if _is_count(payload.get(name))]
    if not returned and isinstance(payload.get("rows"), list):
        returned = [len(payload["rows"])]
    if matched and returned and returned[0] < matched[0]:
        return f"{returned[0]} of {matched[0]} rows returned."
    return None


def warning_text(payload: Any, *, empty: bool = False) -> str | None:
    """What the caller must know of a partial result: refused series and cut rows.

    None when the server refused nothing and cut nothing. `provenance.limits` alone
    is no reason to warn: it can state a tool's standing caps. It is quoted when rows
    were cut or not read, and when the result has no rows (`empty`): it can then say
    which argument is missing, such as a workbook's sheet.
    """
    if not isinstance(payload, dict):
        return None
    parts: list[str] = []
    failed = payload.get("failed")
    if isinstance(failed, list) and _is_record_list(failed):
        named = []
        for item in failed[:5]:
            which = " ".join(f"{k} {v}" for k, v in item.items() if k != "reason")
            named.append(f"{which}: {item.get('reason', 'no reason given')}")
        more = f"; and {len(failed) - 5} more" if len(failed) > 5 else ""
        parts.append(f"{len(failed)} series not returned ({'; '.join(named)}{more}).")
    source = provenance(payload)
    cut = _cut_text(payload)
    said = [cut] if cut else []
    if not cut and _TRIMMED.search(str(source.get("limits") or "")):
        said.append("The server cut the result.")
    unread = [name for name in _COMPLETE if payload.get(name) is False]
    if unread:
        said.append(
            f"The result does not cover all that was asked for ({unread[0]} is false)."
        )
        if source.get("coverage"):
            said.append(f"Coverage: {source['coverage']}")
    if empty and not parts and not said and source.get("limits"):
        said.append("No rows returned.")
    if said and source.get("limits"):
        said.append(f"Limits: {source['limits']}")
    return " ".join(parts + said) or None


def citations(payload: Any) -> list[str]:
    """Each distinct `citation` string in the result, else one built from provenance."""
    # A deque, breadth first: list.pop(0) made this quadratic (87 s for 200 series
    # of 500 observations); a set keeps the duplicate check constant time.
    found: list[str] = []
    seen: set[str] = set()
    queue: deque[Any] = deque([payload])
    while queue:
        node = queue.popleft()
        if isinstance(node, dict):
            value = node.get("citation")
            if isinstance(value, str) and value not in seen:
                seen.add(value)
                found.append(value)
            queue.extend(node.values())
        elif isinstance(node, list):
            queue.extend(node)
    if found:
        return found
    source = provenance(payload)
    if not source:
        return []
    parts = [f"Source: {source.get('source', 'unknown')}."]
    if source.get("url"):
        parts.append(str(source["url"]))
    if source.get("queried_at"):
        parts.append(f"(queried {source['queried_at']})")
    return [" ".join(parts)]
