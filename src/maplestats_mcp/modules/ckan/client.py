"""HTTP client for every CKAN portal in constants.PORTALS.

The Action API envelope, error mapping and bilingual pickers live in
shared/ckan.py. This module turns raw CKAN records into the superset
schemas, applying every portal's documented quirks from constants.py:

- Text fields go through `pick_translated`, which is a no-op on
  portals without `<field>_translated` dicts, so the same code serves
  bilingual (federal, on) and single-language portals.
- Several portals send the literal string "null" or "" for absent
  values (confirmed on BC); `_text` folds both to None everywhere.
- An organization's or group's `image_url` is a bare uploaded filename
  on most portals; `image_display_url` is the real link.
- organization_list/group_list with all_fields return at most 25 entries per
  call on every CKAN, so they are paged; BC's rosters come from package_search
  facets because its `group_list` needs auth.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, NoReturn
from urllib.parse import urlparse

import httpx

from maplestats_mcp.modules.ckan import constants, licences
from maplestats_mcp.modules.ckan.constants import PORTALS, Portal
from maplestats_mcp.modules.ckan.schemas import (
    DatastoreField,
    DatastoreSearchResult,
    GroupDetail,
    GroupList,
    GroupSummary,
    LicenseInfo,
    LicenseList,
    OrganizationDetail,
    OrganizationList,
    OrganizationRef,
    OrganizationSummary,
    PackageDetail,
    PackageSearchResult,
    PackageSummary,
    PortalInfo,
    PortalList,
    ResourceDetail,
    ResourceInfo,
    TagList,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.ckan import (
    CkanConfig,
    excerpt,
    parse_dt,
    pick_fra,
    pick_translated,
    pick_translated_list,
    to_bool,
)
from maplestats_mcp.shared.ckan import (
    action as shared_action,
)
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.file_tables import column_suggestions
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.json_utils import get_or, list_or_empty
from maplestats_mcp.shared.limits import join_limits

_OUTAGE_TIMEOUT_SECONDS = 30.0


async def action(
    config: CkanConfig,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    lang: str = "en",
    json_body: dict[str, Any] | None = None,
) -> Any:
    """Bound the BC catalogue's whole retry budget, including retry waits."""
    if config.base_url != PORTALS["bc"].base_url:
        return await shared_action(config, method, params, lang=lang, json_body=json_body)
    try:
        async with asyncio.timeout(_OUTAGE_TIMEOUT_SECONDS):
            return await shared_action(config, method, params, lang=lang, json_body=json_body)
    except TimeoutError as exc:
        message = pick(
            lang,
            "BC Data Catalogue did not respond in time. Try again later.",
            "Le Catalogue de données de la Colombie-Britannique ne répond pas à temps. Réessayez plus tard.",
        )
        raise UpstreamUnavailable(message) from exc
    except UpstreamError as exc:
        cause = exc.__context__
        if not isinstance(cause, httpx.HTTPStatusError) or cause.response.status_code < 500:
            raise
        note = pick(
            lang,
            "BC Data Catalogue is unavailable. Try again later.",
            "Le Catalogue de données de la Colombie-Britannique est indisponible. Réessayez plus tard.",
        )
        raise UpstreamUnavailable(f"{exc} {note}") from exc
    except UpstreamUnavailable as exc:
        note = pick(
            lang,
            "BC Data Catalogue is unavailable. Try again later.",
            "Le Catalogue de données de la Colombie-Britannique est indisponible. Réessayez plus tard.",
        )
        exc.args = (f"{exc} {note}",)
        raise


def _portal(key: str, lang: str = "en") -> Portal:
    portal = PORTALS.get(key)
    if portal is None:
        valid = ", ".join(sorted(PORTALS))
        raise_localized(
            InvalidInput,
            f"Unknown CKAN portal {key!r}. Valid portals: {valid}.",
            f"portail CKAN inconnu {key!r}. Portails valides : {valid}.",
            lang,
        )
    return portal


def excluded_host(url: str | None) -> bool:
    """True for a URL on a host MapleStats never reads (constants.EXCLUDED_HOSTS)."""
    host = (urlparse(url or "").hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in constants.EXCLUDED_HOSTS)


def excluded_dataset(portal: str, dataset_id: str | None) -> bool:
    """True for a dataset id that is left out of this portal (constants.EXCLUDED_DATASETS)."""
    return (dataset_id or "") in constants.EXCLUDED_DATASETS.get(portal, frozenset())


def excluded_resource(portal: str, resource: dict[str, Any]) -> bool:
    """True for a resource on an excluded host or inside an excluded dataset."""
    return excluded_host(_text(resource.get("url"))) or excluded_dataset(
        portal, resource.get("package_id")
    )


def refuse_excluded(lang: str) -> NoReturn:
    """Raise the one InvalidInput every CKAN tool gives for excluded CanadaBuys data."""
    raise_localized(InvalidInput, constants.EXCLUDED_REASON, constants.EXCLUDED_REASON_FR, lang)


