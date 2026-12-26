"""Recording truncation in `provenance.limits`, and keeping responses a sane size.

Several tools returned hundreds of kilobytes (a few, megabytes) by
default, which crowds out everything else in a model's context. The
rule now: a small default, a hard maximum, and when rows are dropped,
`provenance.limits` says so in one sentence with how many there were
and how to get the rest. `truncation_note` writes that sentence the same
way for every module; `fit_to_budget` trims a list to a byte budget when
a row count alone cannot bound the size (rows with geometry or long
text); `join_limits` merges several notes into the one `limits` string.
"""

from __future__ import annotations

import itertools
import json
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import pydantic_core
from pydantic import BaseModel

# Default byte budget for one tool response's data rows. About 200 KB of
# JSON is still several thousand short rows, and leaves room in a model's
# context for the rest of the conversation.
DEFAULT_MAX_BYTES = 200_000

Order = Literal["first", "latest", "top"]

_ORDER_TEXT = {
    "first": "the first",
    "latest": "the most recent",
    "top": "the top",
}


def truncation_note(
    *,
    returned: int,
    total: int | None,
    unit: str = "rows",
    order: Order = "first",
    how_to_get_more: str | None = None,
) -> str | None:
    """One sentence saying what was cut, or None when nothing was.

    `total` may be None when the source does not say how many there are
    but more exist (a page came back full); pass `returned + 1` or more
    in that case only if you know there are more.
    """
    if total is not None and returned >= total:
        return None
    count = f"{total:,}" if total is not None else "more"
    note = f"Returned {_ORDER_TEXT[order]} {returned:,} of {count} {unit}"
    note += "." if not how_to_get_more else f"; {how_to_get_more.rstrip('.')}."
    return note


def join_limits(*parts: str | None) -> str | None:
    """Join the non-empty notes into one `limits` string (None when there are none)."""
    kept = [part.strip().rstrip(".") + "." for part in parts if part and part.strip()]
    return " ".join(kept) or None


def _size(item: Any) -> int:
    if isinstance(item, BaseModel):
        return len(item.model_dump_json())
    return len(json.dumps(item, default=str))


def fit_to_budget[T](
    items: Sequence[T],
    max_bytes: int = DEFAULT_MAX_BYTES,
    size: Callable[[T], int] = _size,
) -> list[T]:
    """The longest prefix of `items` whose serialised size stays within `max_bytes`.

    Always keeps at least one item, so a single oversized row still
    comes back (with the truncation recorded by the caller) rather than
    an empty result that reads as "no data".
    """
    kept: list[T] = []
    used = 0
    for item in items:
        used += size(item) + 1
        if kept and used > max_bytes:
            break
        kept.append(item)
    return kept


# Server-wide budget -----------------------------------------------------------
#
# fit_to_budget above bounds the rows a module knows about. Some tools have no
# bound at all, and a module's own cap is set per tool; trim_payload is the last
# line, applied to every tool's serialised result by
# shared/response_budget.py.

# Lists under these keys are geometry (GeoJSON coordinates, rings of points):
# keeping a prefix of one would draw a different shape, not a shorter list.
# `_geometry` is where arcgis_hub_query_feature_layer puts a row's Esri JSON geometry
# (rings, paths or points), since a row's own fields may be called `geometry`. Left out of
# this set until 2026-11-17, a result over the budget lost first the y of every vertex and
# then the end of every ring (live, on Ontario GeoHub, Manitoba and Niagara Region
# layers); with it here the rows are dropped whole and the note says so.
_UNTRIMMABLE_KEYS = frozenset(
    {"provenance", "geometry", "_geometry", "coordinates", "geometries", "bbox"}
)

# Sibling fields that count the rows of the list beside them; updated when that
# list is trimmed so the result does not say 5,000 next to 1,200 rows.
_COUNT_KEYS = ("returned_count", "returned")

