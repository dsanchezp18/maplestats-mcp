"""Turn the upstream requests a tool made into a Spec.

reproduce_code runs the tool once while shared/http.py records every
request (URL with all query parameters, POST body, Accept header). The
data request is the last successful one; when a tool paged through the
same endpoint, the first page is used and a note says so; when it fanned
out over several ids of one endpoint (13 provinces, 5 years) and its result
names none of them, nothing is replayed (see `FanOut`). The request is
then fetched once more to confirm what comes back and where the rows sit,
so a script never reads a whole JSON response as a single row.

Checked live 2026-09-25 across the tools in tests/test_reproduce.py:
metadata calls come first (ECCC queryables, DFO station list, Alberta's
table list), so "last successful request" is the data request.
"""

from __future__ import annotations

import codecs
import csv
import io
import json
import re
from datetime import date, timedelta
from typing import Any
from urllib.parse import parse_qsl, unquote_plus, urlparse

import httpx

from maplestats_mcp.modules.reproduce.spec import Spec
from maplestats_mcp.shared.http import RecordedRequest, new_client
from maplestats_mcp.shared.remote_zip import redirect_allowed

_MAX_PROBE_BYTES = 30 * 1024 * 1024


class RedirectRefused(httpx.HTTPError):
    """A replayed request was redirected somewhere other than its own site or a file host."""


async def _check_redirect(response: httpx.Response) -> None:
    # Same rule as shared/remote_zip.py: never to an IP address, localhost or plain http.
    if not response.is_redirect:
        return
    target = response.request.url.join(response.headers.get("location", ""))
    if not redirect_allowed(response.request.url, target):
        raise RedirectRefused(f"redirected to {target.host!r}, which is not the same site")


_client = new_client(timeout=120.0, follow_redirects=True)
_client.event_hooks = {
    "request": _client.event_hooks["request"],
    "response": [*_client.event_hooks["response"], _check_redirect],
}
_SESSION_FIELDS = ("__VIEWSTATE", "__RequestVerificationToken", "__EVENTVALIDATION")


