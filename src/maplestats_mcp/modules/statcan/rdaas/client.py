"""HTTP client for StatCan's Reference Data as a Service (RDaaS).

All 12 endpoints from the live OpenAPI spec (see constants.py). Response
`@id` URLs are kept as-is (they're stable, dereferenceable identifiers);
callers pass just the trailing id segment to detail endpoints, matching
what the spec's `{id}` path parameter expects.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from maplestats_mcp.modules.statcan.lang import say
from maplestats_mcp.modules.statcan.rdaas import constants
from maplestats_mcp.modules.statcan.rdaas.schemas import (
    ClassificationCategoriesDetailed,
    ClassificationCategory,
    ClassificationDetail,
    ClassificationExclusion,
    ClassificationExclusions,
    ClassificationIndexEntry,
    ClassificationIndexes,
    ClassificationLevel,
    ClassificationSearchResult,
    ClassificationSummary,
    CodeMapEntry,
    CodeMapList,
    ConcordanceDetail,
    ConcordanceSearchResult,
    ConcordanceSummary,
    FilterOption,
    SearchFacets,
    SearchFilters,
    TermExclusion,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.http import NotJsonResponse, api_get
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.rate_limiter import get_limiter


def _limiter():
    return get_limiter(
        constants.RATE_LIMIT_SOURCE,
        rate=constants.RATE_LIMIT_PER_SECOND,
        capacity=constants.RATE_LIMIT_CAPACITY,
    )


def _say(lang: str, en: str, fr: str) -> str:
    return say(en, fr, lang)


class _NotJson(UpstreamError):
    """A 200 whose body is not JSON (an outage or maintenance page): always an error."""


class _EmptyBody(_NotJson):
    """A 200 with a blank body: the one non-JSON answer `_get_or_empty` reads as "no data"."""


async def _get(
    path: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    lang: str = "en",
) -> Any:
    await _limiter().acquire()
    url = f"{constants.BASE_URL}{path}"
    try:
        return await api_get(url, params=params, headers=headers, timeout=60.0)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 404:
            # Confirmed live: a well-formed but nonexistent id raises here
            # before any caller-side `if not obj.get("@id")` check ever
            # runs — api_get already calls raise_for_status(). Translate
            # once, centrally, rather than per detail-fetch function.
            raise NotFound(
                _say(
                    lang,
                    f"No RDaaS resource found at {path!r}",
                    f"Aucune ressource RDaaS trouvée à {path!r}",
                )
            ) from exc
        if status in (429, 500, 502, 503, 504):
            raise UpstreamUnavailable(
                _say(
                    lang,
                    f"RDaaS answered HTTP {status} (already retried). Try again shortly.",
                    f"RDaaS a répondu HTTP {status} (déjà réessayé). Réessayez sous peu.",
                )
            ) from exc
        raise UpstreamError(
            _say(lang, f"RDaaS answered HTTP {status}.", f"RDaaS a répondu HTTP {status}.")
        ) from exc
    except httpx.DecodingError as exc:
        # A 200 that is not JSON: shared/http.py raises its NotJsonResponse, a
        # DecodingError, which must not reach the caller untyped. A blank body is
        # told apart from a page with content (an HTML maintenance page) because
        # only the first is the live NAICS quirk `_get_or_empty` reads as "no data";
        # a page must stay an error, or it would be cached as "no categories".
        if isinstance(exc, NotJsonResponse) and not exc.body_start.strip():
            raise _EmptyBody(
                _say(
                    lang,
                    "RDaaS answered with an empty body. Try again shortly.",
                    "RDaaS a répondu par un corps vide. Réessayez sous peu.",
                )
            ) from exc
        raise _NotJson(
            _say(
                lang,
                "RDaaS answered with a page that is not JSON. Try again shortly.",
                "RDaaS a répondu par une page qui n'est pas du JSON. Réessayez sous peu.",
            )
        ) from exc
    except httpx.HTTPError as exc:
        raise UpstreamUnavailable(
            _say(
                lang,
                "RDaaS did not respond in time (already retried). Try again shortly.",
                "RDaaS n'a pas répondu à temps (déjà réessayé). Réessayez sous peu.",
            )
        ) from exc


_VALID_RESOURCE_ID = re.compile(r"^[A-Za-z0-9_-]+$")


def _resource_id(rdaas_url_or_id: str, lang: str = "en") -> str:
    """RDaaS accepts either a bare id or its full resource URL; normalize
    to the bare id since that's what the path template expects.

    The result is interpolated directly into both the request URL and
    the cache key, so it is validated here rather than trusted — a
    caller-supplied id containing "?", "#", ":", or whitespace must not
    be able to smuggle a query string or fragment into the upstream
    request or collide with an unrelated cache key. (A "/"-containing
    value is already reduced to its final segment above, so directory
    traversal is not a separate risk here.)
    """
    resource_id = rdaas_url_or_id.rsplit("/", 1)[-1]
    if not _VALID_RESOURCE_ID.match(resource_id):
        raise InvalidInput(
            _say(
                lang,
                f"{rdaas_url_or_id!r} is not a valid RDaaS resource id or URL. Take the id "
                "from rdaas_search_concordances or rdaas_search_classifications (query=...).",
                f"{rdaas_url_or_id!r} n'est pas un identifiant ni une URL de ressource RDaaS "
                "valide. Prenez l'identifiant dans rdaas_search_concordances ou "
                "rdaas_search_classifications (query=...).",
            )
        )
    return resource_id


def _facets_from_json(obj: dict[str, Any]) -> SearchFacets:
    # `.get(key, {})` crashes on an explicit JSON null (see shared/json_utils.py).
    facets = obj.get("facets") or {}
    return SearchFacets(status=facets.get("status") or {}, audience=facets.get("audience") or {})


def _classification_summary(entry: dict[str, Any]) -> ClassificationSummary:
    return ClassificationSummary(
        id=entry.get("@id", ""),
        name=entry.get("name", ""),
        abbreviation=entry.get("abbreviation"),
        audience=entry.get("audience", ""),
        status=entry.get("status", ""),
        version_number=entry.get("versionNumber"),
        valid_from=entry.get("validFrom"),
        last_updated=entry.get("lastUpdated"),
        code_count=entry.get("codeCount"),
        level_count=entry.get("levelCount"),
    )


async def _search(
    kind: str,
    query: str,
    *,
    start: int,
    limit: int,
    audience: list[str] | None,
    status: list[str] | None,
    lang: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Shared search call for classifications and concordances (`kind` is the path
    segment). Returns the raw response and its @graph entries."""
    params: dict[str, Any] = {
        "start": start,
        "limit": min(limit, constants.MAX_SEARCH_LIMIT),
        "lang": lang,
    }
    if query:
        params["q"] = query
    if audience:
        params["audience"] = audience
    if status:
        params["status"] = status
    obj = await _get(f"/search/{kind}", params=params, lang=lang)
    results_obj = obj.get("results") or obj
    return obj, list_or_empty(results_obj, "@graph")