def _without_excluded(obj: dict[str, Any]) -> dict[str, Any]:
    """A package with its resources on an excluded host left out (and counted out)."""
    resources = list_or_empty(obj, "resources")
    kept = [
        r for r in resources if not (isinstance(r, dict) and excluded_host(_text(r.get("url"))))
    ]
    if len(kept) == len(resources):
        return obj
    return {**obj, "resources": kept, "num_resources": len(kept)}


def _config(key: str, portal: Portal) -> CkanConfig:
    return CkanConfig(
        source=f"ckan-{key}",
        base_url=portal.base_url,
        rate_limit_per_second=portal.rate_per_second,
        rate_limit_capacity=portal.rate_capacity,
        timeout=portal.timeout_seconds,
    )


async def _call(
    key: str,
    method: str,
    params: dict[str, Any] | None,
    ttl: int,
    cache_suffix: str,
    lang: str = "en",
) -> tuple[Any, bool]:
    portal = _portal(key, lang)

    async def fetch() -> Any:
        return await action(_config(key, portal), method, params=params, lang=lang)

    return await cached_fetch(f"ckan:{key}:{method}:{cache_suffix}", ttl, fetch)


def _provenance(
    key: str,
    path: str,
    cached: bool,
    schema: str,
    *,
    params: dict[str, Any] | None = None,
    lang: str = "en",
    **kwargs: Any,
):
    """Provenance whose URL is the action call made, query string included."""
    return make_provenance(
        source=f"ckan-{key}",
        url=str(httpx.URL(f"{PORTALS[key].base_url}{path}", params=params or None)),
        cached=cached,
        schema_name=f"ckan.{schema}",
        lang=lang,
        **kwargs,
    )


def _dataset_licence(
    title: str | None, url: str | None, is_open: bool | None, lang: str = "en"
) -> str:
    """The dataset's own licence, as the portal records it."""
    where = f" ({url})" if url else ""
    status_en = {True: " An open licence.", False: " The portal marks it not open."}
    status_fr = {
        True: " Une licence ouverte.",
        False: " Le portail la marque comme non ouverte.",
    }
    return pick(
        lang,
        f"Dataset licence: {title or 'no licence stated'}{where}."
        f"{status_en.get(is_open, '') if is_open is not None else ''}",
        f"Licence du jeu de données : {title or 'aucune licence indiquée'}{where}."
        f"{status_fr.get(is_open, '') if is_open is not None else ''}",
    )


def _text(value: Any) -> str | None:
    """Fold CKAN's absent-value spellings (None, "", literal "null") to None."""
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return None if stripped in ("", "null") else value
    return str(value)


def _translated(obj: dict[str, Any], key: str, lang: str) -> str | None:
    return _text(pick_translated(obj.get(key), obj.get(f"{key}_translated"), lang))


def _to_int(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "", "null") else None
    except (TypeError, ValueError):
        return None


def _names(obj: dict[str, Any], key: str) -> list[str]:
    """Flatten embedded tag/group objects (or bare strings) to their names."""
    names: list[str] = []
    for item in list_or_empty(obj, key):
        name = (item.get("name") or item.get("display_name")) if isinstance(item, dict) else item
        if isinstance(name, str) and name:
            names.append(name)
    return names


_LANG_KEYS = frozenset({"en", "fr"})
# open.canada.ca writes date-only fields as "YYYY-MM-DD 00:00:00", and an unset
# coverage date as year 1 (seen live on a federated dataset, 2026-11-09).
_MIDNIGHT = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T]00:00:00$")
_NO_DATE = "0001-01-01"


def _bilingual(value: dict[str, Any], lang: str) -> Any:
    """`lang` from a bare {"en", "fr"} dict, English when `lang` is blank."""
    picked = value.get(lang)
    if isinstance(picked, str):
        picked = _text(picked)
    return picked if picked not in (None, []) else value.get("en")