def _path(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"


def _count_only(request: RecordedRequest) -> bool:
    """True for a request that asks only how many rows match, not for the rows.

    Alberta wildfire and Edmonton police tools ask ArcGIS for
    `returnCountOnly=true` before their data query, and the Quebec
    electricity tools ask Opendatasoft's `/records?limit=0` after it for
    `total_count`. Replaying either gives a script that returns no rows.
    """
    fields = dict(parse_qsl(urlparse(request.url).query, keep_blank_values=True))
    if request.method == "POST" and request.body and "json" not in request.content_type:
        fields.update(_form_fields(request.body))
    lowered = {key.lower(): value.strip().lower() for key, value in fields.items()}
    return lowered.get("returncountonly") == "true" or lowered.get("limit") == "0"


class FanOut(Exception):
    """The tool made several requests to one endpoint family and its result names none.

    A gather over ids (CMHC's 13 provinces, one CSV per year) records its
    requests in the order they started, which the source's speed and the rate
    limiter decide, so "the last request" would be a different one on each run.
    `note` is the reproduce_code note that says so; `requests` are the
    requests of the family.
    """

    def __init__(self, note: str, requests: list[RecordedRequest]) -> None:
        super().__init__(note)
        self.note = note
        self.requests = requests


def _family(url: str) -> str:
    """The endpoint family of a URL: host and path, with each segment that holds a digit
    (an id, a year, a file number) replaced by `{}`.

    `.../MetsByProvince/47` and `.../MetsByProvince/48` share one family; metadata
    and data endpoints (`/queryables`, `/items`) do not, so a tool that reads its
    metadata first and its data last is not mistaken for a fan-out.
    """
    parsed = urlparse(url)
    segments = [
        "{}" if re.search(r"\d", segment) else segment for segment in parsed.path.split("/")
    ]
    return f"{parsed.scheme}://{parsed.netloc}{'/'.join(segments)}"


def _natural_key(text: str) -> list[Any]:
    # Digits compare as numbers ("9" before "10"). The split puts text at even
    # positions and digit runs at odd ones, so two keys never compare a text with a number.
    return [int(piece) if i % 2 else piece for i, piece in enumerate(re.split(r"(\d+)", text))]


def _fan_out(family: list[RecordedRequest]) -> FanOut:
    """The refusal for requests that share an endpoint family but not a path.

    The note and the order of its examples depend only on which requests were
    made, never on the order they were recorded in.
    """
    paths = sorted({_path(r.url) for r in family}, key=_natural_key)
    split = [path.split("/") for path in paths]
    # The segments that differ between the paths, kept in place, and the first one's values.
    varying = [len({parts[i] for parts in split}) > 1 for i in range(len(split[0]))]
    shown = ["{}" if differs else part for part, differs in zip(split[0], varying, strict=True)]
    first = varying.index(True)
    examples = [parts[first] for parts in split]
    more = ", ..." if len(examples) > 3 else ""
    note = (
        f"This result combines {len(family)} requests to one endpoint family "
        f"({'/'.join(shown)}, such as {', '.join(examples[:3])}{more}), so a script cannot "
        "say which one to repeat. Call the tool again with an argument that selects one of "
        "them, then reproduce that call."
    )
    return FanOut(note, family)


# Query parameters that move through one query's pages without changing it.
_PAGING_PARAMS = frozenset(
    {"limit", "offset", "$limit", "$offset", "page", "pagenumber", "pagesize", "per_page",
     "resultoffset", "resultrecordcount", "start", "startindex", "skip", "rows"}
)  # fmt: skip


def _query_shape(request: RecordedRequest) -> tuple[Any, ...]:
    """The request without its paging parameters: equal for two pages of one query."""
    fields = parse_qsl(urlparse(request.url).query, keep_blank_values=True)
    body: Any = request.body
    form = _form_fields(request.body) if request.body and "json" not in request.content_type else {}
    if form:
        fields += list(form.items())
        body = b""
    kept = sorted((k, v) for k, v in fields if k.lower() not in _PAGING_PARAMS)
    return request.method, _path(request.url), tuple(kept), body


def other_queries(requests: list[RecordedRequest], chosen: RecordedRequest) -> int:
    """How many other queries (totals, counts) the tool sent to the chosen endpoint."""
    shapes = {
        _query_shape(r)
        for r in requests
        if r.status is not None
        and 200 <= r.status < 300
        and r.method == chosen.method
        and _path(r.url) == _path(chosen.url)
        and not _count_only(r)
    }
    return len(shapes - {_query_shape(chosen)})


def choose(
    requests: list[RecordedRequest], provenance_url: str = ""
) -> tuple[RecordedRequest | None, int]:
    """The data request and how many of its pages the tool fetched.

    The endpoint the result names as its source wins: a search tool that
    then looks up each hit (cer_list_datasets) or checks files with HEAD
    still reproduces the search. Otherwise
    the last successful GET or POST is the data request. A count-only
    request (see `_count_only`) is never chosen while a request for rows exists.

    When the result names none of them and the request it would fall back to
    belongs to a family of several paths that differ only in an id or a year
    (`_family`), the tool fanned out and no one request is the data request:
    FanOut is raised rather than replaying whichever started last (issue #274).
    Requests that share one path and differ in their query string are paging
    through an endpoint, not a fan-out, and still give the first page.
    """
    ok = [
        r
        for r in requests
        if r.status is not None and 200 <= r.status < 300 and r.method in ("GET", "POST")
    ]
    if not ok:
        return None, 0
    rows = [r for r in ok if not _count_only(r)]
    ok = rows or ok
    named = [r for r in ok if provenance_url and _path(r.url) == _path(provenance_url)]
    target = named[-1] if named else ok[-1]
    # A named web page that the tool mined for an API call (Alberta's
    # dashboard pages hold the data endpoint) loses to that data request.
    data = [r for r in ok if "html" not in r.response_type.lower()]
    if "html" in target.response_type.lower() and data:
        target = data[-1]
    if not named:
        family = [
            r for r in ok if r.method == target.method and _family(r.url) == _family(target.url)
        ]
        if len({_path(r.url) for r in family}) > 1:
            raise _fan_out(family)
    same = [r for r in ok if _path(r.url) == _path(target.url) and r.method == target.method]
    shape = _query_shape(same[0])
    pages = {(r.url, r.body) for r in same if _query_shape(r) == shape}
    return same[0], len(pages)


def _file_name(url: str, extension: str) -> str:
    name = urlparse(url).path.rstrip("/").rsplit("/", 1)[-1] or "download"
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:60]
    return name if "." in name else f"{name}.{extension}"