async def search_classifications(
    query: str = "",
    *,
    start: int = 0,
    limit: int = constants.DEFAULT_SEARCH_LIMIT,
    audience: list[str] | None = None,
    status: list[str] | None = None,
    lang: str = "en",
) -> ClassificationSearchResult:
    obj, entries = await _search(
        "classifications",
        query,
        start=start,
        limit=limit,
        audience=audience,
        status=status,
        lang=lang,
    )
    return ClassificationSearchResult(
        results=[_classification_summary(e) for e in entries],
        found=obj.get("found", len(entries)),
        start=obj.get("start", start),
        limit=obj.get("limit", limit),
        facets=_facets_from_json(obj),
        provenance=make_provenance(
            source="statcan-rdaas",
            url=f"{constants.BASE_URL}/search/classifications",
            cached=False,
            schema_name="statcan.rdaas.ClassificationSearchResult",
            lang=lang,
        ),
    )


async def _search_filters(kind: str, lang: str = "en") -> SearchFilters:
    entries = await _get(f"/search/{kind}/filters", lang=lang)
    return SearchFilters(
        filters=[FilterOption(parameter=e["parameter"], values=e["values"]) for e in entries],
        provenance=make_provenance(
            source="statcan-rdaas",
            url=f"{constants.BASE_URL}/search/{kind}/filters",
            cached=False,
            schema_name="statcan.rdaas.SearchFilters",
            lang=lang,
        ),
    )


