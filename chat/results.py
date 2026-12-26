# ============================================================
# MapleStats chat demo: data and sources behind an answer
# Author: Daniel Sanchez
# Purpose: Turn the MCP tool results of one turn into the series, table rows and
#          sources the page draws under the answer. The numbers come from the
#          tool results, never from the model's text, so the chart and the table
#          show what the data server returned even when the answer misquotes it.
#          A series computed by the server (transform="yoy_pct_change" and the
#          like, in the result's `transformed` block) is drawn in its own unit,
#          with the formula in its notes; the published levels follow it.
# Inputs:  (tool name, structured result) pairs collected by either backend
#          It also lists the data calls behind the answer (tool name and
#          arguments), which the page's export buttons send back to repeat.
# Outputs: {"data": [series...], "series_total": n, "returned": [series...],
#          "sources": [source...]} and [call...]
# ============================================================

import csv
import io
import json
import re
from typing import Any

# A page that draws more than this is not a chat answer any more.
MAX_SERIES = 8
MAX_POINTS = 500


_JSON_NUMBER = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?")


def _cell(text: str) -> Any:
    if text == "":
        return None
    if _JSON_NUMBER.fullmatch(text):
        return json.loads(text)
    return text


def _csv_rows(block: dict[str, Any]) -> list[dict[str, Any]]:
    """Rows of a brief result's CSV block.

    A header name joins a nested value's keys with "." (values.FXUSDCAD); when a key
    itself holds a dot, the block's `columns` lists each column's keys instead. The
    block may also state once a column with one value in every row (`same`) and a
    label column that spells out a code column (`labels`: {"geo_label": {"of":
    "geo", "values": {"DE": "Germany"}}}); both go back into every row.
    """
    reader = csv.reader(io.StringIO(block["csv"]))
    header = next(reader, [])
    listed = block.get("columns")
    paths = (
        [[str(k) for k in c] for c in listed]
        if isinstance(listed, list) and len(listed) == len(header)
        else [name.split(".") for name in header]
    )
    same = block.get("same") if isinstance(block.get("same"), dict) else {}
    labels = block.get("labels") if isinstance(block.get("labels"), dict) else {}
    rows = []
    for record in reader:
        row: dict[str, Any] = {}
        texts = dict(zip(header, record, strict=False))
        cells = [(path, _cell(text)) for path, text in zip(paths, record, strict=False)]
        for name, spec in labels.items():
            if isinstance(spec, dict) and isinstance(spec.get("values"), dict):
                label = spec["values"].get(texts.get(str(spec.get("of")), ""))
                cells.append((name.split("."), label))
        cells += [(name.split("."), value) for name, value in same.items()]
        for path, value in cells:
            node = row
            for key in path[:-1]:
                node = node.setdefault(key, {})
            if value is not None or path[-1] == "value":
                node[path[-1]] = value
        rows.append(row)
    return rows


# A brief result states what every item of a list shares once, in `<list>_common`
# (a series' table, unit and citation); a citation shared but for the vector holds
# this slot for each series' own vector id.
_VECTOR_SLOT = "v{vector_id}"


def _fill_slots(value: Any, vector_id: Any) -> Any:
    if isinstance(value, str) and _VECTOR_SLOT in value and isinstance(vector_id, int):
        return value.replace(_VECTOR_SLOT, f"v{vector_id}")
    if isinstance(value, dict):
        return {k: _fill_slots(v, vector_id) for k, v in value.items()}
    return value


def _restore_common(node: dict[str, Any]) -> dict[str, Any]:
    """`node` with each `<list>_common` merged back into its list's items."""
    out = dict(node)
    for key in [k for k in out if k.endswith("_common")]:
        common, items = out[key], out.get(key[: -len("_common")])
        if not isinstance(common, dict) or not isinstance(items, list):
            continue
        merged = []
        for item in items:
            if not isinstance(item, dict):
                merged.append(item)
                continue
            whole = dict(item)
            for name, shared in common.items():
                shared = _fill_slots(shared, item.get("vector_id"))
                if isinstance(shared, dict) and isinstance(whole.get(name), dict):
                    whole[name] = {**shared, **whole[name]}
                elif name not in whole:
                    whole[name] = shared
            merged.append(whole)
        out[key[: -len("_common")]] = merged
        del out[key]
    return out


def expand_tables(node: Any) -> Any:
    """Brief results (the server's default) send six or more rows as one CSV text
    block, {"format": "csv", "rows": n, "csv": "..."}, and state what a list's items
    share once in `<list>_common`; this turns both back into what a full result has."""
    if (
        isinstance(node, dict)
        and node.get("format") == "csv"
        and isinstance(node.get("csv"), str)
    ):
        return _csv_rows(node)
    if isinstance(node, dict):
        return {k: expand_tables(v) for k, v in _restore_common(node).items()}
    if isinstance(node, list):
        return [expand_tables(v) for v in node]
    return node


