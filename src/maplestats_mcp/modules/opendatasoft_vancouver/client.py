"""HTTP client for the City of Vancouver's Opendatasoft deployment.

Field names and shapes below are verified against live responses: the
Explore API V2's `{"links": [...], "dataset": {...}}` envelope for a
single dataset (list items are `{"links": [...], "dataset": {...}}`
too, one per entry), the `metas.default`/`metas.dcat` metadata split,
and the record-query response's `{"links": [...], "records": [{"id":
..., "timestamp": ..., "size": ..., "fields": {...}}]}` shape -- see
shared/opendatasoft.py for the platform quirks common to any
Opendatasoft deployment this client relies on.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from urllib.parse import quote

from maplestats_mcp.modules.opendatasoft_vancouver import constants
from maplestats_mcp.modules.opendatasoft_vancouver.schemas import (
    DatasetDetail,
    DatasetSearchResult,
    DatasetSummary,
    DownloadLink,
    FieldInfo,
    RecordQueryResult,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.json_utils import get_or, list_or_empty
from maplestats_mcp.shared.opendatasoft import (
    OpendatasoftConfig,
    download_url,
    excerpt,
    is_aggregate,
    parse_dt,
)
from maplestats_mcp.shared.opendatasoft import (
    get_dataset as _fetch_dataset,
)
from maplestats_mcp.shared.opendatasoft import (
    query_records as _fetch_records,
)
from maplestats_mcp.shared.opendatasoft import (
    search_datasets as _fetch_search,
)

CONFIG = OpendatasoftConfig(
    source=constants.RATE_LIMIT_SOURCE,
    domain=constants.DOMAIN,
    rate_limit_per_second=constants.RATE_LIMIT_PER_SECOND,
    rate_limit_capacity=constants.RATE_LIMIT_CAPACITY,
)


# Opendatasoft dataset ids are lowercase slugs ("street-trees"). Checked before
# the id goes into a URL path, and quoted there as well.
_DATASET_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,199}$")


def _dataset_id(dataset_id: str, lang: str = "en") -> str:
    cleaned = dataset_id.strip()
    if not cleaned:
        raise_localized(
            InvalidInput,
            "dataset_id must not be empty.",
            "dataset_id ne doit pas être vide.",
            lang,
        )
    if not _DATASET_ID.match(cleaned):
        raise_localized(
            InvalidInput,
            "dataset_id must be a Vancouver dataset id such as 'street-trees' (lowercase "
            "letters, digits, hyphens), as returned by opendatasoft_vancouver_search_datasets; "
            f"got {dataset_id!r}.",
            "dataset_id doit être un identifiant de jeu de données de Vancouver comme "
            "« street-trees » (lettres minuscules, chiffres, traits d'union), tel que renvoyé "
            f"par opendatasoft_vancouver_search_datasets (reçu {dataset_id!r}).",
            lang,
        )
    return quote(cleaned, safe="")


def _dataset_summary(entry: dict[str, Any]) -> DatasetSummary:
    dataset = entry.get("dataset") or {}
    dataset_id = dataset.get("dataset_id") or ""
    meta = (dataset.get("metas") or {}).get("default") or {}
    return DatasetSummary(
        id=dataset_id,
        title=meta.get("title") or dataset_id,
        description_excerpt=excerpt(
            meta.get("description") or "", constants.DESCRIPTION_EXCERPT_LENGTH
        ),
        theme=list_or_empty(meta, "theme"),
        keyword=list_or_empty(meta, "keyword"),
        records_count=get_or(meta, "records_count", 0),
        modified=parse_dt(meta.get("modified")),
        landing_page_url=f"{constants.DATASET_LANDING_URL}{dataset_id}/",
    )


def _field_info(field: dict[str, Any]) -> FieldInfo:
    return FieldInfo(
        name=field.get("name") or "",
        label=field.get("label") or None,
        type=field.get("type") or "unknown",
        description=field.get("description") or None,
    )


async def search_datasets(
    query: str = "",
    *,
    limit: int = constants.SEARCH_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> DatasetSearchResult:
    """Search Vancouver's Opendatasoft dataset catalogue (catalogue text is English only)."""
    if limit < 1 or limit > constants.SEARCH_LIMIT_MAX:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {constants.SEARCH_LIMIT_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.SEARCH_LIMIT_MAX} (reçu {limit}).",
            lang,
        )
    if offset < 0:
        raise_localized(
            InvalidInput,
            f"offset must be >= 0, got {offset}.",
            f"offset doit être égal ou supérieur à 0 (reçu {offset}).",
            lang,
        )

    async def fetch() -> dict[str, Any]:
        return await _fetch_search(CONFIG, query=query, limit=limit, offset=offset, lang=lang)

    cache_key = f"opendatasoft-vancouver:search:{query}:{limit}:{offset}"
    result, was_cached = await cached_fetch(cache_key, constants.CACHE_TTL_SEARCH_SECONDS, fetch)
    entries = list_or_empty(result, "datasets")
    total_count = get_or(result, "total_count", len(entries))
    datasets = [_dataset_summary(entry) for entry in entries]
    return DatasetSearchResult(
        datasets=datasets,
        total_count=total_count,
        returned_count=len(datasets),
        limit=limit,
        offset=offset,
        query=query,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=f"https://{constants.DOMAIN}/api/v2/catalog/datasets",
            cached=was_cached,
            schema_name="opendatasoft_vancouver.DatasetSearchResult",
            coverage=pick(
                lang,
                f"{len(datasets)} of {total_count} total matches returned",
                f"{len(datasets)} jeux de données renvoyés sur {total_count} correspondants. "
                "Titres, descriptions, champs et valeurs tels que publiés par la Ville de Vancouver, en anglais seulement.",
            ),
            limits=pick(
                lang,
                f"limit capped at {constants.SEARCH_LIMIT_MAX} per request",
                f"limit plafonné à {constants.SEARCH_LIMIT_MAX} par requête",
            ),
            lang=lang,
        ),
    )