async def get_classification_search_filters(lang: str = "en") -> SearchFilters:
    return await _search_filters("classifications", lang)


async def get_classification(classification_id: str, *, lang: str = "en") -> ClassificationDetail:
    resource_id = _resource_id(classification_id, lang)
    cache_key = f"rdaas:classification:{resource_id}:{lang}"

    async def fetch() -> dict[str, Any]:
        return await _get(f"/classification/{resource_id}", params={"lang": lang}, lang=lang)

    obj, was_cached = await cached_fetch(cache_key, constants.CACHE_TTL_SECONDS, fetch)
    if not obj.get("@id"):
        raise NotFound(
            _say(
                lang,
                f"No classification found for id {resource_id!r}",
                f"Aucune classification trouvée pour l'identifiant {resource_id!r}.",
            )
        )

    levels = [
        ClassificationLevel(
            id=lvl.get("@id", ""),
            level_depth=lvl.get("levelDepth", 0),
            name=lvl.get("name", ""),
            code_count=lvl.get("codeCount", 0),
        )
        for lvl in list_or_empty(obj, "levels")
    ]
    return ClassificationDetail(
        id=obj.get("@id", ""),
        name=obj.get("name", ""),
        abbreviation=obj.get("abbreviation"),
        audience=obj.get("audience", ""),
        status=obj.get("status", ""),
        standard_status=obj.get("standardStatus"),
        is_harmonized=obj.get("isHarmonized"),
        catalogue_number=obj.get("catalogueNumber"),
        version_name=obj.get("versionName"),
        valid_from=obj.get("validFrom"),
        release_date=obj.get("releaseDate"),
        last_updated=obj.get("lastUpdated"),
        background=obj.get("background"),
        related_classification_ids=list_or_empty(obj, "relatedClassifications"),
        levels=levels,
        provenance=make_provenance(
            source="statcan-rdaas",
            url=f"{constants.BASE_URL}/classification/{resource_id}",
            cached=was_cached,
            schema_name="statcan.rdaas.ClassificationDetail",
            lang=lang,
        ),
    )


async def _get_or_empty(
    path: str, *, params: dict[str, Any] | None = None, lang: str = "en"
) -> dict[str, Any]:
    """GET, treating a 200-with-empty-body response as "no data" (`{}`).

    Verified live: `/classification/{id}/categories/detailed` returns
    HTTP 200 with a zero-byte body for the CURRENT released NAICS
    classification specifically (2022.1.0, id MJRdRiFsfmJAprtT) — this
    is not true of NAICS in general: every retired NAICS version tried
    (e.g. 2017.3.0, id S049Pjk4RIUgw6j2, ~434KB) and the NAICS Trade
    Variant (id oufGyF9pTCpcm8OJ, ~381KB) return full category data,
    and NAICS 2022.1.0's own `/indexes` endpoint separately returns
    ~8MB of data — so this is an upstream gap specific to this one
    classification id's `/categories/detailed` (and `/exclusions`)
    response, not a general "NAICS has no data" situation. A caller
    who needs the current NAICS 2022 code list despite this gap can
    get it indirectly via the "NAICS Canada 2017.3.0 to 2022.1.0"
    concordance (rdaas_search_concordances) — its `target_code`/
    `target_descriptor` fields are real current-NAICS codes and
    descriptions, confirmed live. A plain `response.json()` on an
    empty body raises a JSON decode error, so this wrapper treats
    that specific failure as "empty" rather than letting it propagate
    as an unrelated parsing exception.

    Only a blank body counts as empty. A 200 carrying anything else that is
    not JSON (an HTML outage or maintenance page) is an upstream fault: it
    raises, so the caller never caches it for 24 hours as "no categories".
    """
    try:
        return await _get(path, params=params, lang=lang)
    except _EmptyBody:
        return {}


def _graph_entries(obj: dict[str, Any]) -> list[dict[str, Any]]:
    return list_or_empty(obj, "@graph")


def _exclusion_from_json(e: dict[str, Any]) -> ClassificationExclusion:
    return ClassificationExclusion(
        id=e.get("@id", ""),
        source_id=e.get("source", ""),
        source_code_value=e.get("sourceCodeValue", ""),
        term=e.get("term", ""),
        target_id=e.get("target", ""),
        target_code_value=e.get("targetCodeValue", ""),
    )