# Date fields of time-series rows. A series listed oldest first keeps its most
# recent rows instead of its first: the latest values are what was asked for
# (WDS observations come back in ascending ref_period, confirmed live).
_PERIOD_KEYS = ("ref_period", "reference_period", "ref_date", "period", "date", "time_period")


def _ascending_by_period(items: list[Any]) -> bool:
    """Whether the rows run from the oldest period to the latest, never going back.

    The first and last rows alone were compared until 2026-12-25: rows listed series by
    series passed, and the cut "to the most recent" dropped every country before Portugal.
    """
    periods = _periods(items)
    return (
        periods is not None
        and periods[0] < periods[-1]
        and all(a <= b for a, b in itertools.pairwise(periods))
    )


def _periods(items: list[Any]) -> list[str] | None:
    """The rows' periods, None unless every row has one under the same field."""
    if not all(isinstance(item, dict) for item in items):
        return None
    for key in _PERIOD_KEYS:
        periods = [item.get(key) for item in items]
        if all(isinstance(p, str) for p in periods):
            return periods
    return None


# Fields that say which series a row of a flat table belongs to.
_SERIES_KEYS = ("series_key", "vector_id", "series_id", "coordinate", "series")


def _series_runs(items: list[Any]) -> list[list[Any]] | None:
    """The rows of a flat table split by series, each oldest first; None for anything else."""
    if _periods(items) is None:
        return None
    for key in _SERIES_KEYS:
        if not all(isinstance(item.get(key), str | int) for item in items):
            continue
        runs = [list(rows) for _, rows in itertools.groupby(items, key=lambda r: r[key])]
        if 1 < len(runs) == len({run[0][key] for run in runs}) and all(
            len(run) == 1 or _ascending_by_period(run) for run in runs
        ):
            return runs
    return None


def _latest_of_each(runs: list[list[Any]], max_bytes: int) -> tuple[list[Any], int]:
    """(rows, rows per series): the same number of latest rows of every series.

    0 rows per series when not even one each fits: the latest row of the first series.
    """
    low, high = 0, max(len(run) for run in runs)
    while low < high:
        middle = (low + high + 1) // 2
        if json_size([row for run in runs for row in run[-middle:]]) <= max_bytes:
            low = middle
        else:
            high = middle - 1
    if low:
        return [row for run in runs for row in run[-low:]], low
    return fit_to_budget([run[-1] for run in runs], max_bytes, size=json_size), 0


def response_max_bytes() -> int:
    """The byte budget for one tool result: MAPLE_RESPONSE_MAX_BYTES, default 200,000.

    Below 10,000 bytes the provenance alone would not fit, so smaller
    values are raised to that.
    """
    raw = os.environ.get("MAPLE_RESPONSE_MAX_BYTES", "").strip()
    try:
        value = int(raw) if raw else DEFAULT_MAX_BYTES
    except ValueError:
        value = DEFAULT_MAX_BYTES
    return max(10_000, value)


def json_size(value: Any) -> int:
    """Bytes of `value` as compact JSON, as FastMCP sends it."""
    return len(pydantic_core.to_json(value, fallback=str))


@dataclass
class _Found:
    pattern: str  # the path with list indices as [*]
    paths: list[str] = field(default_factory=list)
    lists: list[list[Any]] = field(default_factory=list)
    parents: list[dict[str, Any] | None] = field(default_factory=list)
    sizes: list[int] = field(default_factory=list)

    @property
    def size(self) -> int:
        return sum(self.sizes)


def _collect(
    node: Any,
    path: str,
    pattern: str,
    parent: dict[str, Any] | None,
    found: dict[str, _Found],
) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _UNTRIMMABLE_KEYS or not isinstance(value, dict | list):
                continue
            sub = f"{path}.{key}" if path else str(key)
            sub_pattern = f"{pattern}.{key}" if pattern else str(key)
            _collect(value, sub, sub_pattern, node, found)
    elif isinstance(node, list):
        if len(node) > 1:
            group = found.setdefault(pattern, _Found(pattern))
            group.paths.append(path)
            group.lists.append(node)
            group.parents.append(parent)
            group.sizes.append(json_size(node))
        for index, item in enumerate(node):
            # A list inside a list is a table row (a SQL result's, a preview's): cut
            # short, its cells no longer match the header, so rows are only cut whole.
            if isinstance(item, dict):
                _collect(item, f"{path}[{index}]", f"{pattern}[*]", None, found)