_RELEASED = re.compile(r"Released (\d{4}-\d{2}-\d{2})|Diffusé le (\d{4}-\d{2}-\d{2})")


def _released(citation: Any) -> str:
    """The release date a citation states; a brief result keeps only the citation."""
    found = _RELEASED.search(citation) if isinstance(citation, str) else None
    return next((g for g in found.groups() if g), "") if found else ""


def parse_result(raw: Any) -> dict[str, Any] | None:
    """A tool result as a dict: structured content, or the JSON text FastMCP writes.

    Brief or full: CSV row blocks come back as lists of rows either way.
    """
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, RecursionError):
            return None
    if isinstance(raw, dict):
        return expand_tables(raw)
    return None


def text_of(content: Any) -> str:
    """Join the text blocks of an MCP tool result (SDK objects or plain dicts)."""
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        text = (
            block.get("text")
            if isinstance(block, dict)
            else getattr(block, "text", None)
        )
        if isinstance(text, str):
            parts.append(text)
    return "\n".join(parts)


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    return None


def _points(observations: Any) -> list[dict[str, Any]]:
    """[{period, value, status}] from WDS (ref_period) or SDMX (period) rows."""
    points = []
    for row in observations if isinstance(observations, list) else []:
        if not isinstance(row, dict):
            continue
        period = row.get("ref_period") or row.get("period")
        if not isinstance(period, str):
            continue
        # As published, like the answer quotes it; the scale label goes with the unit.
        value = _number(row.get("value"))
        status = row.get("status")
        points.append(
            {
                "period": period[:10],
                "value": value,
                "status": status
                if isinstance(status, str) and status != "normal"
                else None,
            }
        )
    points.sort(key=lambda p: p["period"])
    return points[-MAX_POINTS:]


# Labels for the transform the server applied (TransformedSeries.transform).
_TRANSFORM_LABELS = {
    "level": "level",
    "diff": "change from previous period",
    "pct_change": "% change from previous period",
    "yoy_diff": "change from a year earlier",
    "yoy_pct_change": "% change from a year earlier",
    "annualized_pct_change": "annualized % change",
    "index": "index",
    "moving_average": "moving average",
}
# Computed values in the series' own units keep its scale; percent changes and
# indexes do not depend on it.
_KEEPS_SCALE = {"level", "diff", "yoy_diff", "moving_average"}


def _transformed_points(block: dict[str, Any]) -> list[dict[str, Any]]:
    """[{period, value, status}] from TransformedSeries.points.

    ref_date (the first day of the period) is the period, like the published
    rows, so computed and published points share one time axis.
    """
    points = []
    for row in block.get("points") if isinstance(block.get("points"), list) else []:
        if not isinstance(row, dict):
            continue
        period = row.get("ref_date") or row.get("period")
        if not isinstance(period, str):
            continue
        points.append(
            {"period": period[:10], "value": _number(row.get("value")), "status": None}
        )
    points.sort(key=lambda p: p["period"])
    return points[-MAX_POINTS:]


def _with_transformed(level: dict[str, Any] | None, block: Any) -> list[dict[str, Any]]:
    """The computed series first, then the published levels as a companion.

    `level` is the entry built from the published values (its points may be
    empty, then it only lends its metadata), or None; `block` is the result's
    `transformed` value for this series. Without a usable block, the levels
    alone are returned, as before.
    """
    drawn = [level] if level and level["points"] else []
    if not isinstance(block, dict):
        return drawn
    points = _transformed_points(block)
    if not any(p["value"] is not None for p in points):
        return drawn
    applied = block.get("transform")
    label = _TRANSFORM_LABELS.get(str(applied), str(applied or "computed"))
    if applied == "level" and block.get("frequency"):
        label = f"{block['frequency']} {block.get('aggregation') or 'level'}"
    base = level or {}
    formula = block.get("formula")
    notes = [formula] if isinstance(formula, str) else []
    notes += [n for n in block.get("notes") or [] if isinstance(n, str)]
    computed = {
        **base,
        "title": f"{base.get('title') or 'Series'} ({label})",
        "unit": block.get("unit") if isinstance(block.get("unit"), str) else None,
        "scale": base.get("scale") if applied in _KEEPS_SCALE else None,
        "scale_factor": base.get("scale_factor") if applied in _KEEPS_SCALE else None,
        "frequency": block.get("frequency") or base.get("frequency"),
        "notes": notes + list(base.get("notes") or []),
        "caveats": list(base.get("caveats") or []),
        "points": points,
        "transform": str(applied or "computed"),
    }
    return [computed, *({**entry, "companion": True} for entry in drawn)]