def _index_entry_from_json(e: dict[str, Any]) -> ClassificationIndexEntry:
    return ClassificationIndexEntry(
        id=e.get("@id", ""),
        index_id=int(e.get("indexId", 0)),
        primary_term=e.get("primaryTerm"),
        other_examples=list_or_empty(e, "otherExamples"),
        illustrative_examples=list_or_empty(e, "illustrativeExamples"),
        inclusions=list_or_empty(e, "inclusions"),
        internal_examples=list_or_empty(e, "internalExamples"),
        index_code_id=e.get("indexCode"),
        index_code_value=e.get("indexCodeValue"),
        index_code_descriptor=e.get("indexCodeDescriptor"),
    )


def _check_page(limit: int, offset: int, lang: str) -> None:
    if limit < 1 or limit > constants.MAX_LIST_LIMIT:
        raise InvalidInput(
            _say(
                lang,
                f"limit must be between 1 and {constants.MAX_LIST_LIMIT}, got {limit}.",
                f"limit doit être entre 1 et {constants.MAX_LIST_LIMIT}, reçu {limit}.",
            )
        )
    if offset < 0:
        raise InvalidInput(_say(lang, "offset must be >= 0.", "offset doit être >= 0."))


def _page_note(returned: int, total: int, offset: int, lang: str = "en") -> str | None:
    if offset + returned >= total:
        return None
    return _say(
        lang,
        f"returned {returned} of {total} matching entries; use limit/offset or query for the rest",
        f"{returned} des {total} entrées correspondantes renvoyées ; utilisez limit/offset ou "
        "query pour la suite",
    )


async def get_classification_categories_detailed(
    classification_id: str,
    *,
    lang: str = "en",
    query: str = "",
    limit: int = constants.DEFAULT_LIST_LIMIT,
    offset: int = 0,
) -> ClassificationCategoriesDetailed:
    _check_page(limit, offset, lang)
    resource_id = _resource_id(classification_id, lang)
    path = f"/classification/{resource_id}/categories/detailed"

    async def fetch() -> list[dict[str, Any]]:
        return _graph_entries(await _get_or_empty(path, params={"lang": lang}, lang=lang))

    # The upstream list is 0.4 MB for NAICS 2017 and ignores start/limit, so it
    # is cached whole and paged here.
    all_entries, was_cached = await cached_fetch(
        f"rdaas:categories:{resource_id}:{lang}", constants.CACHE_TTL_SECONDS, fetch
    )
    needle = query.strip().lower()
    matching = [
        e
        for e in all_entries
        if not needle
        or needle in str(e.get("code", "")).lower()
        or needle in str(e.get("descriptor", "")).lower()
    ]
    entries = matching[offset : offset + limit]
    categories = [
        ClassificationCategory(
            id=e.get("@id", ""),
            code=e.get("code", ""),
            descriptor=e.get("descriptor", ""),
            definition=e.get("definition"),
            level_depth=e.get("levelDepth"),
            main_duties=list_or_empty(e, "mainDuties"),
            employment_requirements=list_or_empty(e, "employmentRequirements"),
        )
        for e in entries
    ]
    return ClassificationCategoriesDetailed(
        classification_id=resource_id,
        categories=categories,
        total_count=len(matching),
        offset=offset,
        provenance=make_provenance(
            source="statcan-rdaas",
            url=f"{constants.BASE_URL}{path}",
            cached=was_cached,
            schema_name="statcan.rdaas.ClassificationCategoriesDetailed",
            limits=_page_note(len(categories), len(matching), offset, lang),
            coverage=_say(
                lang,
                "empty: RDaaS itself returns no category data for this classification id "
                "(confirmed for the current released NAICS 2022.1.0 specifically -- retired "
                "NAICS versions and the NAICS Trade Variant return full data, so this is not "
                "true of NAICS in general). If this is the current NAICS and you need its code "
                "list, try rdaas_get_concordance_maps on the 'NAICS Canada 2017.3.0 to "
                "2022.1.0' concordance instead -- its target_code/target_descriptor fields are "
                "the same current-NAICS codes and descriptions.",
                "vide : RDaaS ne renvoie lui-même aucune catégorie pour cet identifiant de "
                "classification (confirmé pour le SCIAN 2022.1.0 en vigueur précisément ; les "
                "versions retirées du SCIAN et la variante pour le commerce renvoient toutes "
                "leurs données, ce n'est donc pas vrai du SCIAN en général). S'il s'agit du "
                "SCIAN en vigueur et qu'il vous faut sa liste de codes, essayez plutôt "
                "rdaas_get_concordance_maps sur la concordance « SCIAN Canada 2017.3.0 à "
                "2022.1.0 » : ses champs target_code et target_descriptor donnent les mêmes "
                "codes et descriptions du SCIAN en vigueur.",
            )
            if not all_entries
            else None,
            lang=lang,
        ),
    )


