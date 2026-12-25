"""Shared plumbing for any CKAN Action API deployment.

Every Canadian government CKAN portal (federal, provincial, municipal)
runs the same open-source CKAN software, so the HTTP/rate-limit/error/
envelope layer is identical across them by construction — this is CKAN's
own core behavior, not a per-deployment customization, confirmed against
the federal open.canada.ca instance and reused as-is rather than
reimplemented once per portal. What genuinely differs per portal (base
URL, rate limit, cache TTLs, whether tags/groups/bilingual fields are
actually used, dataset field quirks) is recorded in
modules/ckan/constants.PORTALS, verified live against that specific
instance per AGENTS.md.

`CkanConfig` carries the per-portal values `action()` needs; a module's
own client.py calls `action(config, "package_search", params=...)` the
same way modules/statcan/wds/client.py calls its own `_get`/`_post`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, NoReturn

import httpx

from maplestats_mcp.shared.envelope import raise_localized
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.http import api_get, api_post
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.upstream_text import (
    clean_detail,
    is_unavailable_status,
    network_error,
    unavailable_status_error,
)


@dataclass(frozen=True)
class CkanConfig:
    """Per-portal configuration for the shared CKAN Action API client.

    `base_url` must end in `action/` (e.g.
    "https://open.canada.ca/data/api/3/action/") so `action()` can build
    a request URL with a plain string concatenation, matching how every
    module in this codebase builds URLs from its own BASE_URL constant.
    """

    source: str
    base_url: str
    rate_limit_per_second: float
    rate_limit_capacity: float
    # Per request attempt; shared/http.py retries up to three times.
    timeout: float = 30.0


def _limiter(config: CkanConfig):
    return get_limiter(
        config.source, rate=config.rate_limit_per_second, capacity=config.rate_limit_capacity
    )


# CKAN's search error quotes the whole query it sent to its Solr index before the cause:
# "SOLR returned an error running query: {...} Error: SolrError('Solr responded with an
# error (HTTP 400): [Reason: ...". The cause is what a reader needs.
_SOLR_FAILED = "SOLR returned an error running query"
_SOLR_CAUSE = re.compile(r".*\bError: (.+)", re.DOTALL)
# The address of the portal's own index server, with the whole query again.
_INDEX_URL = re.compile(r"\s*(?:at\s+)?['\"]?https?://\S+")
_BACKSLASHES = re.compile(r"\\+n|\\+")


def _solr_cause(message: str) -> str | None:
    """Why the portal's search index failed, or None when `message` is not that error."""
    _, found, rest = message.partition(_SOLR_FAILED)
    if not found:
        return None
    cause = _SOLR_CAUSE.match(rest)
    text = cause.group(1) if cause else "no reason given"
    return _INDEX_URL.sub("", _BACKSLASHES.sub(" ", text)).strip(" '\"")


def _index_failure(exc: httpx.HTTPStatusError) -> str | None:
    """The cause when the portal's search index itself failed, whatever was asked.

    Solr answers HTTP 400 for a query it cannot read (seen 2026-12-25 on open.canada.ca
    and the United Kingdom's portal). Anything else is the index's own failure: that day
    Ontario's catalogue refused a plain search for "hospital" with the same CKAN error,
    and the tool told the caller to correct an argument.
    """
    try:
        error = exc.response.json().get("error")
        cause = _solr_cause(str(error.get("message") or ""))
    except (ValueError, AttributeError):
        return None
    return cause if cause and "HTTP 400" not in cause else None


def _envelope_detail(body: object) -> str | None:
    """The error part of a CKAN envelope as one short line, naming the invalid fields."""
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        detail = err.get("message") or err.get("__type")
        if detail:
            if cause := _solr_cause(str(detail)):
                return clean_detail(f"search index error: {cause}")
            # Validation errors carry the message per field, e.g. {"rows": ["Must be int"]}.
            fields = {k: v for k, v in err.items() if k not in ("message", "__type")}
            extra = "; ".join(f"{k}: {v}" for k, v in fields.items())
            return clean_detail(f"{detail} ({extra})" if extra else str(detail))
    return None


def _error_detail(exc: httpx.HTTPStatusError) -> str:
    try:
        body = exc.response.json()
    except ValueError:
        return clean_detail(exc.response.text)
    return _envelope_detail(body) or clean_detail(exc.response.text)