def _series_entry(item: dict[str, Any], caveats: list[str]) -> dict[str, Any] | None:
    points = _points(item.get("observations"))
    if not points:
        return None
    context = item.get("context") if isinstance(item.get("context"), dict) else {}
    vector = item.get("vector_id")
    title = (
        context.get("series_title")
        or context.get("table_title")
        or (f"Vector v{vector}" if vector else "Series")
    )
    releases = [
        row.get("release_time")
        for row in item.get("observations") or []
        if isinstance(row, dict) and isinstance(row.get("release_time"), str)
    ]
    multipliers = [
        _number(row.get("scale_multiplier"))
        for row in item.get("observations") or []
        if isinstance(row, dict)
    ]
    return {
        "title": str(title).replace(";", " · "),
        "vector_id": f"v{vector}" if vector else None,
        "table_id": context.get("table_id"),
        "table_title": context.get("table_title"),
        "table_url": context.get("table_url"),
        "unit": context.get("unit"),
        "scale": context.get("scale")
        if context.get("scale") not in (None, "units", "unités")
        else None,
        "scale_factor": next((m for m in multipliers if m), None),
        "geography": context.get("geography"),
        "frequency": context.get("frequency"),
        # The date only: WDS release times are 8:30 a.m. Eastern, sent as UTC.
        "release": (
            max(releases)
            if releases
            else context.get("table_release_time") or _released(context.get("citation"))
        )[:10]
        or None,
        "notes": [n for n in context.get("notes") or [] if isinstance(n, str)],
        "caveats": caveats,
        "points": points,
    }


def _valet_series(payload: dict[str, Any], caveats: list[str]) -> list[dict[str, Any]]:
    """Bank of Canada Valet results: {series: {name: meta}, observations: [{ref_date, values}]}.

    With a transform, `transformed` maps each series name to its computed values.
    """
    found = []
    transformed = payload.get("transformed")
    transformed = transformed if isinstance(transformed, dict) else {}
    for name, meta in payload["series"].items():
        meta = meta if isinstance(meta, dict) else {}
        points = [
            {
                "period": row["ref_date"][:10],
                "value": _number(row["values"].get(name)),
                "status": None,
            }
            for row in payload.get("observations") or []
            if isinstance(row, dict)
            and isinstance(row.get("values"), dict)
            and isinstance(row.get("ref_date"), str)
        ]
        points.sort(key=lambda p: p["period"])
        level = {
            "title": meta.get("label") or name,
            "vector_id": name,
            "table_id": "Bank of Canada Valet",
            "table_title": meta.get("description"),
            "table_url": f"https://www.bankofcanada.ca/valet/observations/{name}",
            "unit": meta.get("unit"),
            "scale": None,
            "geography": "Canada",
            "frequency": meta.get("frequency"),
            "release": None,
            "notes": [],
            "caveats": caveats,
            "points": points[-MAX_POINTS:],
        }
        found.extend(_with_transformed(level, transformed.get(name)))
    return found


_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("january", "janvier"),
            ("february", "fevrier", "février"),
            ("march", "mars"),
            ("april", "avril"),
            ("may", "mai"),
            ("june", "juin"),
            ("july", "juillet"),
            ("august", "aout", "août"),
            ("september", "septembre"),
            ("october", "octobre"),
            ("november", "novembre"),
            ("december", "decembre", "décembre"),
        ),
        start=1,
    )
    for name in names
}


def _cmhc_period(label: Any) -> str | None:
    """ "2025 October" or "2025 octobre" as 2025-10-01, "2025" as 2025-01-01; else None."""
    if not isinstance(label, str):
        return None
    parts = label.strip().split()
    if not parts or not (len(parts[0]) == 4 and parts[0].isdigit()):
        return None
    if len(parts) == 1:
        return f"{parts[0]}-01-01"
    month = _MONTHS.get(parts[1].casefold()) if len(parts) == 2 else None
    return f"{parts[0]}-{month:02d}-01" if month else None