async def get_classification_exclusions(
    classification_id: str,
    *,
    lang: str = "en",
    query: str = "",
    limit: int = constants.DEFAULT_LIST_LIMIT,
    offset: int = 0,
) -> ClassificationExclusions:
    _check_page(limit, offset, lang)
    resource_id = _resource_id(classification_id, lang)
    obj = await _get_or_empty(
        f"/classification/{resource_id}/exclusions", params={"lang": lang}, lang=lang
    )
    entries = _graph_entries(obj)
    needle = query.strip().lower()
    matching = [
        e
        for e in entries
        if not needle
        or needle in str(e.get("term", "")).lower()
        or needle == str(e.get("sourceCodeValue", "")).lower()
        or needle == str(e.get("targetCodeValue", "")).lower()
    ]
    exclusions = [_exclusion_from_json(e) for e in matching[offset : offset + limit]]
    return ClassificationExclusions(
        classification_id=resource_id,
        exclusions=exclusions,
        total_count=len(matching),
        offset=offset,
        provenance=make_provenance(
            source="statcan-rdaas",
            url=f"{constants.BASE_URL}/classification/{resource_id}/exclusions",
            cached=False,
            schema_name="statcan.rdaas.ClassificationExclusions",
            limits=_page_note(len(exclusions), len(matching), offset, lang),
            coverage=_say(
                lang,
                "empty: RDaaS itself returns no exclusions data for this classification id "
                "(confirmed live for both the current NAICS 2022.1.0 and a retired NAICS "
                "version, so this one genuinely appears to have no exclusions data in RDaaS "
                "across versions, unlike categories/detailed above)",
                "vide : RDaaS ne renvoie lui-même aucune exclusion pour cet identifiant de "
                "classification (confirmé pour le SCIAN 2022.1.0 en vigueur et pour une version "
                "retirée ; aucune version ne semble avoir de données d'exclusion dans RDaaS)",
            )
            if not entries
            else None,
            lang=lang,
        ),
    )


async def get_classification_indexes(
    classification_id: str,
    *,
    lang: str = "en",
    query: str = "",
    limit: int = constants.DEFAULT_LIST_LIMIT,
    offset: int = 0,
) -> ClassificationIndexes:
    _check_page(limit, offset, lang)
    resource_id = _resource_id(classification_id, lang)
    path = f"/classification/{resource_id}/indexes"

    async def fetch() -> list[dict[str, Any]]:
        # Index endpoints ignore the `lang` query parameter every other RDaaS
        # route honours; confirmed live 2026-09-23 that only Accept-Language
        # switches primaryTerm/indexCodeDescriptor to French. They also ignore
        # start/limit (verified live 2026-10-02: 8.3 MB for NAICS 2022 whatever
        # is asked, ~15 s cold), so the full list is cached and paged here.
        return _graph_entries(await _get(path, headers={"Accept-Language": lang}, lang=lang))

    all_entries, was_cached = await cached_fetch(
        f"rdaas:indexes:{resource_id}:{lang}", constants.CACHE_TTL_SECONDS, fetch
    )
    needle = query.strip().lower()
    matching = [
        e
        for e in all_entries
        if not needle
        or needle in str(e.get("primaryTerm", "")).lower()
        or needle in str(e.get("indexCodeDescriptor", "")).lower()
        or needle == str(e.get("indexCodeValue", "")).lower()
    ]
    page = matching[offset : offset + limit]
    return ClassificationIndexes(
        classification_id=resource_id,
        entries=[_index_entry_from_json(e) for e in page],
        total_count=len(matching),
        offset=offset,
        provenance=make_provenance(
            source="statcan-rdaas",
            url=f"{constants.BASE_URL}{path}",
            cached=was_cached,
            schema_name="statcan.rdaas.ClassificationIndexes",
            limits=_page_note(len(page), len(matching), offset, lang),
            lang=lang,
        ),
    )