def find_records(payload: Any) -> dict[str, Any]:
    """Where the rows sit in a JSON payload, as Spec field values."""
    if isinstance(payload, list):
        dicts = [item for item in payload if isinstance(item, dict)]
        if dicts and len(dicts) == len(payload):
            inner = dicts[0].get("object")
            # WDS: [{"status": ..., "object": {...}}], one object per request item.
            if isinstance(inner, dict):
                for key, value in inner.items():
                    if isinstance(value, list) and value and isinstance(value[0], dict):
                        return {"records_path": ["object", key], "each_item": True}
                return {"record_field": "object"}
            return {}
        return {"unreadable": "a JSON array of non-objects"}
    if not isinstance(payload, dict):
        return {"unreadable": "a JSON value that is not an object or array"}
    if {"id", "size", "dimension", "value"} <= set(payload):
        # Its lists are metadata; the values sit in one flat index over `size`.
        return {"unreadable": "JSON-stat"}
    lists = [v for v in payload.values() if isinstance(v, list)]
    columns_of_values = (
        len(lists) >= 2
        and len(lists) == len(payload)
        and len({len(v) for v in lists}) == 1
        and not any(isinstance(cell, dict | list) for column in lists for cell in column[:5])
    )
    if columns_of_values:
        return {"columnar": True}  # SDG data files: one list per column
    for key, value in payload.items():
        rows = value if isinstance(value, list) else []
        first = rows[0] if rows and isinstance(rows[0], list) and rows[0] else None
        if first and isinstance(first[0], dict) and {"Name", "Value"} <= set(first[0]):
            return {"records_path": [key], "name_value": True}  # Transport Canada
    records = payload.get("records")
    # Opendatasoft v2.0: [{"links": [], "record": {"id": ..., "fields": {...}}}].
    if isinstance(records, list) and records and isinstance(records[0], dict):
        inner = records[0].get("record")
        if isinstance(inner, dict) and isinstance(inner.get("fields"), dict):
            return {"records_path": ["records"], "record_field": "record.fields"}
    features = payload.get("features")
    if isinstance(features, list) and features and isinstance(features[0], dict):
        # ArcGIS REST puts fields under "attributes", GeoJSON under "properties".
        for key in ("attributes", "properties"):
            if isinstance(features[0].get(key), dict):
                return {"records_path": ["features"], "record_field": key}
    best: tuple[int, list[str]] | None = None
    keyed: tuple[int, list[str]] | None = None
    frontier: list[tuple[list[str], Any]] = [([], payload)]
    for _ in range(3):
        next_frontier: list[tuple[list[str], Any]] = []
        for path, node in frontier:
            if not isinstance(node, dict):
                continue
            for key, value in node.items():
                if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
                    if best is None or len(value) > best[0]:
                        best = (len(value), [*path, key])
                elif isinstance(value, dict):
                    inner = list(value.values())
                    records_by_name = len(inner) >= 2 and all(isinstance(v, dict) for v in inner)
                    if records_by_name and (keyed is None or len(inner) > keyed[0]):
                        keyed = (len(inner), [*path, key])
                    next_frontier.append(([*path, key], value))
        frontier = next_frontier
    if best is not None and (keyed is None or best[0] >= keyed[0]):
        return {"records_path": best[1]}
    if keyed is not None:
        return {"records_path": keyed[1], "records_dict": True}
    return {"single_object": True}


