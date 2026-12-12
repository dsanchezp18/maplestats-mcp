"""Ontario's Public Sector Salary Disclosure through ontario.ca's own search service.

Ontario's yearly lists are 25 to 49 MB CSVs from 2020 on (404,926 rows in
2025), over the module's FILE_MAX_BYTES, and keeping several years parsed would
take far more memory than BC's 22 MB. The page that shows each list
(ontario.ca/public-sector-salary-disclosure/<year>/all-sectors-and-seconded-
employees/) fills its table from an Elasticsearch service on the same host,
GET https://www.ontario.ca/<index>/_search?source=<query JSON>&source_content_
type=application/json, one index per year (es_pssd_<year>_compendium_en). This
module sends that service the filters and aggregations a call needs, so no file
is downloaded and nothing large is kept. The maintainer approved using it on
2026-12-11.

Confirmed live 2026-12-11:

- Indexes exist for 2021-2025; 2020 and earlier answer index_not_found (those
  years are CSVs on data.ontario.ca, listed in caveats, not queried).
- Several indexes go in one URL, comma-separated; hits carry `_index`, which is
  also sortable and a terms-aggregation field, so one request gives per-year
  results.
- `Salary` is numeric (stats, percentiles, histogram and range work; values
  are stored at single precision, so a sort value reads 504495.62 for
  "504495.61" and sums are exact to the cent per row at best). The text fields
  (Sector, Last Name, First Name, Employer, Job Title) have a `.folded`
  sub-field for accent- and case-free matching and no keyword field: no terms
  aggregation or sort on them, so sectors are counted with a `filters`
  aggregation of match_phrase queries (constants.ON.sectors) and a name sort is
  refused.
- `percentiles` is an estimate (TDigest): two calls on 2025 gave medians of
  122,692.71 and 122,719.20. `track_total_hits` gives exact totals past 10,000.
- from + size may not pass 10,000 (index.max_result_window).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from typing import Any

import httpx

from maplestats_mcp.modules.salary_disclosure import categories, client, constants
from maplestats_mcp.modules.salary_disclosure.client import YearFile
from maplestats_mcp.modules.salary_disclosure.constants import Jurisdiction
from maplestats_mcp.modules.salary_disclosure.schemas import (
    GroupBy,
    SalaryGroup,
    SalaryRow,
    SalarySearchResult,
    SalarySummary,
    SortOrder,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import raise_localized
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError
from maplestats_mcp.shared.http import api_get
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.upstream_text import clean_detail, network_error

HOST = "https://www.ontario.ca"
# The first year with a search index (2020 and earlier answer index_not_found).
FIRST_INDEXED_YEAR = 2021
_INDEX_YEAR = re.compile(r"es_pssd_(\d{4})_compendium")
_FILE_DATE = re.compile(r"-(\d{4}-\d{2}-\d{2})\.csv$")
_FILE_ID = re.compile(r"/Compendium/([0-9A-Fa-f-]{36})/")
_STATS = {
    "s": {"stats": {"field": "Salary"}},
    "p": {"percentiles": {"field": "Salary", "percents": [50]}},
}


def _limiter():
    return get_limiter("salary-disclosure-on", rate=constants.ONTARIO_RATE_PER_SECOND, capacity=1.0)


async def _get(url: str, params: dict[str, str] | None, context: str, lang: str) -> Any:
    await _limiter().acquire()
    try:
        return await api_get(url, params=params, timeout=constants.ONTARIO_TIMEOUT_SECONDS)
    except httpx.HTTPStatusError as exc:
        detail = _es_reason(exc.response)
        raise_localized(
            UpstreamError,
            f"{context}: ontario.ca answered HTTP {exc.response.status_code} ({detail}).",
            f"{context} : ontario.ca a répondu HTTP {exc.response.status_code} ({detail}).",
            lang,
        )
    except httpx.HTTPError as exc:
        raise network_error(context, exc, lang) from exc


def _es_reason(response: httpx.Response) -> str:
    try:
        error = response.json().get("error", {})
    except (ValueError, AttributeError):
        return clean_detail(response.text[:200])
    if isinstance(error, dict):
        causes = error.get("root_cause") or [error]
        first = causes[0] if causes and isinstance(causes[0], dict) else error
        return clean_detail(str(first.get("reason") or first.get("type") or error))
    return clean_detail(str(error))


# --- years -----------------------------------------------------------------------------


def files_from_index(index: dict[str, Any]) -> list[YearFile]:
    """One entry per year with a search index, from pssdfiles.json, oldest first."""
    files: list[YearFile] = []
    for key, sets in index.items():
        if not (isinstance(key, str) and key.isdigit() and isinstance(sets, dict)):
            continue
        year = int(key)
        english = (sets.get("Compendium") or {}).get("en") or {}
        path = english.get("csv") if isinstance(english, dict) else None
        if year < FIRST_INDEXED_YEAR or not isinstance(path, str) or not path:
            continue
        stamp = _FILE_DATE.search(path)
        ident = _FILE_ID.search(path)
        files.append(
            YearFile(
                fiscal_year=year,
                resource_id=ident.group(1) if ident else path,
                name=f"Public sector salary disclosure {year}: all sectors and seconded employees",
                url=path if path.startswith("http") else f"{HOST}{path}",
                last_modified=stamp.group(1) if stamp else None,
                size=None,
            )
        )
    return sorted(files, key=lambda f: f.fiscal_year)


async def year_files(spec: Jurisdiction, lang: str) -> tuple[list[YearFile], bool]:
    url = spec.files_index_url or ""

    async def fetch() -> list[YearFile]:
        data = await _get(url, None, "salary_disclosure:on files index", lang)
        files = files_from_index(data if isinstance(data, dict) else {})
        if not files:
            raise_localized(
                UpstreamError,
                f"{url} lists no year from {FIRST_INDEXED_YEAR} on.",
                f"{url} ne liste aucune année à partir de {FIRST_INDEXED_YEAR}.",
                lang,
            )
        return files

    return await cached_fetch("salary_disclosure:on:files", constants.CATALOGUE_TTL, fetch)


def _indexes(spec: Jurisdiction, years: Sequence[int]) -> str:
    pattern = spec.search_index or ""
    return ",".join(pattern.format(year=year) for year in years)


def _year_of_index(index: str) -> int | None:
    match = _INDEX_YEAR.search(index)
    return int(match.group(1)) if match else None


async def query(
    spec: Jurisdiction, years: Sequence[int], body: dict[str, Any], lang: str
) -> tuple[dict[str, Any], bool]:
    """One search over the years' indexes, cached for YEAR_TTL by its exact query."""
    indexes = _indexes(spec, years)
    source = json.dumps(body, separators=(",", ":"), sort_keys=True)
    digest = hashlib.sha256(f"{indexes}|{source}".encode()).hexdigest()[:32]

    async def fetch() -> dict[str, Any]:
        data = await _get(
            f"{HOST}/{indexes}/_search",
            {"source": source, "source_content_type": "application/json"},
            "salary_disclosure:on search",
            lang,
        )
        if not isinstance(data, dict) or not isinstance(data.get("hits"), dict):
            raise_localized(
                UpstreamError,
                "salary_disclosure:on search: ontario.ca's answer has no hits.",
                "salary_disclosure:on search : la réponse d'ontario.ca n'a pas de résultats.",
                lang,
            )
        return data

    return await cached_fetch(f"salary_disclosure:on:es:{digest}", constants.YEAR_TTL, fetch)


