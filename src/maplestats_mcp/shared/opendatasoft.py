"""Shared plumbing for any Opendatasoft open-data deployment.

Confirmed live 2026-09-19 against opendata.vancouver.ca's Explore API
V2 (`/api/v2/catalog/...`). Opendatasoft is the platform behind several
Canadian and international government portals; the catalog-search,
dataset-metadata, and record-query surface is identical by
construction across any domain running it, so this shared client
should work unchanged for a future Opendatasoft-hosted source. What
differs per portal (domain, rate limit, cache TTLs) stays in each
modules/opendatasoft_<portal>/ package, per AGENTS.md.

Two live-verified platform quirks this module encodes:

1. Full-text search uses Opendatasoft's own query language (ODSQL), not
   a plain `q=` parameter — confirmed live: `GET /api/v2/catalog/
   datasets?q=park` silently ignores the term and returns the full,
   unfiltered catalogue (`total_count` identical to no filter at all),
   while `GET /api/v2/catalog/datasets?where=search(*,'park')`
   correctly filters. `search_datasets`/`query_records` below always
   build a `where=search(*, "...")` clause instead of a bare `q=`, with the
   text in a double-quoted literal (see `_odsql_string` for why not single).
2. Errors from both the catalog and per-dataset endpoints share one
   envelope, `{"error_code": ..., "message": ...}`, with a real
   `error_code` value worth surfacing verbatim (`NotFoundResource`,
   `InvalidRESTParameterError`, `ODSQLSyntaxError`) rather than only
   the free-text `message` — confirmed live for a missing dataset
   (404), an out-of-range `limit` (400), and a malformed caller-
   supplied `where`/`order_by` clause (400, since a caller-facing tool
   parameter is passed straight through as raw ODSQL here). `limit` is
   capped at 100 per request on both the catalog and records
   endpoints; a value above that returns 400, not a silently truncated
   page.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, NoReturn

import httpx

from maplestats_mcp.shared.envelope import raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.http import api_get
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.upstream_text import (
    clean_detail,
    is_unavailable_status,
    network_error,
    unavailable_status_error,
)


@dataclass(frozen=True)
class OpendatasoftConfig:
    """Per-portal configuration for the shared Opendatasoft client."""

    source: str
    domain: str
    rate_limit_per_second: float
    rate_limit_capacity: float


def _limiter(config: OpendatasoftConfig):
    return get_limiter(
        config.source, rate=config.rate_limit_per_second, capacity=config.rate_limit_capacity
    )


def _catalog_url(config: OpendatasoftConfig) -> str:
    return f"https://{config.domain}/api/v2/catalog"


def _error_detail(exc: httpx.HTTPStatusError) -> str:
    try:
        body = exc.response.json()
    except ValueError:
        return clean_detail(exc.response.text)
    if isinstance(body, dict):
        message = body.get("message")
        error_code = body.get("error_code")
        if isinstance(message, str) and message:
            return f"{error_code}: {message}" if error_code else message
        if isinstance(error_code, str) and error_code:
            return error_code
    return clean_detail(exc.response.text)


def _raise_for_status_error(exc: httpx.HTTPStatusError, context: str, lang: str = "en") -> NoReturn:
    status = exc.response.status_code
    detail = _error_detail(exc)
    if status == 404:
        raise_localized(
            NotFound,
            f"{context}: no match found ({detail}).",
            f"{context} : aucune correspondance ({detail}).",
            lang,
        )
    if is_unavailable_status(status, detail):
        # A rate limit that outlasted shared/http.py's retries is the portal being
        # unavailable, not a mistake in the request (same rule as shared/arcgis.py).
        raise unavailable_status_error(context, status, detail, lang) from exc
    if 400 <= status < 500:
        raise_localized(
            InvalidInput,
            f"{context}: rejected the request ({detail}).",
            f"{context} : requête refusée par le portail ({detail}).",
            lang,
        )
    raise_localized(
        UpstreamError,
        f"{context} returned HTTP {status}: {detail}",
        f"{context} a répondu par une erreur HTTP {status} : {detail}",
        lang,
    )


async def _get(
    config: OpendatasoftConfig,
    context: str,
    url: str,
    params: dict[str, Any],
    lang: str = "en",
) -> Any:
    await _limiter(config).acquire()
    try:
        return await api_get(url, params=params)
    except httpx.HTTPStatusError as exc:
        _raise_for_status_error(exc, context, lang)
    except httpx.HTTPError as exc:
        raise network_error(context, exc, lang) from exc


def _odsql_string(text: str) -> str:
    r"""A double-quoted ODSQL string literal holding ``text``.

    Checked live 2026-11-29 on opendata.vancouver.ca (catalog and records
    endpoints): a doubled quote, SQL-style, is HTTP 400 ODSQLSyntaxError, both
    for an apostrophe in a single-quoted literal ('l''Île') and for a double
    quote in a double-quoted one ("say ""hi"" now"). A backslash is the escape:
    "l'Île" and "say \"hi\" now" are accepted, and "a\\b" reads as a\b. A lone
    backslash ("a\b", "a\"), an unknown escape ("a\nb") and a raw line break
    inside the literal are syntax errors. Backslashes are doubled first: text
    ending in one would otherwise swallow the closing quote, and a \" in the
    text would close the literal early and let the rest run as ODSQL. Line
    breaks become spaces, which search() treats as a separator anyway.
    """
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    escaped = escaped.replace("\r", " ").replace("\n", " ")
    return f'"{escaped}"'


def _search_where(query: str) -> str | None:
    if not query:
        return None
    return f"search(*, {_odsql_string(query)})"


async def search_datasets(
    config: OpendatasoftConfig,
    *,
    query: str = "",
    limit: int = 10,
    offset: int = 0,
    lang: str = "en",
) -> dict[str, Any]:
    """Search one Opendatasoft domain's dataset catalogue."""
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    where = _search_where(query)
    if where:
        params["where"] = where
    return await _get(
        config,
        f"{config.source}:search_datasets",
        f"{_catalog_url(config)}/datasets",
        params,
        lang,
    )


async def get_dataset(
    config: OpendatasoftConfig, dataset_id: str, lang: str = "en"
) -> dict[str, Any]:
    """Fetch one dataset's full catalogue metadata."""
    url = f"{_catalog_url(config)}/datasets/{dataset_id}"
    return await _get(config, f"{config.source}:get_dataset:{dataset_id}", url, {}, lang)


async def query_records(
    config: OpendatasoftConfig,
    dataset_id: str,
    *,
    select: str | None = None,
    where: str | None = None,
    order_by: str | None = None,
    query: str | None = None,
    group_by: str | None = None,
    limit: int = 10,
    offset: int = 0,
    lang: str = "en",
) -> dict[str, Any]:
    """Query one dataset's records, optionally filtered/sorted with raw ODSQL.

    With `group_by`, or a `select` of aggregate functions only, the request goes to
    the dataset's `/aggregates` endpoint: `/records` answers `count(*)` with the same
    total once per record (checked live 2026-12-29).

    `where` (if given) is passed through as ODSQL, letting a caller filter on any
    field; `query` builds a `search(*, "...")` full-text clause the same way
    `search_datasets` does. With both, the two go in one `where`, the caller's
    clause in parentheses first, so a record must meet both.
    """
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    if select:
        params["select"] = select
    search_clause = _search_where(query) if query else None
    if where and search_clause:
        # Sending only `where` here made a full-text query look applied when it was
        # not. The parentheses keep an OR inside the caller's clause from escaping
        # the AND.
        params["where"] = f"({where}) AND {search_clause}"
    elif where:
        params["where"] = where
    elif search_clause:
        params["where"] = search_clause
    if order_by:
        params["order_by"] = order_by
    if group_by:
        params["group_by"] = group_by
    endpoint = "aggregates" if is_aggregate(select, group_by) else "records"
    url = f"{_catalog_url(config)}/datasets/{dataset_id}/{endpoint}"
    return await _get(config, f"{config.source}:query_records:{dataset_id}", url, params, lang)


_AGGREGATE = re.compile(
    r"\s*(count|sum|avg|min|max|median|percentile)\s*\(.*\)(\s+as\s+\w+)?\s*", re.IGNORECASE
)


def is_aggregate(select: str | None, group_by: str | None = None) -> bool:
    """True for a grouped query, or a `select` holding aggregate functions only."""
    if group_by:
        return True
    if not select:
        return False
    # Split at the commas outside parentheses: percentile(x, 50) is one item.
    items = re.split(r",(?![^()]*\))", select)
    return all(_AGGREGATE.fullmatch(item) for item in items)


def download_url(config: OpendatasoftConfig, dataset_id: str, fmt: str) -> str:
    """Build a direct export-download link for one dataset.

    Confirmed live: `https://<domain>/api/v2/catalog/datasets/<id>/
    exports/<fmt>` streams the file directly (csv/json/geojson/jsonl
    and others, per that dataset's own `/exports` listing).
    """
    return f"{_catalog_url(config)}/datasets/{dataset_id}/exports/{fmt}"


def parse_dt(value: str | None) -> datetime | None:
    """Parse an Opendatasoft ISO-8601 timestamp (e.g. `metas.default.modified`)."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def excerpt(text: str, max_length: int) -> str:
    text = text.strip()
    if max_length <= 0:
        return ""
    if len(text) <= max_length:
        return text
    return text[:max_length].rstrip() + "…"