def _cmhc_series(payload: dict[str, Any], caveats: list[str]) -> list[dict[str, Any]]:
    """CMHC HMIP tables (cmhc_get_table_data) with row_field TIMESERIES: one series per column.

    A cross-tabulation (rows are provinces or centres, not periods) is left to the
    Sources tab: its rows are not a time axis to chart.
    """
    if payload.get("row_field") != "TIMESERIES":
        return []
    rows = [r for r in payload.get("rows") or [] if isinstance(r, dict)]
    periods = [_cmhc_period(r.get("period")) for r in rows]
    if not rows or None in periods:
        return []
    provenance = payload.get("provenance") or {}
    geography = payload.get("geography_name")
    measure = payload.get("category_level_2")
    found = []
    for column in payload.get("columns") or []:
        points = []
        for row, period in zip(rows, periods, strict=True):
            cell = (row.get("values") or {}).get(column)
            if not isinstance(cell, dict):
                continue
            value = _number(cell.get("value"))
            flag = cell.get("flag")
            points.append(
                {
                    "period": period,
                    "value": value,
                    # a-d are reliability grades; a missing value keeps its marker ("**").
                    "status": flag if value is None and isinstance(flag, str) else None,
                }
            )
        if not any(p["value"] is not None for p in points):
            continue
        points.sort(key=lambda p: p["period"])
        found.append(
            {
                "title": " · ".join(str(x) for x in (geography, measure, column) if x),
                "vector_id": None,
                "table_id": f"CMHC {payload.get('table_id')}",
                "table_title": payload.get("table_name"),
                "table_url": provenance.get("url"),
                "unit": measure,
                "scale": None,
                "geography": geography,
                "frequency": None,
                "release": None,
                "notes": [n for n in payload.get("notes") or [] if isinstance(n, str)][
                    :3
                ],
                "caveats": caveats,
                "points": points[-MAX_POINTS:],
            }
        )
    return found


# Columns of a wds_query_table result that name the period, and the ones that only
# identify or describe a row (they are never charted and never split a series).
_PERIOD_COLUMNS = ("ref_period", "ref_date", "period", "date", "year")
_ROW_ID_COLUMNS = {"vector_id", "product_id", "scale_multiplier", "decimals"}
_ROW_NOTE_COLUMNS = {"unit", "scale", "status", "symbol", "quality", "frequency"}
_PERIOD_TEXT = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")


def _query_table_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows of a SQL result as dicts: a brief result has already become dicts,
    a short one is a list of lists next to `columns`."""
    columns = [c for c in payload.get("columns") or [] if isinstance(c, str)]
    rows = []
    for row in payload.get("rows") or []:
        if isinstance(row, dict):
            rows.append(row)
        elif isinstance(row, list) and len(row) == len(columns):
            rows.append(dict(zip(columns, row, strict=True)))
    return rows


def _query_table_series(
    payload: dict[str, Any], caveats: list[str]
) -> list[dict[str, Any]]:
    """wds_query_table: a SQL result over one StatCan table, charted when it has a
    period column. Each numeric column becomes a series, split by the text columns
    (geography, industry) that name what a row is about. A result without periods
    (a ranking, a cross-section) is left to the Table and Sources tabs.
    """
    rows = _query_table_rows(payload)
    names = list(rows[0]) if rows else []
    period_name = next(
        (
            n
            for n in names
            if n in _PERIOD_COLUMNS
            and all(r.get(n) is None or _PERIOD_TEXT.match(str(r[n])) for r in rows)
        ),
        None,
    )
    if period_name is None:
        return []
    measures = [
        n
        for n in names
        if n != period_name
        and n not in _ROW_ID_COLUMNS
        and any(_number(r.get(n)) is not None for r in rows)
        and all(r.get(n) is None or _number(r.get(n)) is not None for r in rows)
    ]
    labels = [
        n
        for n in names
        if n not in (period_name, *measures, *_ROW_ID_COLUMNS, *_ROW_NOTE_COLUMNS)
    ]
    provenance = payload.get("provenance") or {}
    found = []
    for measure in measures:
        groups: dict[tuple[str, ...], list[dict[str, Any]]] = {}
        for row in rows:
            if row.get(period_name) is None:
                continue
            key = tuple(str(row.get(n)) for n in labels if row.get(n) is not None)
            groups.setdefault(key, []).append(row)
        for key, group in groups.items():
            points = [
                {
                    "period": str(r[period_name])[:10],
                    "value": _number(r.get(measure)),
                    "status": None,
                }
                for r in group
            ]
            points.sort(key=lambda p: p["period"])
            first = group[0]
            parts = [*key, *([measure] if len(measures) > 1 or not key else [])]
            found.append(
                {
                    "title": " · ".join(parts),
                    "vector_id": None,
                    "table_id": payload.get("table_id"),
                    "table_title": payload.get("table_title"),
                    "table_url": provenance.get("url"),
                    "unit": first.get("unit")
                    if isinstance(first.get("unit"), str)
                    else None,
                    "scale": None,
                    "geography": first.get("geography")
                    if isinstance(first.get("geography"), str)
                    else None,
                    "frequency": first.get("frequency")
                    if isinstance(first.get("frequency"), str)
                    else None,
                    "release": _released(payload.get("citation")) or None,
                    "notes": [
                        n for n in payload.get("warnings") or [] if isinstance(n, str)
                    ][:3],
                    "caveats": caveats,
                    "points": points[-MAX_POINTS:],
                }
            )
    return found


def series_in(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Every chartable series in one tool result (WDS, SDMX, Valet and CMHC shapes)."""
    provenance = (
        payload.get("provenance") if isinstance(payload.get("provenance"), dict) else {}
    )
    caveats = [c for c in provenance.get("caveats") or [] if isinstance(c, str)]
    if isinstance(payload.get("series"), dict):
        return _valet_series(payload, caveats)
    if isinstance(payload.get("rows"), list) and "columns" in payload:
        if "dimension_columns" in payload:
            return _query_table_series(payload, caveats)
        return _cmhc_series(payload, caveats)
    items = (
        payload.get("series") if isinstance(payload.get("series"), list) else [payload]
    )
    found = []
    for item in items:
        if isinstance(item, dict):
            found.extend(
                _with_transformed(_series_entry(item, caveats), item.get("transformed"))
            )
    return found