def _extra_value(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = _text(value)
    if text is None:
        return None
    midnight = _MIDNIGHT.match(text.strip())
    if midnight:
        text = midnight.group(1)
    return None if text.startswith(_NO_DATE) else text


def _extras(obj: dict[str, Any], fields: tuple[str, ...], lang: str) -> dict[str, Any]:
    extras: dict[str, Any] = {}
    for name in fields:
        value = obj.get(name)
        translated = obj.get(f"{name}_translated")
        if isinstance(translated, dict) and translated:
            if isinstance(next(iter(translated.values())), list):
                value = pick_translated_list(translated, lang)
            else:
                value = pick_translated(value, translated, lang)
        elif isinstance(value, dict) and value and set(value) <= _LANG_KEYS:
            value = _bilingual(value, lang)
        value = _extra_value(value)
        if value in (None, [], {}):
            continue
        extras[name] = value
        # The federal portal's update frequency is a code ("P1M", "not_planned");
        # the label beside it is the portal's own wording, so a reader need not
        # know ISO 8601 durations.
        if name == "frequency" and isinstance(value, str):
            labels = constants.FREQUENCY_LABELS.get(value)
            if labels:
                extras["frequency_label"] = pick(lang, *labels)
    return extras


def _landing(template: str | None, lang: str, ident: str) -> str | None:
    return template.format(lang=lang, id=ident) if template else None


def _dataset_url(portal: Portal, obj: dict[str, Any], lang: str) -> str:
    ident = obj.get("name") if portal.landing_uses_name and obj.get("name") else obj["id"]
    return portal.dataset_url.format(lang=lang, id=ident)


def _image(obj: dict[str, Any]) -> str | None:
    display = _text(obj.get("image_display_url"))
    if display:
        return display
    raw = _text(obj.get("image_url"))
    return raw if raw and raw.startswith("http") else None


def _resource(obj: dict[str, Any], portal: Portal, lang: str) -> ResourceInfo:
    datastore = obj.get("datastore_active")
    return ResourceInfo(
        id=obj["id"],
        package_id=obj.get("package_id"),
        name=_translated(obj, "name", lang) or _text(obj.get("resource_name")) or obj["id"],
        description=_translated(obj, "description", lang),
        format=_text(obj.get("format")),
        url=_text(obj.get("url")),
        size=_to_int(obj.get("size")),
        resource_type=_text(obj.get("resource_type")) or _text(obj.get("type")),
        language=[str(v) for v in list_or_empty(obj, "language") if v]
        if isinstance(obj.get("language"), list)
        else [],
        datastore_active=None if datastore is None else to_bool(datastore),
        created=parse_dt(obj.get("created")),
        last_modified=parse_dt(obj.get("last_modified")),
        metadata_modified=parse_dt(obj.get("metadata_modified")),
        mimetype=_text(obj.get("mimetype")),
        extras=_extras(obj, portal.resource_extra_fields, lang),
    )


def _formats(obj: dict[str, Any]) -> list[str]:
    from_resources = {
        fmt for r in list_or_empty(obj, "resources") if (fmt := _text(r.get("format")))
    }
    # Toronto's search results carry a package-level `formats` list instead.
    from_package = {str(f) for f in list_or_empty(obj, "formats") if f}
    return sorted(from_resources | from_package)


def _keywords(obj: dict[str, Any], lang: str) -> list[str]:
    keywords = obj.get("keywords")
    if isinstance(keywords, dict):
        return pick_translated_list(keywords, lang)
    if isinstance(keywords, list):
        return [str(k) for k in keywords if k]
    return []


def _is_open(obj: dict[str, Any]) -> bool | None:
    """The portal's open flag, or True when the licence it names is an open one.

    CKAN sets `isopen` only for licences in its own list, so a city's own open
    licence comes back False: Toronto's "open-government-licence-toronto" did
    on 2026-11-18. The licence's id and title are read as the file reader reads
    them (licences.classify).
    """
    flag = None if obj.get("isopen") is None else to_bool(obj.get("isopen"))
    if flag:
        return True
    named = licences.classify(_text(obj.get("license_id")), _text(obj.get("license_title")))
    return True if named == "open" else flag


def _package_summary(obj: dict[str, Any], portal: Portal, lang: str) -> PackageSummary:
    org = obj.get("organization") or {}
    notes = obj.get("excerpt") or _translated(obj, "notes", lang) or ""
    return PackageSummary(
        id=obj["id"],
        name=obj.get("name"),
        title=_translated(obj, "title", lang) or obj.get("name") or obj["id"],
        organization_name=org.get("name"),
        organization_title=_translated(org, "title", lang) or org.get("name"),
        notes_excerpt=excerpt(notes, constants.NOTES_EXCERPT_LENGTH),
        license_id=obj.get("license_id"),
        license_title=_translated(obj, "license_title", lang),
        is_open=_is_open(obj),
        tags=_names(obj, "tags"),
        groups=_names(obj, "groups"),
        num_resources=get_or(obj, "num_resources", len(list_or_empty(obj, "resources"))),
        resource_formats=_formats(obj),
        update_frequency=_update_frequency(obj, portal, lang),
        owner_unit=_owner_unit(obj, portal, lang),
        datastore_resources=_datastore_resources(obj, portal),
        metadata_modified=parse_dt(obj.get("metadata_modified")),
        landing_page_url=_dataset_url(portal, obj, lang),
    )


def _owner_unit(obj: dict[str, Any], portal: Portal, lang: str) -> str | None:
    """The division or custodian owning the dataset, where the portal names one.

    In the Maple Test (2026-11-10) two answers to "which City division owns this
    Toronto dataset" said the portal names none: Toronto publishes every dataset as
    "City of Toronto" and names the division only in `owner_division`, which no tool
    returned.
    """
    fields = tuple(f for f in constants.OWNER_FIELDS if f in portal.extra_fields)
    extras = _extras(obj, fields, lang)
    for name in fields:
        value = extras.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _datastore_resources(obj: dict[str, Any], portal: Portal) -> int | None:
    """How many resources have an active DataStore, from the resources a search lists.

    package_search returns each package's resources with `datastore_active` (checked
    live on Toronto 2026-11-10: Dinesafe has one DataStore resource of eight). An answer
    that stopped at the search result could not say whether the rows were queryable.
    """
    if not portal.has_datastore or not isinstance(obj.get("resources"), list):
        return None
    return sum(
        1
        for r in list_or_empty(obj, "resources")
        if isinstance(r, dict)
        and r.get("datastore_active") is not None
        and to_bool(r.get("datastore_active"))
    )


def _update_frequency(obj: dict[str, Any], portal: Portal, lang: str) -> str | None:
    """The dataset's update frequency, from whichever field its portal states it in.

    In the Maple Test (2026-11-09) two answers of three to "how often is it
    updated" stopped at a search result and said the frequency was not given:
    it was only in ckan_get_dataset's `extras`.
    """
    fields = tuple(f for f in constants.FREQUENCY_FIELDS if f in portal.extra_fields)
    extras = _extras(obj, fields, lang)
    for name in fields:
        value = extras.get("frequency_label" if name == "frequency" else name)
        if value is None and name == "frequency":
            value = extras.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _organization_ref(obj: dict[str, Any], lang: str) -> OrganizationRef:
    return OrganizationRef(
        id=obj["id"], name=obj["name"], title=_translated(obj, "title", lang) or obj["name"]
    )


def list_portals(lang: str = "en") -> PortalList:
    """Every portal key this module accepts, with its capabilities."""
    portals = [
        PortalInfo(
            portal=key,
            name=p.name_fr if lang == "fr" else p.name_en,
            api_url=p.base_url,
            content_language=p.content_language,
            has_tags=p.has_tags,
            has_groups=p.groups != "none",
            has_datastore=p.has_datastore,
            note=pick(lang, p.note or "", p.note_fr or p.note or "") or None,
        )
        for key, p in PORTALS.items()
    ]
    return PortalList(
        portals=portals,
        provenance=make_provenance(
            source="ckan",
            url="(static portal registry in modules/ckan/constants.py)",
            cached=False,
            schema_name="ckan.PortalList",
            lang=lang,
        ),
    )


async def search_datasets(
    portal: str,
    query: str = "",
    *,
    fq: str | None = None,
    rows: int = constants.SEARCH_ROWS_DEFAULT,
    start: int = 0,
    sort: str | None = None,
    lang: str = "en",
) -> PackageSearchResult:
    """`package_search`; an empty `query` deliberately matches everything."""
    info = _portal(portal, lang)
    if rows < 1 or rows > constants.SEARCH_ROWS_MAX:
        raise_localized(
            InvalidInput,
            f"rows must be between 1 and {constants.SEARCH_ROWS_MAX}, got {rows}.",
            f"rows doit être entre 1 et {constants.SEARCH_ROWS_MAX} (reçu : {rows}).",
            lang,
        )
    if start < 0:
        raise_localized(
            InvalidInput,
            f"start must be >= 0, got {start}.",
            f"start doit être positif ou nul (reçu : {start}).",
            lang,
        )

    params: dict[str, Any] = {"q": query, "rows": rows, "start": start}
    # Left out upstream, so the count and paging stay right; filtered again below.
    excluded = sorted(constants.EXCLUDED_DATASETS.get(portal, frozenset()))
    if excluded:
        drop = "-id:(" + " OR ".join(excluded) + ")"
        fq = f"{fq} {drop}" if fq else drop
    if fq:
        params["fq"] = fq
    if sort:
        params["sort"] = sort

    result, cached = await _call(
        portal,
        "package_search",
        params,
        constants.CACHE_TTL_SEARCH_SECONDS,
        # repr of a tuple, not a ":" join: the free-text arguments can hold ":",
        # which let two different requests share one cached answer.
        repr((query, fq, rows, start, sort)),
        lang,
    )
    raw = [
        obj
        for obj in list_or_empty(result, "results")
        if isinstance(obj, dict) and not excluded_dataset(portal, obj.get("id"))
    ]
    raw = [_without_excluded(obj) for obj in raw]
    total = get_or(result, "count", len(raw))
    packages = [_package_summary(obj, info, lang) for obj in raw]
    return PackageSearchResult(
        portal=portal,
        packages=packages,
        total_count=total,
        returned_count=len(packages),
        start=start,
        rows=rows,
        query=query,
        provenance=_provenance(
            portal,
            "package_search",
            cached,
            "PackageSearchResult",
            params=params,
            lang=lang,
            coverage=pick(
                lang,
                f"{len(packages)} of {total} total matches returned",
                f"{len(packages)} résultats renvoyés sur {total} au total",
            ),
            limits=pick(
                lang,
                f"rows capped at {constants.SEARCH_ROWS_MAX} per request",
                f"au plus {constants.SEARCH_ROWS_MAX} résultats par requête",
            ),
        ),
    )


async def get_dataset(portal: str, dataset_id: str, lang: str = "en") -> PackageDetail:
    info = _portal(portal, lang)
    if not dataset_id.strip():
        raise_localized(
            InvalidInput, "dataset_id must not be empty.", "dataset_id ne doit pas être vide.", lang
        )

    obj, cached = await _call(
        portal,
        "package_show",
        {"id": dataset_id},
        constants.CACHE_TTL_PACKAGE_SECONDS,
        dataset_id,
        lang,
    )
    if excluded_dataset(portal, obj.get("id")):
        refuse_excluded(lang)
    obj = _without_excluded(obj)
    resources = list_or_empty(obj, "resources")
    org = obj.get("organization")
    return PackageDetail(
        portal=portal,
        id=obj["id"],
        name=obj.get("name"),
        title=_translated(obj, "title", lang) or obj.get("name") or obj["id"],
        notes=_translated(obj, "notes", lang) or "",
        organization=_organization_ref(org, lang) if org else None,
        license_id=obj.get("license_id"),
        license_title=_translated(obj, "license_title", lang),
        license_url=_text(obj.get("license_url")),
        is_open=_is_open(obj),
        keywords=_keywords(obj, lang),
        tags=_names(obj, "tags"),
        groups=_names(obj, "groups"),
        metadata_created=parse_dt(obj.get("metadata_created")),
        metadata_modified=parse_dt(obj.get("metadata_modified")),
        num_resources=get_or(obj, "num_resources", len(resources)),
        resources=[_resource(r, info, lang) for r in resources],
        extras=_extras(obj, info.extra_fields, lang),
        landing_page_url=_dataset_url(info, obj, lang),
        provenance=_provenance(
            portal,
            "package_show",
            cached,
            "PackageDetail",
            params={"id": dataset_id},
            lang=lang,
            licence=_dataset_licence(
                _translated(obj, "license_title", lang),
                _text(obj.get("license_url")),
                _is_open(obj),
                lang,
            ),
        ),
    )


async def _all_fields_list(
    key: str, method: str, ttl: int, lang: str = "en"
) -> tuple[list[dict[str, Any]], bool]:
    """Every entry of organization_list or group_list with all_fields, page by page.

    CKAN caps an all_fields listing at 25 entries per call (its
    group_and_organization_list_all_fields_max default), so a single call
    silently dropped the rest: checked live 2026-10-03, Open Alberta has 405
    organizations and 25 came back. `limit`/`offset`
    page through the rest; a page that repeats names already seen (a portal
    ignoring `offset`) ends the loop instead of duplicating entries.
    """
    portal = _portal(key, lang)

    async def fetch() -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        offset = 0
        while len(entries) < constants.ROSTER_MAX:
            page = await action(
                _config(key, portal),
                method,
                params={"all_fields": "true", "limit": constants.ROSTER_PAGE, "offset": offset},
                lang=lang,
            )
            if not isinstance(page, list):
                # Checked before len(page): None would raise a bare TypeError
                # and a dict would end the loop as if the roster were empty.
                raise_localized(
                    UpstreamError,
                    f"CKAN portal {key!r} answered {method} with {type(page).__name__}, "
                    "not a list of entries.",
                    f"le portail CKAN {key!r} a répondu à {method} par {type(page).__name__} "
                    "et non par une liste d'entrées.",
                    lang,
                )
            fresh = [e for e in page if e.get("name") not in seen]
            entries.extend(fresh)
            seen.update(str(e.get("name")) for e in fresh)
            if len(page) < constants.ROSTER_PAGE or not fresh:
                break
            offset += constants.ROSTER_PAGE
        return entries

    return await cached_fetch(f"ckan:{key}:{method}:all_fields_paged", ttl, fetch)


async def _facet(
    portal: str, field: str, ttl: int, lang: str = "en"
) -> tuple[list[dict[str, Any]], bool]:
    """Roster built from a package_search facet (see BC in constants.py)."""
    result, cached = await _call(
        portal,
        "package_search",
        {"rows": 0, "facet.field": json.dumps([field]), "facet.limit": constants.FACET_LIMIT},
        ttl,
        f"facet:{field}",
        lang,
    )
    facet = (result.get("search_facets") or {}).get(field) or {}
    return list(facet.get("items") or []), cached


def _facet_cut(count: int, what_en: str, what_fr: str, lang: str) -> str | None:
    """The note for a facet roster that filled facet.limit, so more may exist.

    BC had 164 organizations and 21 groups (live 2026-10-27), far below it.
    """
    if count < constants.FACET_LIMIT:
        return None
    return pick(
        lang,
        f"The facet returns at most {constants.FACET_LIMIT} {what_en}; more may exist",
        f"La facette renvoie au plus {constants.FACET_LIMIT} {what_fr} ; il peut y en avoir "
        "davantage",
    )


async def list_organizations(portal: str, lang: str = "en") -> OrganizationList:
    info = _portal(portal, lang)
    ttl = constants.CACHE_TTL_ORGANIZATION_SECONDS
    if info.organizations == "facet":
        items, cached = await _facet(portal, "organization", ttl, lang)
        organizations = [
            OrganizationSummary(
                name=item["name"],
                title=item.get("display_name") or item["name"],
                package_count=get_or(item, "count", 0),
            )
            for item in items
        ]
        path = "package_search?rows=0&facet.field=organization"
        coverage = join_limits(
            pick(
                lang,
                "only organizations with at least one dataset are included",
                "seules les organisations ayant au moins un jeu de données sont incluses",
            ),
            _facet_cut(len(items), "organizations", "organisations", lang),
        )
    else:
        raw, cached = await _all_fields_list(portal, "organization_list", ttl, lang)
        organizations = [
            OrganizationSummary(
                id=o.get("id"),
                name=o["name"],
                title=_translated(o, "title", lang) or o["name"],
                package_count=get_or(o, "package_count", 0),
            )
            for o in raw
        ]
        path = "organization_list?all_fields=true"
        coverage = (
            pick(
                lang,
                f"first {constants.ROSTER_MAX} organizations only",
                f"les {constants.ROSTER_MAX} premières organisations seulement",
            )
            if len(organizations) >= constants.ROSTER_MAX
            else None
        )
    return OrganizationList(
        portal=portal,
        organizations=organizations,
        total_count=len(organizations),
        provenance=_provenance(
            portal,
            path,
            cached,
            "OrganizationList",
            lang=lang,
            coverage=coverage,
            freshness=pick(
                lang,
                "organization roster changes infrequently; cached 24h",
                "la liste des organisations change rarement ; mise en cache 24 h",
            ),
        ),
    )


async def get_organization(
    portal: str, organization_id: str, lang: str = "en"
) -> OrganizationDetail:
    info = _portal(portal, lang)
    if not organization_id.strip():
        raise_localized(
            InvalidInput,
            "organization_id must not be empty.",
            "organization_id ne doit pas être vide.",
            lang,
        )

    # Dataset and user lists are left out to keep this compact; list an
    # organization's datasets with search_datasets(fq="organization:<name>").
    obj, cached = await _call(
        portal,
        "organization_show",
        {"id": organization_id, "include_datasets": "false", "include_users": "false"},
        constants.CACHE_TTL_ORGANIZATION_SECONDS,
        organization_id,
        lang,
    )
    return OrganizationDetail(
        portal=portal,
        id=obj["id"],
        name=obj["name"],
        title=_translated(obj, "title", lang) or obj["name"],
        description=_translated(obj, "description", lang),
        package_count=get_or(obj, "package_count", 0),
        image_url=_image(obj),
        landing_page_url=info.organization_url.format(lang=lang, id=obj["name"]),
        provenance=_provenance(
            portal,
            f"organization_show?id={organization_id}",
            cached,
            "OrganizationDetail",
            lang=lang,
        ),
    )


async def get_resource(portal: str, resource_id: str, lang: str = "en") -> ResourceDetail:
    info = _portal(portal, lang)
    if not resource_id.strip():
        raise_localized(
            InvalidInput,
            "resource_id must not be empty.",
            "resource_id ne doit pas être vide.",
            lang,
        )

    obj, cached = await _call(
        portal,
        "resource_show",
        {"id": resource_id},
        constants.CACHE_TTL_RESOURCE_SECONDS,
        resource_id,
        lang,
    )
    if excluded_resource(portal, obj):
        refuse_excluded(lang)
    return ResourceDetail(
        portal=portal,
        resource=_resource(obj, info, lang),
        provenance=_provenance(
            portal, f"resource_show?id={resource_id}", cached, "ResourceDetail", lang=lang
        ),
    )


def _optional_bool(lic: dict[str, Any], key: str) -> bool | None:
    return None if lic.get(key) is None else to_bool(lic.get(key))


async def list_licenses(portal: str, lang: str = "en") -> LicenseList:
    _portal(portal, lang)
    raw, cached = await _call(
        portal, "license_list", None, constants.CACHE_TTL_LICENSE_SECONDS, "all", lang
    )

    # Federal names its French license fields `title_fra`/`url_fra`;
    # Ontario uses `title_translated`; the rest are single-language.
    licenses = [
        LicenseInfo(
            id=lic["id"],
            title=pick_fra(
                _translated(lic, "title", lang) or lic["id"], lic.get("title_fra"), lang
            ),
            url=_text(pick_fra(_translated(lic, "url", lang) or "", lic.get("url_fra"), lang)),
            status=_text(lic.get("status")),
            family=_text(lic.get("family")),
            is_okd_compliant=_optional_bool(lic, "is_okd_compliant"),
            is_osi_compliant=_optional_bool(lic, "is_osi_compliant"),
            od_conformance=_text(lic.get("od_conformance")),
            osd_conformance=_text(lic.get("osd_conformance")),
            domain_content=_optional_bool(lic, "domain_content"),
            domain_data=_optional_bool(lic, "domain_data"),
            domain_software=_optional_bool(lic, "domain_software"),
        )
        for lic in raw
    ]
    return LicenseList(
        portal=portal,
        licenses=licenses,
        provenance=_provenance(
            portal,
            "license_list",
            cached,
            "LicenseList",
            lang=lang,
            freshness=pick(
                lang,
                "licenses rarely change; cached 7d",
                "les licences changent rarement; mises en cache 7 jours",
            ),
        ),
    )


async def list_tags(portal: str, query: str | None = None, lang: str = "en") -> TagList:
    """`tag_list`; an unfiltered call is capped at TAG_LIST_MAX tags."""
    info = _portal(portal, lang)
    if not info.has_tags:
        raise_localized(
            InvalidInput,
            f"The {portal!r} portal does not use CKAN tags (tag_list is empty upstream). "
            "Search with ckan_search_datasets instead.",
            f"le portail {portal!r} n'utilise pas les mots-clés CKAN (tag_list est vide à la "
            "source). Cherchez plutôt avec ckan_search_datasets.",
            lang,
        )

    params = {"query": query} if query else None
    raw, cached = await _call(
        portal, "tag_list", params, constants.CACHE_TTL_TAG_SECONDS, query or "", lang
    )
    names = [
        name
        for t in raw
        if isinstance(name := (t.get("name") if isinstance(t, dict) else t), str) and name
    ]
    truncated = query is None and len(names) > constants.TAG_LIST_MAX
    return TagList(
        portal=portal,
        tags=names[: constants.TAG_LIST_MAX] if truncated else names,
        total_count=len(names),
        query=query,
        truncated=truncated,
        provenance=_provenance(
            portal,
            "tag_list",
            cached,
            "TagList",
            lang=lang,
            limits=(
                pick(
                    lang,
                    f"unfiltered list capped at {constants.TAG_LIST_MAX} of {len(names)} tags; "
                    "pass `query` to search a specific term",
                    f"liste non filtrée limitée à {constants.TAG_LIST_MAX} mots-clés sur "
                    f"{len(names)}; passez `query` pour chercher un terme précis",
                )
                if truncated
                else None
            ),
        ),
    )


def _require_groups(portal: str, info: Portal, lang: str = "en") -> None:
    if info.groups == "none":
        raise_localized(
            InvalidInput,
            f"The {portal!r} portal does not use CKAN groups (group_list is empty upstream).",
            f"le portail {portal!r} n'utilise pas les groupes CKAN (group_list est vide à la "
            "source).",
            lang,
        )


async def list_groups(portal: str, lang: str = "en") -> GroupList:
    info = _portal(portal, lang)
    _require_groups(portal, info, lang)
    ttl = constants.CACHE_TTL_GROUP_SECONDS
    if info.groups == "facet":
        items, cached = await _facet(portal, "groups", ttl, lang)
        groups = [
            GroupSummary(
                name=item["name"],
                title=item.get("display_name") or item["name"],
                package_count=get_or(item, "count", 0),
                landing_page_url=_landing(info.group_url, lang, item["name"]),
            )
            for item in items
        ]
        path = "package_search?rows=0&facet.field=groups"
        coverage = join_limits(
            pick(
                lang,
                "only groups with at least one dataset are included",
                "seuls les groupes ayant au moins un jeu de données sont inclus",
            ),
            _facet_cut(len(items), "groups", "groupes", lang),
        )
    else:
        raw, cached = await _all_fields_list(portal, "group_list", ttl, lang)
        groups = [
            GroupSummary(
                id=g.get("id"),
                name=g["name"],
                title=_translated(g, "title", lang) or g["name"],
                description=_translated(g, "description", lang),
                package_count=get_or(g, "package_count", 0),
                landing_page_url=_landing(info.group_url, lang, g["name"]),
            )
            for g in raw
        ]
        path = "group_list?all_fields=true"
        coverage = (
            pick(
                lang,
                f"first {constants.ROSTER_MAX} groups only",
                f"les {constants.ROSTER_MAX} premiers groupes seulement",
            )
            if len(groups) >= constants.ROSTER_MAX
            else None
        )
    return GroupList(
        portal=portal,
        groups=groups,
        total_count=len(groups),
        provenance=_provenance(
            portal,
            path,
            cached,
            "GroupList",
            lang=lang,
            coverage=coverage,
            freshness=pick(
                lang,
                "group roster changes infrequently; cached 24h",
                "la liste des groupes change rarement ; mise en cache 24 h",
            ),
        ),
    )


async def get_group(portal: str, group_id: str, lang: str = "en") -> GroupDetail:
    info = _portal(portal, lang)
    _require_groups(portal, info, lang)
    if not group_id.strip():
        raise_localized(
            InvalidInput, "group_id must not be empty.", "group_id ne doit pas être vide.", lang
        )

    obj, cached = await _call(
        portal,
        "group_show",
        {"id": group_id, "include_datasets": "false", "include_users": "false"},
        constants.CACHE_TTL_GROUP_SECONDS,
        group_id,
        lang,
    )
    return GroupDetail(
        portal=portal,
        id=obj["id"],
        name=obj["name"],
        title=_translated(obj, "title", lang) or obj["name"],
        description=_translated(obj, "description", lang),
        package_count=get_or(obj, "package_count", 0),
        image_url=_image(obj),
        landing_page_url=_landing(info.group_url, lang, obj["name"]),
        provenance=_provenance(
            portal, f"group_show?id={group_id}", cached, "GroupDetail", lang=lang
        ),
    )


async def datastore_search(
    portal: str,
    resource_id: str,
    *,
    filters: dict[str, str] | None = None,
    query: str | None = None,
    sort: str | None = None,
    fields: str | None = None,
    limit: int = constants.DATASTORE_ROWS_DEFAULT,
    offset: int = 0,
    lang: str = "en",
    resource_checked: bool = False,
) -> DatastoreSearchResult:
    """Rows from one DataStore-active resource (check `datastore_active` first).

    `resource_checked` is for a caller that already resolved the resource and refused an
    excluded one (files.read_resource); every other caller gets that check here.
    """
    info = _portal(portal, lang)
    if not info.has_datastore:
        raise_localized(
            InvalidInput,
            f"The {portal!r} portal has no DataStore extension; download the resource URL instead.",
            f"le portail {portal!r} n'a pas d'extension DataStore ; téléchargez plutôt le fichier "
            "de la ressource.",
            lang,
        )
    if not resource_id.strip():
        raise_localized(
            InvalidInput,
            "resource_id must not be empty.",
            "resource_id ne doit pas être vide.",
            lang,
        )
    if limit < 1 or limit > constants.DATASTORE_ROWS_MAX:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {constants.DATASTORE_ROWS_MAX}, got {limit}.",
            f"limit doit être entre 1 et {constants.DATASTORE_ROWS_MAX} (reçu : {limit}).",
            lang,
        )
    if offset < 0:
        raise_localized(
            InvalidInput,
            f"offset must be >= 0, got {offset}.",
            f"offset doit être positif ou nul (reçu : {offset}).",
            lang,
        )

    if not resource_checked:
        # datastore_search takes a bare id, so the resource's package and URL are read the
        # way get_resource reads them (same cache entry) to leave CanadaBuys out here too.
        shown, _ = await _call(
            portal,
            "resource_show",
            {"id": resource_id},
            constants.CACHE_TTL_RESOURCE_SECONDS,
            resource_id,
            lang,
        )
        # A reply that is not a resource record cannot be checked, so no rows are read.
        if not isinstance(shown, dict):
            raise_localized(
                UpstreamError,
                f"resource_show for {resource_id!r} returned no resource record, so its "
                "dataset cannot be checked before reading rows.",
                f"resource_show n'a renvoyé aucune fiche pour {resource_id!r} : son jeu de "
                "données ne peut pas être vérifié avant la lecture des lignes.",
                lang,
            )
        if excluded_resource(portal, shown):
            refuse_excluded(lang)

    params: dict[str, Any] = {"resource_id": resource_id, "limit": limit, "offset": offset}
    if filters:
        params["filters"] = json.dumps(filters)
    if query:
        params["q"] = query
    if sort:
        params["sort"] = sort
    if fields:
        params["fields"] = fields

    result, cached = await _call(
        portal,
        "datastore_search",
        params,
        constants.CACHE_TTL_DATASTORE_SECONDS,
        repr((resource_id, filters, query, sort, fields, limit, offset)),
        lang,
    )
    records = list_or_empty(result, "records")
    field_ids = [f["id"] for f in list_or_empty(result, "fields") if isinstance(f, dict)]
    if fields and filters and any(name not in field_ids for name in filters):
        # CKAN returns only projected fields, so a valid filter can be absent
        # from this response. Fetch the full schema without retrieving rows.
        schema, _ = await _call(
            portal,
            "datastore_search",
            {"resource_id": resource_id, "limit": 0},
            constants.CACHE_TTL_DATASTORE_SECONDS,
            f"{resource_id}:full-schema",
            lang,
        )
        field_ids = [f["id"] for f in list_or_empty(schema, "fields") if isinstance(f, dict)]
    # The file reader rejects an unknown filter column; the DataStore path must
    # too, rather than answer as though the filter had matched.
    unknown = [name for name in (filters or {}) if field_ids and name not in field_ids]
    if unknown:
        shown = [name for name in field_ids if name not in ("_id", "_full_text")]
        suggestion = column_suggestions(unknown, shown)
        hint_en = f" Closest match: {suggestion}." if suggestion else ""
        hint_fr = f" Correspondance la plus proche : {suggestion}." if suggestion else ""
        raise_localized(
            InvalidInput,
            f"unknown filter column(s) {unknown}; columns are {shown}.{hint_en}",
            f"colonne(s) de filtre inconnue(s) {unknown}; les colonnes sont {shown}.{hint_fr}",
            lang,
        )
    return DatastoreSearchResult(
        portal=portal,
        resource_id=resource_id,
        records=records,
        fields=[
            DatastoreField(id=f["id"], type=f.get("type", "unknown"))
            for f in list_or_empty(result, "fields")
        ],
        total_count=get_or(result, "total", len(records)),
        returned_count=len(records),
        limit=limit,
        offset=offset,
        filters=filters,
        query=query,
        provenance=_provenance(
            portal,
            "datastore_search",
            cached,
            "DatastoreSearchResult",
            params=params,
            lang=lang,
            limits=pick(
                lang,
                f"rows capped at {constants.DATASTORE_ROWS_MAX} per request",
                f"au plus {constants.DATASTORE_ROWS_MAX} lignes par requête",
            ),
        ),
    )