async def get_classification_index_entry(
    classification_id: str, index_id: int, *, lang: str = "en"
) -> ClassificationIndexEntry:
    resource_id = _resource_id(classification_id, lang)
    obj = await _get(
        f"/classification/{resource_id}/indexes/entry/{index_id}",
        headers={"Accept-Language": lang},
        lang=lang,
    )
    if not obj.get("@id"):
        raise NotFound(
            _say(
                lang,
                f"No index entry {index_id!r} for classification {resource_id!r}",
                f"Aucune entrée d'index {index_id!r} pour la classification {resource_id!r}.",
            )
        )
    return _index_entry_from_json(obj).model_copy(
        update={
            "provenance": make_provenance(
                source="statcan-rdaas",
                url=f"{constants.BASE_URL}/classification/{resource_id}/indexes/entry/{index_id}",
                cached=False,
                schema_name="statcan.rdaas.ClassificationIndexEntry",
                lang=lang,
            )
        }
    )


async def get_term_exclusion(term_exclusion_id: str, *, lang: str = "en") -> TermExclusion:
    resource_id = _resource_id(term_exclusion_id, lang)
    obj = await _get(f"/termexclusion/{resource_id}", params={"lang": lang}, lang=lang)
    if not obj.get("@id"):
        raise NotFound(
            _say(
                lang,
                f"No term exclusion found for id {resource_id!r}",
                f"Aucune exclusion de terme trouvée pour l'identifiant {resource_id!r}.",
            )
        )
    return TermExclusion(
        id=obj.get("@id", ""),
        source_id=obj.get("source", ""),
        source_code_value=obj.get("sourceCodeValue", ""),
        term=obj.get("term", ""),
        target_id=obj.get("target", ""),
        target_code_value=obj.get("targetCodeValue", ""),
        provenance=make_provenance(
            source="statcan-rdaas",
            url=f"{constants.BASE_URL}/termexclusion/{resource_id}",
            cached=False,
            schema_name="statcan.rdaas.TermExclusion",
            lang=lang,
        ),
    )


def _concordance_summary(entry: dict[str, Any]) -> ConcordanceSummary:
    return ConcordanceSummary(
        id=entry.get("@id", ""),
        name=entry.get("name", ""),
        version_number=entry.get("versionNumber"),
        audience=entry.get("audience", ""),
        status=entry.get("status", ""),
        last_updated=entry.get("lastUpdated"),
        source_id=entry.get("source", ""),
        source_name=entry.get("source_name", ""),
        source_version_number=entry.get("sourceVersionNumber"),
        target_id=entry.get("target", ""),
        target_name=entry.get("target_name", ""),
        target_version_number=entry.get("targetVersionNumber"),
    )


async def search_concordances(
    query: str = "",
    *,
    start: int = 0,
    limit: int = constants.DEFAULT_SEARCH_LIMIT,
    audience: list[str] | None = None,
    status: list[str] | None = None,
    lang: str = "en",
) -> ConcordanceSearchResult:
    obj, entries = await _search(
        "concordances",
        query,
        start=start,
        limit=limit,
        audience=audience,
        status=status,
        lang=lang,
    )
    return ConcordanceSearchResult(
        results=[_concordance_summary(e) for e in entries],
        found=obj.get("found", len(entries)),
        start=obj.get("start", start),
        limit=obj.get("limit", limit),
        facets=_facets_from_json(obj),
        provenance=make_provenance(
            source="statcan-rdaas",
            url=f"{constants.BASE_URL}/search/concordances",
            cached=False,
            schema_name="statcan.rdaas.ConcordanceSearchResult",
            lang=lang,
        ),
    )