async def row_counts(
    spec: Jurisdiction, files: Sequence[YearFile], lang: str
) -> tuple[dict[int, int], bool]:
    years = [f.fiscal_year for f in files]
    body = {
        "size": 0,
        "track_total_hits": True,
        "aggs": {"y": {"terms": {"field": "_index", "size": 50}}},
    }
    data, cached = await query(spec, years, body, lang)
    counts: dict[int, int] = {}
    for bucket in ((data.get("aggregations") or {}).get("y") or {}).get("buckets") or []:
        year = _year_of_index(str(bucket.get("key") or ""))
        if year is not None:
            counts[year] = int(bucket.get("doc_count") or 0)
    return counts, cached


# --- filters ---------------------------------------------------------------------------


def _refuse_category(lang: str) -> None:
    raise_localized(
        InvalidInput,
        "Ontario rows are not grouped into inferred_category (its lists are read through "
        "ontario.ca's search, not in full): filter with position_title or employer, or group "
        "by sector.",
        "les lignes de l'Ontario n'ont pas d'inferred_category (ses listes sont lues par la "
        "recherche d'ontario.ca, pas en entier) : filtrez par position_title ou employer, ou "
        "regroupez par secteur.",
        lang,
    )


def es_filters(
    *,
    name: str | None = None,
    position_title: str | None = None,
    employer: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
) -> list[dict[str, Any]]:
    """The query clauses for the module's filters: every word must match."""
    clauses: list[dict[str, Any]] = []
    if name and name.strip():
        clauses.append(
            {
                "multi_match": {
                    "query": name.strip(),
                    "type": "cross_fields",
                    "fields": ["Last Name.folded", "First Name.folded"],
                    "operator": "and",
                }
            }
        )
    if position_title and position_title.strip():
        clauses.append(
            {"match": {"Job Title.folded": {"query": position_title.strip(), "operator": "and"}}}
        )
    if employer and employer.strip():
        clauses.append(
            {"match": {"Employer.folded": {"query": employer.strip(), "operator": "and"}}}
        )
    bounds: dict[str, float] = {}
    if min_amount is not None:
        bounds["gte"] = min_amount
    if max_amount is not None:
        bounds["lte"] = max_amount
    if bounds:
        clauses.append({"range": {"Salary": bounds}})
    return clauses