def source_of(tool: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    """The publisher, URL, date and licence of any tool result that carries provenance."""
    provenance = payload.get("provenance")
    if not isinstance(provenance, dict) or not isinstance(provenance.get("url"), str):
        return None
    return {
        "tool": tool,
        "source": provenance.get("source"),
        "url": provenance["url"],
        "as_of": provenance.get("as_of"),
        "licence": provenance.get("licence"),
    }


# Calls the "Get the code" and "Download Excel" buttons can repeat: data calls only.
# Discovery tools return plans and tool lists, and the reproduce tools are what the
# buttons call, so none of them is offered.
NOT_REPRODUCIBLE = {
    "plan_query",
    "search_tools",
    "call_tool",
    "check_answer",
    "reproduce_code",
    "reproduce_workbook",
}
MAX_CALLS = 8


def calls_behind(calls: list[tuple[dict[str, Any], Any]]) -> list[dict[str, Any]]:
    """The data calls behind one turn, as {name, arguments}, for the export buttons.

    `calls` holds (described call, raw result) pairs for every call that succeeded.
    A call is kept when its result carries provenance with a URL (the same test as
    the Sources tab), so a call that returned no data is not offered. A call made
    twice with the same arguments is kept once, at its last place.
    """
    kept: dict[str, dict[str, Any]] = {}
    for call, raw in calls:
        name = call.get("name")
        arguments = call.get("arguments")
        if not isinstance(name, str) or name in NOT_REPRODUCIBLE:
            continue
        arguments = arguments if isinstance(arguments, dict) else {}
        payload = parse_result(raw)
        if payload is None or source_of(name, payload) is None:
            continue
        key = name + json.dumps(arguments, sort_keys=True, default=str)
        kept.pop(key, None)
        kept[key] = {"name": name, "arguments": arguments}
    return list(kept.values())[-MAX_CALLS:]


def collect(calls: list[tuple[str, Any]]) -> dict[str, Any]:
    """Series and sources for one turn, from (tool name, raw result) pairs, in call order.

    Discovery tools (search_tools, plan_query) carry no provenance and add nothing.
    A series returned twice (the model re-fetched it) is kept once, at its last fetch.
    The published levels behind a computed series are kept only while there is
    room under MAX_SERIES; the computed series always come first. `data` holds the
    series the page draws, then the others marked `table_only`, as many as fit in the
    points a full chart may hold. `series_total` is how many the tools returned, and
    `returned` has them all, for the figure check (run_turn takes it out of the body).
    """
    data: dict[str, dict[str, Any]] = {}
    sources: dict[str, dict[str, Any]] = {}
    for tool, raw in calls:
        payload = parse_result(raw)
        if payload is None:
            continue
        for entry in series_in(payload):
            key = entry["vector_id"] or f"{entry['table_id']}:{entry['title']}"
            key += "|" + str(entry.get("transform") or "level")
            data.pop(key, None)
            data[key] = entry
        source = source_of(tool, payload)
        if source is not None:
            sources[source["url"] + "|" + tool] = source
    entries = list(data.values())
    returned = list(entries)
    # Drop companion levels, oldest first, until the rest fits.
    while len(entries) > MAX_SERIES and any(e.get("companion") for e in entries):
        entries.remove(next(e for e in entries if e.get("companion")))
    drawn = entries[-MAX_SERIES:]
    for entry in returned:
        entry.pop("companion", None)
    listed = list(drawn)
    room = MAX_SERIES * MAX_POINTS - sum(len(e["points"]) for e in drawn)
    for entry in returned:
        if any(entry is e for e in drawn):
            continue
        room -= len(entry["points"])
        if room < 0:
            break
        listed.append({**entry, "table_only": True})
    return {
        "data": listed,
        "series_total": len(returned),
        "returned": returned,
        "sources": list(sources.values()),
    }


# ---- Figure check ----

# A figure the answer states, with its unit word: "2.4%", "$2,305", "1.2 million".
_FIGURE = re.compile(
    r"(?<![\w.,/-])\$?"
    r"(?P<num>\d{1,3}(?:[,\u00a0\u202f ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
    r"(?P<unit>\s?%|\s(?:thousand|million|billion|mille|millions?|milliards?)\b)?",
    re.IGNORECASE,
)
_WORD_FACTORS = {
    "thousand": 1e3,
    "mille": 1e3,
    "million": 1e6,
    "millions": 1e6,
    "billion": 1e9,
    "milliard": 1e9,
    "milliards": 1e9,
}
# Used when the rows carry no scale_multiplier; the server writes the scale in the
# language of the call.
_SCALE_FACTORS = {
    "thousands": 1e3,
    "milliers": 1e3,
    "millions": 1e6,
    "billions": 1e9,
    "milliards": 1e9,
}
MAX_FIGURES = 12
# A percentage written in words after the number: "2.4 percent", "2,4 pour cent".
_PERCENT_WORD = re.compile(r"\s?(?:%|per\s?cent\b|pour\s?cent\b)", re.IGNORECASE)

# The periods an answer names: 2026-11, Q3 2026, T3 2026, 2026-Q3, November 2026,
# December 24, 2026, 24 décembre 2026. A bare "may" is the verb, not the month.
_ISO_PERIOD = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b")
_QUARTER = re.compile(
    r"\b[QT](?P<q1>[1-4])\s+(?P<y1>\d{4})\b|\b(?P<y2>\d{4})[- ][QT](?P<q2>[1-4])\b"
)
_MONTH_WORDS = "|".join(
    [m.capitalize() for m in _MONTHS] + [m for m in _MONTHS if m != "may"]
)
_MONTH_NAMED = re.compile(
    r"(?:\b(?P<d1>\d{1,2})(?:er)?\s+)?"
    rf"\b(?P<month>{_MONTH_WORDS})\b"
    r"(?:\s+(?P<d2>\d{1,2})\b,?)?(?:\s+(?P<year>\d{4})\b)?"
)

# Not figures: links (their table ids), table numbers (18-10-0004-01), vector ids
# (v41690973), periods, an index's base (2002=100, 201612=100) and the day of a date. In "In December
# 11 provinces" 11 is a count, so a day after its month needs a year or punctuation.
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_NOT_FIGURES = re.compile(
    r"https?://[^\s)]+"
    r"|\b\d{2}-\d{2}-\d{4}(?:-\d{2})?\b|\bv\d{4,}\b|\b\d{4}-\d{2}(?:-\d{2})?\b|\bQ[1-4]\b"
    r"|\b\d{4}(?:\d{2})?\s?=\s?100\b"
    rf"|(?<![\d.,]){_DAY}(?:er)?\s+(?:{_MONTH_WORDS})\b"
    rf"|\b(?:{_MONTH_WORDS})\s+{_DAY}(?=\s+\d{{4}}\b|[,.;:)](?!\d)|\s*$)",
)


def _parse_figure(text: str, french: bool) -> tuple[float, int]:
    """(value, decimals) of a figure's digits, in English or French notation."""
    grouped = re.search(r"[,\u00a0\u202f ]\d{3}", text) is not None
    clean = re.sub(r"[\u00a0\u202f ]", "", text)
    if french:
        clean = clean.replace(",", ".") if "," in clean else clean
        if clean.count(".") > 1:
            clean = clean.replace(".", "", clean.count(".") - 1)
    elif grouped or clean.count(",") > 1:
        clean = clean.replace(",", "")
    else:
        clean = clean.replace(",", ".")
    decimals = len(clean.split(".")[1]) if "." in clean else 0
    return float(clean), decimals


def _stated_figures(
    answer: str, french: bool
) -> list[tuple[str, float, int, float, bool]]:
    """(text as written, value, decimals, word factor, whether it is a percentage) for
    each checkable figure."""
    found: list[tuple[str, float, int, float, bool]] = []
    seen: set[str] = set()
    figures_only = _NOT_FIGURES.sub(" ", answer)
    for match in _FIGURE.finditer(figures_only):
        text = match.group(0).strip().lstrip("$")
        value, decimals = _parse_figure(match.group("num"), french)
        unit = (match.group("unit") or "").strip().lower()
        factor = _WORD_FACTORS.get(unit, 1.0)
        # Years, small counts and list numbers ("2 provinces") are not worth checking.
        plain_integer = unit != "%" and factor == 1.0 and decimals == 0
        if plain_integer and (abs(value) < 10 or 1900 <= value <= 2100):
            continue
        if text in seen:
            continue
        seen.add(text)
        as_percent = unit == "%" or bool(_PERCENT_WORD.match(figures_only, match.end()))
        found.append((text, value, decimals, factor, as_percent))
    return found[:MAX_FIGURES]


def _equal(stated: float, decimals: int, candidate: float) -> bool:
    """True when `candidate` rounds to the stated figure (sign ignored: "fell 0.5%")."""
    return abs(abs(candidate) - abs(stated)) <= 0.5 * 10**-decimals + 1e-9


def _scale(series: dict[str, Any]) -> float:
    return series.get("scale_factor") or _SCALE_FACTORS.get(
        str(series.get("scale") or "").lower(), 1.0
    )


def _levels(
    data: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], dict[str, Any], float]]:
    """(series, point, value scaled to units) for every point that has a value."""
    rows = []
    for series in data:
        scale = _scale(series)
        for point in series.get("points") or []:
            if isinstance(point.get("value"), int | float):
                rows.append((series, point, float(point["value"]) * scale))
    return rows