def _pick(found: dict[str, _Found]) -> _Found | None:
    """The largest group of lists, or the part of it that holds most of its bytes.

    `series` (three series) is larger than `series[*].observations`, but
    trimming observations in each keeps every series the caller asked for;
    so descend while one group inside holds at least half the bytes.
    """
    if not found:
        return None
    best = max(found.values(), key=lambda group: group.size)
    while True:
        inner = [
            group
            for group in found.values()
            if group.pattern.startswith(best.pattern + "[*]") and group.size * 2 >= best.size
        ]
        if not inner:
            return best
        best = max(inner, key=lambda group: group.size)


def _ceiling(sizes: list[int], target: int) -> float:
    """The largest per-list size C with sum(min(size, C)) <= target.

    The lists of a group share the cut from the top: a dimension with 300
    members loses members before one with three loses any.
    """
    remaining = max(0, target)
    ordered = sorted(sizes)
    for index, size in enumerate(ordered):
        left = len(ordered) - index
        if size * left > remaining:
            return remaining / left
        remaining -= size
    return float("inf")


@dataclass
class Trimmed:
    """One group of lists trimmed: where, and how many items were kept of how many."""

    pattern: str
    kept: int
    total: int
    lists: int
    latest: bool = False  # the most recent rows were kept, not the first
    # A flat table of several series: the latest rows kept of each (0: one row of the
    # first `series_kept` series only).
    per_series: int | None = None
    series_kept: int = 0
    series_total: int = 0


def trim_payload(payload: dict[str, Any], max_bytes: int, reserve: int = 0) -> list[Trimmed]:
    """Trim the largest lists in `payload`, in place, until it fits `max_bytes`.

    Each round keeps a prefix of the largest group of lists (the same
    field in every item of a parent list counts as one group, trimmed in
    proportion), so the payload stays valid against its schema: only list
    lengths change. `reserve` is room kept for the note the caller adds.
    Returns what was trimmed, empty when the payload already fits.
    Geometry and provenance are never cut.
    """
    trimmed: list[Trimmed] = []
    budget = max_bytes - reserve
    for _ in range(12):
        total = json_size(payload)
        if total <= budget:
            break
        found: dict[str, _Found] = {}
        _collect(payload, "", "", None, found)
        group = _pick(found)
        if group is None:
            break
        ceiling = _ceiling(group.sizes, group.size - (total - budget))
        kept = original = 0
        latest = False
        cut = Trimmed(group.pattern, 0, 0, len(group.lists))
        for items, parent, size in zip(group.lists, group.parents, group.sizes, strict=True):
            allowed = int(min(size, ceiling))
            tail = _ascending_by_period(items)
            latest = latest or tail
            runs = None if tail or len(group.lists) > 1 else _series_runs(items)
            if runs is not None and allowed < size:
                keep, cut.per_series = _latest_of_each(runs, allowed)
                cut.series_total = len(runs)
                cut.series_kept = len(runs) if cut.per_series else len(keep)
            else:
                keep = fit_to_budget(items[::-1] if tail else items, allowed, size=json_size)
            original += len(items)
            kept += len(keep)
            if parent is not None:
                for key in _COUNT_KEYS:
                    if parent.get(key) == len(items) and not isinstance(parent[key], bool):
                        parent[key] = len(keep)
                if parent.get("truncated") is False:
                    parent["truncated"] = True
            if cut.per_series is not None:
                items[:] = keep
            elif tail:
                del items[: len(items) - len(keep)]
            else:
                del items[len(keep) :]
        if kept == original:  # every list already down to one item
            break
        cut.kept, cut.total, cut.latest = kept, original, latest
        trimmed.append(cut)
    return trimmed