def _layout(sample: str) -> tuple[str, int, bool]:
    """The delimiter, the header's line index, and whether the data end at a
    blank line with notes after it.

    The busiest of the first ten lines decides the delimiter: CMHC's CSV
    exports (checked live 2026-10-03) open with two title lines that hold no
    comma, so reading only the first line classed them as fixed-width text.
    The header is the first line with as many fields as the busiest one.
    """
    lines = sample.lstrip("﻿").splitlines()
    head = [line for line in lines[:10] if line.strip()]
    if not head:
        return ",", 0, False
    delimiters = (",", "|", "\t", ";")
    counts = {d: max(line.count(d) for line in head) for d in delimiters}
    delimiter = max(delimiters, key=lambda d: counts[d])
    if not counts[delimiter]:
        return ",", 0, False
    widths = [len(next(csv.reader([line], delimiter=delimiter), [])) for line in lines[:10]]
    # A first line with fields is the header (a quoted cell's line breaks can
    # make a later physical line look wider); title lines have one field.
    header = 0 if widths[0] > 1 else widths.index(max(widths))
    # Parsed as records, so a blank line inside a quoted cell is not the end.
    records = list(csv.reader(io.StringIO("\n".join(lines[header:])), delimiter=delimiter))
    blank = next((i for i, row in enumerate(records) if not any(c.strip() for c in row)), None)
    notes_after = blank is not None and any(any(c.strip() for c in row) for row in records[blank:])
    return delimiter, header, notes_after


def _form_fields(body: bytes) -> dict[str, str]:
    text = body.decode("utf-8", "replace")
    # Blank values are kept ("a=&b=2"), but text with no "=" is not a form at all.
    return dict(parse_qsl(text, keep_blank_values=True)) if "=" in text else {}


def _request_fields(request: RecordedRequest) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    if request.accept and request.accept != "*/*":
        fields["headers"] = {"Accept": request.accept}
    if request.method == "POST" and request.body:
        if "json" in request.content_type:
            try:
                fields["post_json"] = json.loads(request.body)
            except ValueError:
                # Some sources label a form-encoded body as JSON: read it as a form.
                # A body that is neither leaves both fields unset (see _body_is_lost).
                fields["post_form"] = _form_fields(request.body)
        else:
            fields["post_form"] = _form_fields(request.body)
    return fields


def _body_is_lost(request: RecordedRequest, fields: dict[str, Any]) -> bool:
    """True when the request has a body that neither JSON nor form fields can hold."""
    return bool(
        request.method == "POST"
        and request.body
        and "post_json" not in fields
        and not fields.get("post_form")
    )


async def _fetch(request: RecordedRequest) -> tuple[str, bytes, bool]:
    """Content type, up to _MAX_PROBE_BYTES of body, and whether it was cut short."""
    headers = {"Accept": request.accept} if request.accept else {}
    if request.body:
        headers["Content-Type"] = request.content_type
    chunks: list[bytes] = []
    size = 0
    truncated = False
    async with _client.stream(
        request.method, request.url, content=request.body or None, headers=headers
    ) as response:
        response.raise_for_status()
        kind = response.headers.get("content-type", "")
        async for chunk in response.aiter_bytes(1 << 16):
            chunks.append(chunk)
            size += len(chunk)
            if size > _MAX_PROBE_BYTES:
                truncated = True
                break
    return kind, b"".join(chunks), truncated


def _html_tables(text: str) -> int:
    return len(re.findall(r"<table\b", text, flags=re.IGNORECASE))