def _joined(value: Any) -> str | None:
    """A custom metadata value, which is a list of names or one string."""
    names = value if isinstance(value, list) else [value]
    return "; ".join(str(n).strip() for n in names if n and str(n).strip()) or None


async def get_dataset(dataset_id: str, lang: str = "en") -> DatasetDetail:
    """Get one Vancouver dataset's metadata, fields, and download links."""
    dataset_id = _dataset_id(dataset_id, lang)

    async def fetch() -> dict[str, Any]:
        return await _fetch_dataset(CONFIG, dataset_id, lang)

    result, was_cached = await cached_fetch(
        f"opendatasoft-vancouver:get_dataset:{dataset_id}",
        constants.CACHE_TTL_DATASET_SECONDS,
        fetch,
    )
    dataset = result.get("dataset") or {}
    canonical_id = dataset.get("dataset_id") or dataset_id
    meta = (dataset.get("metas") or {}).get("default") or {}
    # The City's own fields sit in `metas.custom`, each a list of names (checked live
    # 2026-12-26): `data-owner` and `data-team`, shown on the dataset's page.
    custom = (dataset.get("metas") or {}).get("custom") or {}
    return DatasetDetail(
        id=canonical_id,
        title=meta.get("title") or canonical_id,
        description=meta.get("description") or "",
        theme=list_or_empty(meta, "theme"),
        keyword=list_or_empty(meta, "keyword"),
        license_name=meta.get("license") or None,
        license_url=meta.get("license_url") or None,
        publisher=meta.get("publisher") or None,
        data_owner=_joined(custom.get("data-owner")),
        data_team=_joined(custom.get("data-team")),
        update_frequency=meta.get("update_frequency") or None,
        records_count=get_or(meta, "records_count", 0),
        modified=parse_dt(meta.get("modified")),
        fields=[_field_info(field) for field in list_or_empty(dataset, "fields")],
        landing_page_url=f"{constants.DATASET_LANDING_URL}{canonical_id}/",
        download_urls=[
            DownloadLink(format=fmt, url=download_url(CONFIG, canonical_id, fmt))
            for fmt in constants.DOWNLOAD_FORMATS
        ],
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=f"https://{constants.DOMAIN}/api/v2/catalog/datasets/{dataset_id}",
            cached=was_cached,
            schema_name="opendatasoft_vancouver.DatasetDetail",
            coverage=pick(
                lang,
                "",
                "Titres, descriptions, champs et valeurs tels que publiés par la Ville de Vancouver, en anglais seulement.",
            )
            or None,
            lang=lang,
        ),
    )