def _label(series: dict[str, Any], point: dict[str, Any]) -> str:
    return f"{series.get('title')}, {point.get('period')}"


def _named_periods(answer: str) -> set[str]:
    """The periods an answer names, as the start of a point's: 2026, 2026-11, 2026-11-24.

    "Between August and November 2026" names August 2026 too: a month without a year
    takes the next one's.
    """
    named = set(_ISO_PERIOD.findall(answer))
    for match in _QUARTER.finditer(answer):
        quarter = int(match["q1"] or match["q2"])
        named.add(f"{match['y1'] or match['y2']}-{3 * quarter - 2:02d}")
    waiting: list[tuple[int, str | None]] = []
    for match in _MONTH_NAMED.finditer(answer):
        waiting.append((_MONTHS[match["month"].casefold()], match["d1"] or match["d2"]))
        if match["year"]:
            for month, day in waiting:
                whole = f"{match['year']}-{month:02d}"
                named.add(f"{whole}-{int(day):02d}" if day else whole)
            waiting = []
    return named | set(re.findall(r"\b(?:19|20)\d{2}\b", answer))


def _named_points(points: list[dict[str, Any]], named: set[str]) -> list[int]:
    """The points an answer names. A year names a monthly series' twelve months, so it
    names none of them."""
    held: dict[str, list[int]] = {}
    for i, point in enumerate(points):
        period = str(point["period"])
        for start in {period[:4], period[:7], period[:10]}:
            held.setdefault(start, []).append(i)
    return sorted({held[p][0] for p in named if len(held.get(p, ())) == 1})


