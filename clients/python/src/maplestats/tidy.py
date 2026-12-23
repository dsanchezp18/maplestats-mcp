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


def _keyed_rows(node: Any, depth: int = 3) -> Any:
    """The payload with each `columns` and `rows` pair as rows keyed by column name.

    A query result (wds_query_series, eurostat_query_dataset) sends its column
    names once and each row as a list of cells. `columns` is dropped, since the
    rows then hold it. Only objects whose fields _record_lists reads are changed.
    """
    if not isinstance(node, dict) or depth == 0:
        return node
    columns, rows = node.get("columns"), node.get("rows")
    if (
        isinstance(columns, list)
        and columns
        and all(isinstance(name, str) for name in columns)
        and isinstance(rows, list)
        and rows
        and all(isinstance(row, list) and len(row) == len(columns) for row in rows)
    ):
        names = _number_repeats(columns)
        keyed = [dict(zip(names, row, strict=True)) for row in rows]
        node = {
            k: keyed if k == "rows" else v for k, v in node.items() if k != "columns"
        }
    return {
        k: v if k in _NOT_SEARCHED else _keyed_rows(v, depth - 1)
        for k, v in node.items()
    }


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


def rows_and_left_out(payload: Any) -> tuple[list[Record], Record]:
    """The table a result holds (its largest list of objects) and what it leaves out.

    When each object holds its own list of objects (a series and its
    observations), every inner object is one row carrying the outer
    object's other fields; an outer object without any keeps one row. A
    `columns` list with `rows` as lists of cells is read as objects first.
    """
    if isinstance(payload, dict) and isinstance(payload.get("result"), list):
        payload = payload["result"]
    payload = _keyed_rows(payload)
    lists = _record_lists(payload)
    if not lists:
        if isinstance(payload, dict):
            single = {k: v for k, v in payload.items() if k != "provenance"}
            return ([_flatten(single)] if single else []), {}
        return [], {}
    best = max(lists, key=len)
    left = _left_out(payload, best)
    # Any object may hold the inner list: the first series can be the empty one.
    child_keys = list(
        dict.fromkeys(k for row in best for k, v in row.items() if _is_record_list(v))
    )
    if not child_keys:
        return [_flatten(row) for row in best], left

    def children(row: Record, key: str) -> list[Record]:
        return row[key] if _is_record_list(row.get(key)) else []

    key = max(child_keys, key=lambda k: sum(len(children(row, k)) for row in best))
    rows: list[Record] = []
    for parent in best:
        outer = _flatten({k: v for k, v in parent.items() if k != key})
        # An object with no inner rows keeps one row, so the series stays visible.
        rows += [{**outer, **_flatten(child)} for child in children(parent, key)] or [
            outer
        ]
    return rows, left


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


def warning_text(payload: Any) -> str | None:
    """What the caller must know of a partial result: refused series and limits.

    None when the server refused nothing and stated no limit.
    """
    parts: list[str] = []
    failed = (payload.get("failed") or []) if isinstance(payload, dict) else []
    if _is_record_list(failed):
        named = []
        for item in failed[:5]:
            which = " ".join(f"{k} {v}" for k, v in item.items() if k != "reason")
            named.append(f"{which}: {item.get('reason', 'no reason given')}")
        more = f"; and {len(failed) - 5} more" if len(failed) > 5 else ""
        parts.append(f"{len(failed)} series not returned ({'; '.join(named)}{more}).")
    limits = provenance(payload).get("limits")
    if limits:
        parts.append(f"Limits: {limits}")
    return " ".join(parts) or None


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