async def query_records(
    dataset_id: str,
    *,
    select: str | None = None,
    where: str | None = None,
    order_by: str | None = None,
    query: str | None = None,
    group_by: str | None = None,
    limit: int = constants.RECORDS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> RecordQueryResult:
    """Query records from one Vancouver dataset with ODSQL filtering/sorting; ``lang`` is accepted for consistency.

    ``where`` is raw ODSQL (e.g. ``"service_category_1 = 'Housing'"``);
    ``query`` runs a full-text ``search(*, "...")`` match (a double-quoted literal, so apostrophes work). If both are given,
    a record must meet both -- see shared/opendatasoft.py.
    """
    dataset_id = _dataset_id(dataset_id, lang)
    if limit < 1 or limit > constants.RECORDS_LIMIT_MAX:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {constants.RECORDS_LIMIT_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.RECORDS_LIMIT_MAX} (reçu {limit}).",
            lang,
        )
    if offset < 0:
        raise_localized(
            InvalidInput,
            f"offset must be >= 0, got {offset}.",
            f"offset doit être égal ou supérieur à 0 (reçu {offset}).",
            lang,
        )

    async def fetch() -> dict[str, Any]:
        return await _fetch_records(
            CONFIG,
            dataset_id,
            select=select,
            where=where,
            order_by=order_by,
            query=query,
            group_by=group_by,
            limit=limit,
            offset=offset,
            lang=lang,
        )

    # The clauses are free text and can hold ":", so joining them with ":" let
    # select="a", where="b:c" and select="a:b", where="c" share a key. Hash a JSON
    # dump of the parameters instead, as proactive_disclosure does.
    parameters = {
        "select": select,
        "where": where,
        "order_by": order_by,
        "query": query,
        "group_by": group_by,
        "limit": limit,
        "offset": offset,
    }
    digest = hashlib.sha256(json.dumps(parameters, sort_keys=True).encode()).hexdigest()
    cache_key = f"opendatasoft-vancouver:records:{dataset_id}:{digest}"
    result, was_cached = await cached_fetch(cache_key, constants.CACHE_TTL_RECORDS_SECONDS, fetch)
    aggregate = is_aggregate(select, group_by)
    if aggregate:
        # One flat row per group; the portal gives no number of groups.
        rows = list_or_empty(result, "aggregations")
    else:
        entries = list_or_empty(result, "records")
        rows = [entry.get("record", {}).get("fields", {}) for entry in entries]
    total_count = get_or(result, "total_count", len(rows))
    endpoint = "aggregates" if aggregate else "records"
    return RecordQueryResult(
        dataset_id=dataset_id,
        rows=rows,
        returned_count=len(rows),
        total_count=total_count,
        limit=limit,
        offset=offset,
        select=select,
        where=where,
        order_by=order_by,
        query=query,
        group_by=group_by,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=f"https://{constants.DOMAIN}/api/v2/catalog/datasets/{dataset_id}/{endpoint}",
            cached=was_cached,
            schema_name="opendatasoft_vancouver.RecordQueryResult",
            coverage=pick(
                lang,
                f"{len(rows)} aggregate rows returned; the portal gives no total number of "
                "groups, so a full page (limit rows) may have more after it"
                if aggregate
                else f"{len(rows)} of {total_count} total matching records returned",
                f"{len(rows)} lignes agrégées renvoyées ; le portail ne donne pas le nombre "
                "total de groupes : une page pleine (limit lignes) peut en précéder d'autres"
                if aggregate
                else f"{len(rows)} enregistrements renvoyés sur {total_count} correspondants ; "
                "champs et valeurs tels que publiés par la Ville de Vancouver, en anglais",
            ),
            limits=pick(
                lang,
                f"records capped at {constants.RECORDS_LIMIT_MAX} per request",
                f"enregistrements plafonnés à {constants.RECORDS_LIMIT_MAX} par requête",
            ),
            lang=lang,
        ),
    )