def _query_part(clauses: list[dict[str, Any]]) -> dict[str, Any]:
    return {"bool": {"filter": clauses}} if clauses else {"match_all": {}}


def _number(value: object) -> float | None:
    try:
        return float(str(value).replace(",", "").replace("$", "").strip())
    except ValueError:
        return None


_SORTS: dict[str, list[dict[str, str]]] = {
    "amount_desc": [{"Salary": "desc"}, {"_index": "desc"}],
    "amount_asc": [{"Salary": "asc"}, {"_index": "desc"}],
    "fiscal_year_desc": [{"_index": "desc"}, {"Salary": "desc"}],
    "fiscal_year_asc": [{"_index": "asc"}, {"Salary": "desc"}],
}


def row_of(hit: dict[str, Any], include_names: bool) -> SalaryRow | None:
    source = hit.get("_source")
    if not isinstance(source, dict):
        return None
    amount = _number(source.get("Salary"))
    year = _year_of_index(str(hit.get("_index") or "")) or _number(source.get("Year"))
    if amount is None or year is None:
        return None
    last = str(source.get("Last Name") or "").strip()
    first = str(source.get("First Name") or "").strip()
    title = str(source.get("Job Title") or "").strip()
    return SalaryRow(
        fiscal_year=int(year),
        name=(f"{last}, {first}" if first else last) if include_names else None,
        position_title=title,
        inferred_category=categories.classify(title),  # type: ignore[arg-type]
        amount=amount,
        employer=str(source.get("Employer") or "").strip() or None,
        sector=str(source.get("Sector") or "").strip() or None,
        benefits=_number(source.get("Benefits")),
    )


# --- search ----------------------------------------------------------------------------