def _raise_for_status_error(exc: httpx.HTTPStatusError, context: str, lang: str = "en") -> NoReturn:
    status = exc.response.status_code
    detail = _error_detail(exc)
    if status == 404:
        raise_localized(
            NotFound, f"{context}: no match found ({detail}).", f"{context} ({detail}).", lang
        )
    if is_unavailable_status(status, detail):
        # A rate limit that outlasted shared/http.py's retries is the portal being
        # unavailable, not a mistake in the request (same rule as shared/arcgis.py).
        raise unavailable_status_error(context, status, detail, lang) from exc
    if _index_failure(exc):
        raise_localized(
            UpstreamUnavailable,
            f"{context}: the portal's own search is failing, whatever is asked (HTTP {status}: "
            f"{detail}). Nothing in the request needs correcting; try again later.",
            f"{context} : la recherche du portail est en panne, quelle que soit la demande "
            f"(HTTP {status} : {detail}). Rien n'est à corriger dans la demande ; réessayez "
            "plus tard.",
            lang,
        )
    if 400 <= status < 500:
        # Every other 4xx is treated as a caller-input problem, not
        # just a bare 400 - confirmed live that different CKAN deployments
        # use different status codes for the same kind of mistake (federal
        # returns 400 "Search Query Error" for a malformed fq/sort;
        # Montreal's own deployment returns 409 "Search Error" for the
        # same class of mistake). Narrowing this to status == 400 silently
        # misclassified the 409 case as an UpstreamError.
        raise_localized(
            InvalidInput,
            f"{context}: rejected the request ({detail}).",
            f"le portail a refusé la requête {context} ({detail}).",
            lang,
        )
    raise_localized(
        UpstreamError,
        f"{context} returned HTTP {status}: {detail}",
        f"{context} a renvoyé l'erreur HTTP {status} : {detail}",
        lang,
    )


async def action(
    config: CkanConfig,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    lang: str = "en",
    json_body: dict[str, Any] | None = None,
) -> Any:
    """Call one CKAN Action API method and unwrap its `{"help","success",
    "result"}` envelope, raising a typed error instead of returning one.

    `lang="fr"` gives the error messages in French; the English ones are
    unchanged. `json_body` sends the call as a POST with a JSON body instead
    of a GET (CKAN accepts both for every action): a `datastore_search`
    filter listing hundreds of values does not fit in a URL (confirmed on
    open.canada.ca 2026-11-03, where a POST with 4,000 listed dates works).
    """
    context = f"{config.source}:{method}"
    await _limiter(config).acquire()
    url = f"{config.base_url}{method}"
    try:
        if json_body is not None:
            data = await api_post(url, json_body=json_body, timeout=config.timeout)
        else:
            data = await api_get(url, params=params, timeout=config.timeout)
    except httpx.HTTPStatusError as exc:
        _raise_for_status_error(exc, context, lang)
    except httpx.HTTPError as exc:
        raise network_error(context, exc, lang) from exc
    if not isinstance(data, dict) or not data.get("success") or "result" not in data:
        # Only the error part, shortened: the whole envelope can be a full page.
        error = data.get("error") if isinstance(data, dict) else None
        detail = (
            error.get("message") or error.get("__type") if isinstance(error, dict) else None
        ) or repr(data)
        raise_localized(
            UpstreamError,
            f"{context} returned an unsuccessful envelope: {clean_detail(str(detail))}",
            f"{context} a renvoyé une enveloppe CKAN en échec : {clean_detail(str(detail))}",
            lang,
        )
    return data["result"]


def pick_translated(flat: str | None, translated: dict[str, str] | None, lang: str) -> str:
    """Pick `lang` out of a CKAN `<field>_translated` dict, falling back
    to English, then to the flat (English-default) field. Not every
    portal's multilingual extension is guaranteed to include every
    language key for every record — verify live per portal rather than
    assuming this fallback path is never hit.

    Uses `lang in translated`/`"en" in translated` rather than
    `translated.get(lang) or ...` so a genuinely empty string for the
    requested language (a publisher deliberately left it blank) is
    returned as-is instead of being treated as missing and backfilled
    from English or the flat field — the same class of bug already
    fixed once for `pick_translated_list`, applied here too.
    """
    if translated:
        if lang in translated:
            return translated[lang]
        if "en" in translated:
            return translated["en"]
    return flat or ""


def pick_translated_list(translated: dict[str, list[str]] | None, lang: str) -> list[str]:
    """List-valued counterpart to `pick_translated`.

    Uses `lang in translated` rather than `translated.get(lang) or ...`
    so a genuinely empty list for the requested language is returned
    as-is instead of being treated as missing and backfilled from
    English (a real bug found and fixed in the federal module: an empty
    French keyword list is a valid answer, not an absent translation).
    """
    if not translated:
        return []
    if lang in translated:
        return translated[lang]
    return translated.get("en") or []


def pick_fra(base_value: str, fra_value: str | None, lang: str) -> str:
    """Pick between a flat field and its `_fra`-suffixed counterpart —
    an older CKAN bilingual naming convention some deployments (e.g.
    license_list on the federal portal) use instead of `_translated`.

    Checks `fra_value is not None` rather than truthiness, so a
    genuinely empty French field is returned as-is instead of being
    treated as missing and silently replaced with the English value.
    """
    if lang == "fr" and fra_value is not None:
        return fra_value
    return base_value


def parse_dt(value: str | None) -> datetime | None:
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


def to_bool(value: object) -> bool:
    """Coerce a CKAN boolean-shaped field to a real `bool`.

    CKAN deployments are inconsistent about whether a boolean field
    arrives as a real JSON boolean or as the literal string "true"/
    "false" (confirmed live on several of this codebase's portal
    modules — e.g. license_list flags, `isopen`, `datastore_active`).
    `bool(value)` is wrong here: `bool("false")` is `True` in Python,
    since any non-empty string is truthy — it silently inverts the
    field whenever a portal sends the string form. Never use bare
    `bool(...)` on a CKAN-sourced field; use this instead.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() == "true"
    return bool(value)