async def get_concordance_search_filters(lang: str = "en") -> SearchFilters:
    return await _search_filters("concordances", lang)


async def get_concordance(concordance_id: str, *, lang: str = "en") -> ConcordanceDetail:
    resource_id = _resource_id(concordance_id, lang)
    cache_key = f"rdaas:concordance:{resource_id}:{lang}"

    async def fetch() -> dict[str, Any]:
        return await _get(f"/concordance/{resource_id}", params={"lang": lang}, lang=lang)

    obj, was_cached = await cached_fetch(cache_key, constants.CACHE_TTL_SECONDS, fetch)
    if not obj.get("@id"):
        raise NotFound(
            _say(
                lang,
                f"No concordance found for id {resource_id!r}",
                f"Aucune concordance trouvée pour l'identifiant {resource_id!r}.",
            )
        )

    return ConcordanceDetail(
        id=obj.get("@id", ""),
        name=obj.get("name", ""),
        version_number=obj.get("versionNumber"),
        audience=obj.get("audience", ""),
        status=obj.get("status", ""),
        source_id=obj.get("source", ""),
        source_name=obj.get("source_name", ""),
        target_id=obj.get("target", ""),
        target_name=obj.get("target_name", ""),
        provenance=make_provenance(
            source="statcan-rdaas",
            url=f"{constants.BASE_URL}/concordance/{resource_id}",
            cached=was_cached,
            schema_name="statcan.rdaas.ConcordanceDetail",
            lang=lang,
        ),
    )


async def get_concordance_maps(
    concordance_id: str,
    *,
    lang: str = "en",
    code: str = "",
    query: str = "",
    limit: int = constants.DEFAULT_LIST_LIMIT,
    offset: int = 0,
) -> CodeMapList:
    _check_page(limit, offset, lang)
    resource_id = _resource_id(concordance_id, lang)
    path = f"/concordance/{resource_id}/maps"

    async def fetch() -> list[dict[str, Any]]:
        # The maps endpoint has no filter or paging parameters: the whole table comes
        # back at once (NOC 2016 V1.3 to NOC 2021 V1.0 is about 97,000 characters
        # once shaped, checked live 2026-12-05), so it is cached and cut here.
        obj = await _get(path, params={"lang": lang}, lang=lang)
        return [e for e in list_or_empty(obj, "@graph") if isinstance(e, dict)]

    all_entries, was_cached = await cached_fetch(
        f"rdaas:maps:{resource_id}:{lang}", constants.CACHE_TTL_SECONDS, fetch
    )
    wanted = code.strip().lower()
    needle = query.strip().lower()

    def keep(e: dict[str, Any]) -> bool:
        # `code` matches a source or target code exactly, or as a prefix ending at a
        # code boundary ("2111" keeps 21110 and 21111 in a five-digit NOC, "41" keeps
        # every NAICS 41xx row); `query` is text in either descriptor.
        if wanted:
            codes = (str(e.get("sourceCode", "")).lower(), str(e.get("targetCode", "")).lower())
            if not any(c == wanted or c.startswith(wanted) for c in codes):
                return False
        if needle:
            text = f"{e.get('sourceDescriptor', '')} {e.get('targetDescriptor', '')}".lower()
            if needle not in text:
                return False
        return True

    matching = [e for e in all_entries if keep(e)]
    page = matching[offset : offset + limit]
    maps = [
        CodeMapEntry(
            id=e.get("@id", ""),
            map_type=e.get("maptype", ""),
            source_code=e.get("sourceCode", ""),
            source_descriptor=e.get("sourceDescriptor", ""),
            source_since_version=e.get("sourceSinceVersion"),
            target_code=e.get("targetCode", ""),
            target_descriptor=e.get("targetDescriptor", ""),
            target_since_version=e.get("targetSinceVersion"),
        )
        for e in page
    ]
    return CodeMapList(
        concordance_id=resource_id,
        maps=maps,
        total_count=len(matching),
        offset=offset,
        provenance=make_provenance(
            source="statcan-rdaas",
            url=f"{constants.BASE_URL}{path}",
            cached=was_cached,
            schema_name="statcan.rdaas.CodeMapList",
            limits=_page_note(len(page), len(matching), offset, lang),
            lang=lang,
        ),
    )