# One pair of returned values: (later or first series', earlier or second's, what they
# are, whether both are in one unit, whether that unit is a percentage, one series, the
# scale of the unit).
_Pair = tuple[float, float, str, bool, bool, bool, float]


def _is_percent(series: dict[str, Any]) -> bool:
    unit = str(series.get("unit") or "").lower()
    return "%" in unit or "percent" in unit or "pourcent" in unit


def _pairs(data: list[dict[str, Any]], answer: str) -> list[_Pair]:
    """The pairs of returned values an answer is likely to compare.

    In one series: the latest point against the one before, a year earlier and the
    first, and the periods the answer names against each other and the same three. In
    two series: their latest shared period and the periods named. Trying every pair of
    a long series matched almost any percentage by chance (90 wrong ones of 90 with 60
    months), and held the service for seconds.
    """
    named = _named_periods(answer)
    held = []
    for series in data:
        points = [
            p
            for p in series.get("points") or []
            if isinstance(p.get("value"), int | float)
        ]
        if points:
            held.append((series, points, _named_points(points, named)))
    pairs: list[_Pair] = []
    for series, points, chosen in held:
        at = {str(p["period"]): i for i, p in enumerate(points)}
        last = len(points) - 1
        wanted = {(last, 0)} | {(j, i) for i in chosen for j in [*chosen, last]}
        for i in [*chosen, last]:
            period = str(points[i]["period"])
            year_ago = (
                f"{int(period[:4]) - 1}{period[4:]}" if period[:4].isdigit() else ""
            )
            wanted |= {(i, i - 1), (i, at.get(year_ago, i))}
        for later, earlier in sorted(wanted, reverse=True):
            if later > earlier >= 0:
                a, b = points[later], points[earlier]
                who = f"{a['period']} vs {b['period']}"
                percent = _is_percent(series)
                scale = _scale(series)
                one, two = float(a["value"]), float(b["value"])
                pairs.append((one, two, who, True, percent, True, scale))
    for i, (s1, p1, _) in enumerate(held):
        values = {str(p["period"]): float(p["value"]) for p in p1}
        for s2, p2, chosen in held[i + 1 :]:
            shared = [j for j, p in enumerate(p2) if str(p["period"]) in values]
            for j in {*shared[-1:], *(j for j in chosen if j in shared)}:
                period = str(p2[j]["period"])
                one, two = values[period], float(p2[j]["value"])
                alike = (s1.get("unit"), s1.get("scale")) == (
                    s2.get("unit"),
                    s2.get("scale"),
                )
                percent = alike and _is_percent(s1)
                alike = alike and _scale(s1) == _scale(s2)
                scale = _scale(s1)
                t1, t2 = s1.get("title"), s2.get("title")
                pairs += [
                    (one, two, f"{t1} vs {t2}, {period}", alike, percent, False, scale),
                    (two, one, f"{t2} vs {t1}, {period}", alike, percent, False, scale),
                ]
    return pairs