async def search(
    spec: Jurisdiction,
    *,
    fiscal_year: int | None,
    fiscal_year_from: int | None,
    fiscal_year_to: int | None,
    name: str | None,
    position_title: str | None,
    inferred_category: str | None,
    min_amount: float | None,
    max_amount: float | None,
    sort: SortOrder,
    limit: int,
    offset: int,
    include_names: bool,
    employer: str | None,
    lang: str,
) -> SalarySearchResult:
    if inferred_category is not None:
        _refuse_category(lang)
    if sort == "name":
        raise_localized(
            InvalidInput,
            "Ontario's search service cannot sort by name: sort by amount or year, and filter "
            "by name.",
            "le service de recherche de l'Ontario ne peut pas trier par nom : triez par montant "
            "ou par année, et filtrez par nom.",
            lang,
        )
    if offset + limit > constants.SEARCH_WINDOW_MAX:
        raise_localized(
            InvalidInput,
            f"offset + limit may not pass {constants.SEARCH_WINDOW_MAX:,} for Ontario (its "
            "search service's limit): narrow the search with filters instead of paging deeper.",
            f"offset + limit ne peut dépasser {constants.SEARCH_WINDOW_MAX} pour l'Ontario "
            "(limite de son service de recherche) : resserrez la recherche avec des filtres.",
            lang,
        )
    files, files_cached = await year_files(spec, lang)
    chosen = client.select_years(files, fiscal_year, fiscal_year_from, fiscal_year_to, lang, spec)
    clauses = es_filters(
        name=name,
        position_title=position_title,
        employer=employer,
        min_amount=min_amount,
        max_amount=max_amount,
    )
    body = {
        "size": limit,
        "from": offset,
        "track_total_hits": True,
        "query": _query_part(clauses),
        "sort": _SORTS[sort],
    }
    data, cached = await query(spec, [f.fiscal_year for f in chosen], body, lang)
    hits = data["hits"]
    total = hits.get("total")
    total_matches = int(total.get("value") or 0) if isinstance(total, dict) else int(total or 0)
    rows = [
        row
        for hit in hits.get("hits") or []
        if isinstance(hit, dict) and (row := row_of(hit, include_names)) is not None
    ]
    return SalarySearchResult(
        jurisdiction="on",
        fiscal_years=[f.fiscal_year for f in chosen],
        total_matches=total_matches,
        offset=offset,
        limit=limit,
        sort=sort,
        rows=rows,
        include_names=include_names,
        filters=client.filters_of(
            name=name,
            position_title=position_title,
            min_amount=min_amount,
            max_amount=max_amount,
            employer=employer,
        ),
        dataset_url=spec.dataset_url,
        provenance=client.provenance_for(
            spec,
            chosen,
            cached=files_cached and cached,
            schema="SalarySearchResult",
            lang=lang,
            url=spec.dataset_url,
        ),
    )


# --- summarize -------------------------------------------------------------------------


def _inner(group_by: str, band_width: int, spec: Jurisdiction) -> dict[str, Any] | None:
    """The aggregation under each year (or at the top), for bands or sectors."""
    if group_by in ("salary_band", "fiscal_year_and_salary_band"):
        return {
            "histogram": {"field": "Salary", "interval": band_width, "min_doc_count": 1},
            "aggs": _STATS,
        }
    if group_by in ("sector", "fiscal_year_and_sector"):
        return {
            "filters": {
                "filters": {
                    label: {"match_phrase": {"Sector": phrase}} for label, phrase in spec.sectors
                }
            },
            "aggs": _STATS,
        }
    return None


def _figures(bucket: dict[str, Any]) -> tuple[int, float, float, float, float] | None:
    stats = bucket.get("s") or {}
    count = int(stats.get("count") or 0)
    if not count:
        return None
    values = (bucket.get("p") or {}).get("values") or {}
    median = values.get("50.0")
    return (
        count,
        float(stats.get("sum") or 0.0),
        float(median if median is not None else stats.get("avg") or 0.0),
        # Stored at single precision: 100000.68 comes back as 100000.6796875.
        round(float(stats.get("min") or 0.0), 2),
        round(float(stats.get("max") or 0.0), 2),
    )


def _inner_groups(
    spec: Jurisdiction,
    lang: str,
    agg: dict[str, Any],
    group_by: str,
    band_width: int,
    year: int | None,
) -> list[SalaryGroup]:
    groups: list[SalaryGroup] = []
    buckets = agg.get("buckets")
    if isinstance(buckets, dict):  # filters: {label: bucket}
        items = list(buckets.items())
    else:
        items = [(None, b) for b in buckets or []]
    for label, bucket in items:
        if not isinstance(bucket, dict) or (figures := _figures(bucket)) is None:
            continue
        count, total, median, low, high = figures
        by_band = group_by in ("salary_band", "fiscal_year_and_salary_band")
        groups.append(
            client.make_group(
                spec,
                lang,
                count=count,
                total=total,
                median=median,
                low=low,
                high=high,
                fiscal_year=year,
                band_from=int(float(bucket.get("key") or 0)) if by_band else None,
                band_width=band_width if by_band else None,
                sector=label,
            )
        )
    return groups