async def spec_from_request(request: RecordedRequest, pages: int, others: int = 0) -> Spec:
    fields = _request_fields(request)
    session = [f for f in _SESSION_FIELDS if f in (fields.get("post_form") or {})]
    method = "exact: the request the tool made, recorded while it ran"
    if session:
        return Spec(
            kind="none",
            url=request.url,
            file_name="",
            method=method,
            notes=[
                (
                    "This source answers only inside a browser session (the request carries "
                    f"{', '.join(session)} tokens from an earlier page), so a script cannot "
                    "replay it. Cite the URL and retrieval date, or keep the tool's output as "
                    "the raw input."
                )
            ],
        )
    if _body_is_lost(request, fields):
        # Replaying it would send a different request than the tool made, so say so.
        return Spec(
            kind="none",
            url=request.url,
            file_name="",
            method=method,
            notes=[
                (
                    "The request body is neither JSON nor form fields, so a script cannot send "
                    "it. Cite the URL and retrieval date, or keep the tool's output as the raw "
                    "input."
                )
            ],
        )
    notes = []
    if pages > 1:
        notes.append(
            f"The tool paged through {pages} requests to this endpoint; the script fetches "
            "the first page. Raise its limit or add an offset loop for every row."
        )
    if others:
        notes.append(
            f"The tool also sent other queries to this endpoint ({others}, such as totals or "
            "counts); the script does not repeat them."
        )
    try:
        content_type, body, truncated = await _fetch(request)
    except httpx.HTTPError as exc:
        # A slow source (cihi.ca timed out once on 2026-09-25, then answered
        # in 4 s) is worth a retry; an HTTP error means the request itself
        # cannot be replayed outside the tool.
        reason = (
            "the source did not answer in time; call reproduce_code again"
            if isinstance(exc, httpx.TimeoutException)
            else f"the source refused it ({exc!r}); it may need a browser session"
        )
        return Spec(
            kind="none",
            url=request.url,
            file_name="",
            method=method,
            notes=[f"Replaying the request failed: {reason}."],
        )
    lower = content_type.lower()
    path = urlparse(request.url).path.lower()
    base = {"url": request.url, "method": method, "notes": notes, **fields}
    if "json" in lower or (body[:1] in (b"{", b"[") and "html" not in lower):
        try:
            payload = json.loads(body)
        except ValueError:
            return Spec(kind="file", file_name=_file_name(request.url, "json"), **base)
        if isinstance(payload, str):
            notes.append("The source returns JSON encoded twice; decode the text once more.")
            return Spec(kind="file", file_name=_file_name(request.url, "json"), **base)
        located = find_records(payload)
        if "unreadable" in located:
            notes.append(f"The response is {located.pop('unreadable')}; read it by hand.")
            return Spec(kind="file", file_name=_file_name(request.url, "json"), **base)
        if "/valet/observations/" in request.url:
            located["source"] = "valet"
        if located.get("records_path") == ["object", "vectorDataPoint"]:
            located["source"] = "statcan_vectors"  # any WDS vector request
        return Spec(kind="json", file_name=_file_name(request.url, "json"), **base, **located)
    if path.endswith(".zip") or "zip" in lower:
        return Spec(kind="zip", file_name=_file_name(request.url, "zip"), **base)
    if path.endswith((".xlsx", ".xls")) or "spreadsheet" in lower or "excel" in lower:
        return Spec(kind="xlsx", file_name=_file_name(request.url, "xlsx"), **base)
    if "protobuf" in lower or "protocol-buffer" in lower or path.endswith(".pb"):
        notes.append(
            "GTFS-Realtime protocol buffers: decode with gtfs-realtime-bindings (Python) or "
            "RProtoBuf and the GTFS-RT .proto (R)."
        )
        return Spec(kind="file", file_name=_file_name(request.url, "pb"), **base)
    # Bytes that are not UTF-8 are Windows-1252 in these sources (CMHC's French CSV).
    encoding = "utf-8"
    try:
        codecs.getincrementaldecoder("utf-8")().decode(body, final=not truncated)
    except UnicodeDecodeError:
        encoding = "windows-1252"
    text = body.decode(encoding, "replace")
    head = text.lstrip()[:300].lower()
    if head.startswith("<?xml") or "xml" in lower:
        if "<rss" in head or "<feed" in head:
            return Spec(kind="feed", file_name=_file_name(request.url, "xml"), **base)
        notes.append("XML (such as SDMX-ML): read it with xml2 in R or lxml in Python.")
        return Spec(kind="file", file_name=_file_name(request.url, "xml"), **base)
    if "html" in lower or head.startswith(("<!doctype", "<html")):
        count = _html_tables(text)
        if count:
            index = _largest_table(text)
            if count > 1:
                notes.append(
                    f"The page has {count} tables; the script reads the largest (number "
                    f"{index + 1}). Change the index for another."
                )
            return Spec(
                kind="html_table",
                file_name=_file_name(request.url, "html"),
                html_table_index=index,
                **base,
            )
        notes.append(
            "This is a web page the tool parses, not a data table, so a download does not "
            "reproduce the result. Cite the URL and retrieval date, or keep the tool's "
            "output as the raw input."
        )
        return Spec(kind="none", file_name="", **base)
    delimiter, header, stop_at_blank = _layout(text[:20000])
    lines = text[:20000].lstrip("﻿").splitlines()[header:]
    sample = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter))
    if truncated or (sample and len(sample[0]) > 1):
        header_prefix = "#" if text.lstrip("﻿").startswith("#") else ""
        if header:
            notes.append(f"The file opens with {header} title line(s) above its header; skipped.")
        if stop_at_blank:
            notes.append("The data end at the first blank line; the notes below it are dropped.")
        return Spec(
            kind="csv",
            file_name=_file_name(request.url, "csv"),
            delimiter=delimiter,
            encoding=encoding,
            header_prefix=header_prefix,
            skip_rows=header,
            stop_at_blank=stop_at_blank,
            **base,
        )
    notes.append("Fixed-width or free text: read it with read_fwf (R) or by column positions.")
    return Spec(kind="file", file_name=_file_name(request.url, "txt"), **base)