def _formula(
    stated: float, decimals: int, as_percent: bool, pairs: list[_Pair]
) -> str | None:
    """The sum that gives the stated figure, or None.

    A percentage is a change, a share, or the gap between two percentages; any other
    figure is a difference or a ratio. The sign is unknown ("fell 2.4%"): a positive
    result is the plainer reading.
    """
    negative = None
    for a, b, who, alike, percent, one_series, _ in pairs:
        tried: list[tuple[float, str]] = []
        if alike and (percent or not as_percent):
            tried.append((a - b, "{a:g} - {b:g} ({who})"))
        if b != 0 and as_percent:
            if alike:
                tried.append(((a / b - 1) * 100, "({a:g} / {b:g} - 1) x 100 ({who})"))
            if not one_series:
                tried.append((a / b * 100, "{a:g} / {b:g} x 100 ({who})"))
        elif b != 0:
            tried.append((a / b, "{a:g} / {b:g} ({who})"))
        for value, formula in tried:
            if _equal(stated, decimals, value):
                text = formula.format(a=a, b=b, who=who)
                if value >= 0:
                    return text
                negative = negative or text
    return negative


def _count_change(
    stated: float, decimals: int, factor: float, pairs: list[_Pair]
) -> str | None:
    """The difference that gives a stated count, or None: "rose by 33,800" from a series
    in thousands that went from 21,012.3 to 21,046.1."""
    for a, b, who, alike, percent, _, scale in pairs:
        if alike and not percent and _equal(stated, decimals, (a - b) * scale / factor):
            times = f" x {scale:g}" if scale != 1.0 else ""
            return f"({a:.12g} - {b:.12g}){times} ({who})"
    return None


def check_figures(
    answer: str, data: list[dict[str, Any]], lang: str = "en"
) -> list[dict[str, str]]:
    """Mark each figure in the answer: found in the data, computed from it, or not found.

    Runs on the series already collected for the answer, with no new data call. "Found"
    means a returned value rounds to the stated figure; "computed" means a difference,
    percent change, share or ratio of two returned values the answer is likely to compare
    does (see _pairs), and the formula is given;
    "not_found" means neither does, which is not the same as wrong (the figure may come
    from a source the model read elsewhere, or compare two periods it does not name). A
    figure with no decimals is only ever found, as an integer would match by chance,
    unless it is a count of 1,000 or more, which has to be a difference to the unit, or
    has two digits before its word ("34 thousand").
    """
    if not data:
        return []
    french = lang.lower().startswith("fr")
    levels = _levels(data)
    pairs: list[_Pair] | None = None
    checked: list[dict[str, str]] = []
    for text, value, decimals, factor, as_percent in _stated_figures(answer, french):
        hit = next(
            (
                _label(series, point)
                for series, point, level in levels
                if _equal(value, decimals, level / factor)
                or _equal(value, decimals, float(point["value"]) / factor)
            ),
            None,
        )
        if hit is not None:
            checked.append({"text": text, "status": "match", "detail": hit})
            continue
        count = not as_percent and (
            value >= 1000 if factor == 1.0 else decimals > 0 or value >= 10
        )
        if count or (decimals > 0 and factor == 1.0):
            pairs = pairs if pairs is not None else _pairs(data, answer)
            formula = (
                _formula(value, decimals, as_percent, pairs)
                if decimals > 0 and factor == 1.0
                else None
            )
            if formula is None and count:
                formula = _count_change(value, decimals, factor, pairs)
            if formula is not None:
                checked.append({"text": text, "status": "computed", "detail": formula})
                continue
        checked.append({"text": text, "status": "not_found", "detail": ""})
    return checked