async def summarize(
    spec: Jurisdiction,
    *,
    group_by: GroupBy,
    fiscal_year: int | None,
    fiscal_year_from: int | None,
    fiscal_year_to: int | None,
    position_title: str | None,
    inferred_category: str | None,
    min_amount: float | None,
    max_amount: float | None,
    band_width: int,
    employer: str | None,
    lang: str,
) -> SalarySummary:
    if inferred_category is not None or group_by in (
        "inferred_category",
        "fiscal_year_and_category",
    ):
        _refuse_category(lang)
    files, files_cached = await year_files(spec, lang)
    chosen = client.select_years(files, fiscal_year, fiscal_year_from, fiscal_year_to, lang, spec)
    clauses = es_filters(
        position_title=position_title,
        employer=employer,
        min_amount=min_amount,
        max_amount=max_amount,
    )
    by_year = group_by.startswith("fiscal_year")
    inner = _inner(group_by, band_width, spec)
    aggs: dict[str, Any] = {"all": {"stats": {"field": "Salary"}}}
    if by_year:
        per_year: dict[str, Any] = {"terms": {"field": "_index", "size": 50}, "aggs": dict(_STATS)}
        if inner is not None:
            per_year["aggs"] = {"g": inner}
        aggs["y"] = per_year
    elif inner is not None:
        aggs["g"] = inner
    body = {"size": 0, "track_total_hits": True, "query": _query_part(clauses), "aggs": aggs}
    data, cached = await query(spec, [f.fiscal_year for f in chosen], body, lang)
    result = data.get("aggregations") or {}

    groups: list[SalaryGroup] = []
    if by_year:
        for bucket in (result.get("y") or {}).get("buckets") or []:
            year = _year_of_index(str(bucket.get("key") or ""))
            if inner is not None:
                groups += _inner_groups(
                    spec, lang, bucket.get("g") or {}, group_by, band_width, year
                )
            elif (figures := _figures(bucket)) is not None:
                count, total, median, low, high = figures
                groups.append(
                    client.make_group(
                        spec,
                        lang,
                        count=count,
                        total=total,
                        median=median,
                        low=low,
                        high=high,
                        fiscal_year=year,
                    )
                )
    else:
        groups = _inner_groups(spec, lang, result.get("g") or {}, group_by, band_width, None)
    client.sort_groups(groups, group_by)

    overall = result.get("all") or {}
    method = pick(
        lang,
        "Computed by Ontario's own search service (the one behind its salary disclosure "
        f"table) over every row of the {len(chosen)} year(s) that matches the filters: count, "
        "sum, mean, minimum and maximum are exact over the stored salaries (kept at single "
        "precision, so sums can differ from the CSV by a few cents a row); medians are the "
        "service's percentile estimate (TDigest, within about 0.1%). Sectors are counted by "
        "matching each sector's name. Salary bands run from band_from up to, not including, "
        "band_to.",
        "Calculé par le service de recherche de l'Ontario (celui de son tableau de "
        f"divulgation) sur toutes les lignes des {len(chosen)} années qui passent les "
        "filtres : nombre, somme, moyenne, minimum et maximum sont exacts sur les salaires "
        "stockés (en simple précision, d'où un écart possible de quelques cents par ligne "
        "avec le CSV) ; les médianes sont l'estimation de percentile du service (TDigest, à "
        "environ 0,1 % près). Les secteurs sont comptés d'après leur nom. Une tranche va de "
        "band_from inclus à band_to exclu.",
    )
    years = [f.fiscal_year for f in chosen]
    by_band = group_by in ("salary_band", "fiscal_year_and_salary_band")
    return SalarySummary(
        jurisdiction="on",
        group_by=group_by,
        fiscal_years=years,
        threshold=client.summary_threshold(spec, years),
        groups=groups,
        total_count=int(overall.get("count") or 0),
        total_amount=round(float(overall.get("sum") or 0.0), 2),
        band_width=band_width if by_band else None,
        filters=client.filters_of(
            position_title=position_title,
            min_amount=min_amount,
            max_amount=max_amount,
            employer=employer,
        ),
        dataset_url=spec.dataset_url,
        method=method,
        provenance=client.provenance_for(
            spec,
            chosen,
            cached=files_cached and cached,
            schema="SalarySummary",
            lang=lang,
            url=spec.dataset_url,
        ),
    )