def _largest_table(text: str) -> int:
    tables = re.findall(r"<table\b.*?</table>", text, flags=re.IGNORECASE | re.DOTALL)
    rows = [len(re.findall(r"<tr\b", t, flags=re.IGNORECASE)) for t in tables]
    return rows.index(max(rows)) if rows else 0


def _forms(value: Any) -> list[str]:
    """A value as a request may write it: an inclusive end date also as the next
    day, which the query then excludes ("< 2026-01-01" for end_date 2025-12-31)."""
    text = str(value).lower()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return [text]
    try:
        return [text, (date.fromisoformat(text) + timedelta(days=1)).isoformat()]
    except ValueError:
        return [text]


def unsent_arguments(
    arguments: dict[str, Any], requests: RecordedRequest | list[RecordedRequest]
) -> list[str]:
    """Arguments whose values never reached the source, so the tool applied them.

    Every request the tool made counts, not only the replayed one: CMHC's
    tool sends the category names to a lookup that answers with the table id
    the data request then uses (checked live 2026-10-03), so those names
    shaped the data request and were not applied afterwards.
    """
    ignored = {"lang", "limit", "offset", "page", "max_return", "include_geometry"}
    made = requests if isinstance(requests, list) else [requests]
    sent = " ".join(
        unquote_plus(r.url).lower() + " " + r.body.decode("utf-8", "replace").lower() for r in made
    )
    # A grouping or ordering word ("month") reaches the source as its own syntax
    # (date_trunc_ym), so the request's clause shows it was sent.
    parameters = {
        key.lower()
        for r in made
        for key, _ in parse_qsl(urlparse(r.url).query) + list(_form_fields(r.body).items())
    }
    translated = {
        "group_by": {"$group", "group", "group_by", "groupbyfieldsforstatistics"},
        "order_by": {"$order", "order", "order_by", "orderbyfields"},
    }
    unsent = []
    for key, value in arguments.items():
        if key in ignored or value in (None, "", [], {}):
            continue
        if parameters & translated.get(key, set()):
            continue
        values = (
            value.values()
            if isinstance(value, dict)
            else (value if isinstance(value, list) else [value])
        )
        if any(all(form not in sent for form in _forms(v)) for v in values):
            unsent.append(f"{key}={value!r}")
    return unsent
