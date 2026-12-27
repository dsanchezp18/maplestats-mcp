"""Client for DataBC's public BCGW WFS 2.0 endpoint.

See shared/wfs.py for the OGC WFS 2.0 platform quirks this relies on
(GeoJSON on success, XML ExceptionReport on error, propertyName both
narrows fields and suppresses geometry). One quirk specific to BCGW,
confirmed live against both curated layers below: date fields (e.g.
`ISSUE_DATE`, `TRACK_DATE`) are plain calendar dates with a trailing
literal "Z" (e.g. "2026-07-16Z"), a GML date-encoding quirk:
`date.fromisoformat` rejects the "Z" suffix directly, so `_parse_bc_date`
strips it first.

A second BCGW-specific quirk, confirmed live: `propertyName` narrows
returned fields but not exactly to the requested list -- this GeoServer
instance always adds back whatever it considers each layer's own
identifying field(s) (e.g. `FIRE_NUMBER`/`FIRE_YEAR` on the wildfire
layer) plus the `sortBy` field, on top of what was asked for. This is
harmless for the code here (every parser reads named fields out of the
response and ignores the rest) but means `ATTRIBUTE_FIELDS`'s job is
"ask for a lightweight response," not "guarantee exactly these fields
come back."
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from maplestats_mcp.modules.bcgw import constants
from maplestats_mcp.modules.bcgw.schemas import (
    LayerQueryResult,
    MiningTenureQueryResult,
    MiningTenureRecord,
    WildfireQueryResult,
    WildfireRecord,
)
from maplestats_mcp.shared import file_download
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.rate_limiter import get_limiter
from maplestats_mcp.shared.wfs import (
    WfsConfig,
    describe_feature_type,
    feature_url,
    get_features,
)

CONFIG = WfsConfig(
    source=constants.RATE_LIMIT_SOURCE,
    base_url=constants.BASE_URL,
    rate_limit_per_second=constants.RATE_LIMIT_PER_SECOND,
    rate_limit_capacity=constants.RATE_LIMIT_CAPACITY,
)


def _parse_bc_date(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value.rstrip("Z"))
    except ValueError:
        return None


def _escape_cql_literal(value: str) -> str:
    """Double a literal single quote per standard CQL/SQL string escaping."""
    return value.replace("'", "''")


def _check_limit_offset(limit: int, offset: int, lang: str = "en") -> None:
    if limit < 1 or limit > constants.ROWS_LIMIT_MAX:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {constants.ROWS_LIMIT_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.ROWS_LIMIT_MAX} (reçu {limit}).",
            lang,
        )
    if offset < 0:
        raise_localized(
            InvalidInput,
            f"offset must be >= 0, got {offset}.",
            f"offset doit être égal ou supérieur à 0 (reçu {offset}).",
            lang,
        )


def _wildfire_record(feature: dict[str, Any]) -> WildfireRecord:
    props = feature.get("properties") or {}
    return WildfireRecord(
        fire_number=props["FIRE_NUMBER"],
        fire_year=props["FIRE_YEAR"],
        size_hectares=props.get("FIRE_SIZE_HECTARES"),
        status=props.get("FIRE_STATUS") or None,
        source=props.get("SOURCE") or None,
        track_date=_parse_bc_date(props.get("TRACK_DATE")),
        load_date=_parse_bc_date(props.get("LOAD_DATE")),
        url=props.get("FIRE_URL") or None,
        geometry=feature.get("geometry"),
    )


async def get_active_wildfires(
    *,
    status: str | None = None,
    fire_year: int | None = None,
    min_size_hectares: float | None = None,
    include_out: bool = False,
    include_geometry: bool = False,
    limit: int = constants.ROWS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> WildfireQueryResult:
    """Query current BC wildfire perimeters/status, largest first.

    Confirmed live 2026-09-22: `status` values observed include "Out of
    Control", "Being Held", "Under Control", and "Out" -- there is no
    fixed enum published, so these are matched in any capitalisation and
    another value is passed through as given. There is no fire-centre/region
    field on this layer to filter by.

    Most of the layer is extinguished fires: on 2026-10-03, 250 of 312
    perimeters had status "Out" (one had no status), and ordered by
    OBJECTID they came first. Without a `status`, "Out" fires are left
    out unless `include_out` is set; a fire with no status is kept.
    """
    _check_limit_offset(limit, offset, lang)

    clauses: list[str] = []
    if status:
        asked = status.strip().casefold()
        published = next((s for s in constants.WILDFIRE_STATUSES if s.casefold() == asked), status)
        clauses.append(f"FIRE_STATUS='{_escape_cql_literal(published)}'")
    elif not include_out:
        clauses.append(f"(FIRE_STATUS IS NULL OR FIRE_STATUS<>'{constants.WILDFIRE_OUT_STATUS}')")
    if fire_year is not None:
        clauses.append(f"FIRE_YEAR={fire_year}")
    if min_size_hectares is not None:
        clauses.append(f"FIRE_SIZE_HECTARES>={min_size_hectares}")
    cql_filter = " AND ".join(clauses) if clauses else None

    property_names = None if include_geometry else constants.WILDFIRE_ATTRIBUTE_FIELDS

    request: dict[str, Any] = {
        "cql_filter": cql_filter,
        "property_names": property_names,
        "srs_name": constants.DEFAULT_SRS,
        "sort_by": constants.WILDFIRE_SORT,
        "count": limit,
        "start_index": offset,
    }

    async def fetch() -> dict[str, Any]:
        return await get_features(CONFIG, constants.WILDFIRE_TYPE_NAME, **request)

    cache_key = f"bcgw:wildfires:{cql_filter}:{include_geometry}:{limit}:{offset}"
    body, was_cached = await cached_fetch(cache_key, constants.CACHE_TTL_WILDFIRE_SECONDS, fetch)
    features = body.get("features") or []
    wildfires = [_wildfire_record(feature) for feature in features]
    total_matched = body.get("numberMatched") or body.get("totalFeatures") or len(wildfires)

    return WildfireQueryResult(
        wildfires=wildfires,
        returned_count=len(wildfires),
        total_matched=total_matched,
        limit=limit,
        offset=offset,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=feature_url(CONFIG, constants.WILDFIRE_TYPE_NAME, **request),
            cached=was_cached,
            schema_name="bcgw.WildfireQueryResult",
            coverage=pick(
                lang,
                f"{len(wildfires)} of {total_matched} total matching fires returned",
                f"{len(wildfires)} feux renvoyés sur {total_matched} correspondants",
            ),
            freshness=pick(
                lang,
                "updated as fire perimeters are re-mapped during fire season",
                "mis à jour à mesure que les périmètres des feux sont recartographiés pendant "
                "la saison des feux ; les statuts (FIRE_STATUS) restent en anglais, comme à la "
                "source",
            ),
            lang=lang,
        ),
    )


def _mining_tenure_record(feature: dict[str, Any]) -> MiningTenureRecord:
    props = feature.get("properties") or {}
    return MiningTenureRecord(
        tenure_number_id=props["TENURE_NUMBER_ID"],
        claim_name=props.get("CLAIM_NAME") or None,
        tenure_type_code=props.get("TENURE_TYPE_CODE") or None,
        tenure_type_description=props.get("TENURE_TYPE_DESCRIPTION") or None,
        tenure_sub_type_description=props.get("TENURE_SUB_TYPE_DESCRIPTION") or None,
        title_type_description=props.get("TITLE_TYPE_DESCRIPTION") or None,
        issue_date=_parse_bc_date(props.get("ISSUE_DATE")),
        good_to_date=_parse_bc_date(props.get("GOOD_TO_DATE")),
        area_hectares=props.get("AREA_IN_HECTARES"),
        owner_name=props.get("OWNER_NAME") or None,
        percent_ownership=props.get("PERCENT_OWNERSHIP"),
        number_of_owners=props.get("NUMBER_OF_OWNERS"),
        statement_of_work_event_count=props.get("STATEMENT_OF_WORK_EVENT_COUNT"),
        termination_date=_parse_bc_date(props.get("TERMINATION_DATE")),
        geometry=feature.get("geometry"),
    )


_TENURE_TYPE_CODES = {"mineral": "M", "placer": "P"}


async def get_mining_tenure(
    *,
    tenure_type: str | None = None,
    owner_name: str | None = None,
    min_area_hectares: float | None = None,
    include_geometry: bool = False,
    limit: int = constants.ROWS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> MiningTenureQueryResult:
    """Query acquired BC mineral/placer mining tenure (claims).

    `tenure_type` is "mineral" or "placer" (maps to BCGW's own 'M'/'P'
    TENURE_TYPE_CODE) if given. `owner_name` matches the start of a word
    in OWNER_NAME, which BCGW stores in upper case (confirmed live), so
    the input is upper-cased first. A plain substring match let "teck"
    reach individual free miners such as "BIATECKI, ..." (1,318 owners
    matched '%TECK%' on 2026-10-03, 1,312 matched at a word start).
    """
    _check_limit_offset(limit, offset, lang)
    if tenure_type is not None and tenure_type not in _TENURE_TYPE_CODES:
        raise_localized(
            InvalidInput,
            f"tenure_type must be one of {sorted(_TENURE_TYPE_CODES)}, got {tenure_type!r}.",
            f"tenure_type doit valoir l'une des valeurs {sorted(_TENURE_TYPE_CODES)} "
            f"(reçu {tenure_type!r}).",
            lang,
        )

    clauses: list[str] = []
    if tenure_type is not None:
        clauses.append(f"TENURE_TYPE_CODE='{_TENURE_TYPE_CODES[tenure_type]}'")
    if owner_name and owner_name.strip():
        pattern = _escape_cql_literal(owner_name.strip().upper())
        # A word starts the name, follows a space, or opens a parenthesis.
        starts = (f"'{pattern}%'", f"'% {pattern}%'", f"'%({pattern}%'")
        clauses.append("(" + " OR ".join(f"OWNER_NAME LIKE {s}" for s in starts) + ")")
    if min_area_hectares is not None:
        clauses.append(f"AREA_IN_HECTARES>={min_area_hectares}")
    cql_filter = " AND ".join(clauses) if clauses else None

    property_names = None if include_geometry else constants.MINING_TENURE_ATTRIBUTE_FIELDS

    request: dict[str, Any] = {
        "cql_filter": cql_filter,
        "property_names": property_names,
        "srs_name": constants.DEFAULT_SRS,
        "sort_by": constants.DEFAULT_SORT_FIELD,
        "count": limit,
        "start_index": offset,
    }

    async def fetch() -> dict[str, Any]:
        return await get_features(CONFIG, constants.MINING_TENURE_TYPE_NAME, **request)

    cache_key = f"bcgw:mining-tenure:{cql_filter}:{include_geometry}:{limit}:{offset}"
    body, was_cached = await cached_fetch(
        cache_key, constants.CACHE_TTL_MINING_TENURE_SECONDS, fetch
    )
    features = body.get("features") or []
    tenures = [_mining_tenure_record(feature) for feature in features]
    total_matched = body.get("numberMatched") or body.get("totalFeatures") or len(tenures)

    return MiningTenureQueryResult(
        tenures=tenures,
        returned_count=len(tenures),
        total_matched=total_matched,
        limit=limit,
        offset=offset,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=feature_url(CONFIG, constants.MINING_TENURE_TYPE_NAME, **request),
            cached=was_cached,
            schema_name="bcgw.MiningTenureQueryResult",
            coverage=pick(
                lang,
                f"{len(tenures)} of {total_matched} total matching tenures returned",
                f"{len(tenures)} titres miniers renvoyés sur {total_matched} correspondants",
            ),
            lang=lang,
        ),
    )


async def _fields(type_name: str) -> list[tuple[str, str]]:
    """The layer's (name, type) fields from DescribeFeatureType, cached."""

    async def fetch() -> list[tuple[str, str]]:
        return await describe_feature_type(CONFIG, type_name)

    fields, _ = await cached_fetch(
        f"bcgw:describe:{type_name}", constants.CACHE_TTL_DESCRIBE_SECONDS, fetch
    )
    return fields


async def _attribute_fields(type_name: str) -> str | None:
    """The layer's non-geometry fields as a propertyName list (None if it has none)."""
    names = [name for name, kind in await _fields(type_name) if not kind.startswith("gml:")]
    return ",".join(names) or None


async def _geometry_field(type_name: str, lang: str = "en") -> str:
    """The layer's geometry column: the field whose type starts with "gml:".

    Checked live 2026-10-03: SHAPE on the fire points, fire polygons and
    park layers; GEOMETRY is not a field there and a propertyName naming it
    answers HTTP 400.
    """
    for name, kind in await _fields(type_name):
        if kind.startswith("gml:"):
            return name
    raise_localized(
        InvalidInput,
        f"bcgw: layer {type_name!r} has no geometry column; set include_geometry=false.",
        f"bcgw : la couche {type_name!r} n'a pas de colonne de géométrie ; passez "
        "include_geometry=false.",
        lang,
    )


async def _geometry_features(
    type_name: str, request: dict[str, Any], lang: str = "en"
) -> dict[str, Any]:
    """GetFeature with geometry, read under GEOMETRY_RESPONSE_BYTES_MAX.

    `get_features` buffers and parses the whole response, which for polygons
    can be tens of MB, so this goes through the streaming reader: a declared
    Content-Length above the cap is refused unread, and an undeclared one
    (GeoServer's usual chunked answer) stops at the cap.
    """
    url = feature_url(CONFIG, type_name, **request)
    limiter = get_limiter(
        CONFIG.source, rate=CONFIG.rate_limit_per_second, capacity=CONFIG.rate_limit_capacity
    )
    try:
        downloaded = await file_download.download(
            url,
            allow_host=lambda host: host == constants.DOMAIN,
            limiter_for=lambda _host: limiter,
            max_bytes=constants.GEOMETRY_RESPONSE_BYTES_MAX,
            context="bcgw",
            timeout=120.0,
        )
    except UpstreamError as exc:
        # The streaming reader calls every refused request "HTTP 400", and the
        # service's own reason (a malformed CQL filter, an unknown layer or
        # field) is what the caller needs. Ask for one row of the sort field:
        # it raises InvalidInput with that reason when the request itself is
        # bad, and succeeds when the failure was the size or the service.
        await get_features(
            CONFIG,
            type_name,
            cql_filter=request["cql_filter"],
            property_names=constants.DEFAULT_SORT_FIELD,
            sort_by=request["sort_by"],
            count=1,
        )
        megabytes = constants.GEOMETRY_RESPONSE_BYTES_MAX // (1024 * 1024)
        raise_localized(
            UpstreamError,
            f"bcgw: the request with geometry failed or is over the {megabytes} MB response "
            f"limit. Ask for fewer features (limit=1), a narrower cql_filter, or set "
            f"include_geometry=false. Cause: {exc}",
            f"bcgw : la requête avec géométrie a échoué ou dépasse la limite de {megabytes} Mo. "
            f"Demandez moins d'entités (limit=1), un cql_filter plus étroit, ou passez "
            f"include_geometry=false. Cause : {exc}",
            lang,
        )
    try:
        body = json.loads(downloaded.body)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise_localized(
            UpstreamError,
            "bcgw: the geometry response was not a GeoJSON object.",
            "bcgw : la réponse avec géométrie n'est pas un objet GeoJSON.",
            lang,
        )
    return body


def _trim_geometry(body: dict[str, Any]) -> dict[str, Any]:
    """The body with geometries past GEOMETRY_BYTES_MAX dropped, and how many.

    Trimmed before the result is cached, so the cache holds the budgeted
    result and not the full GeoJSON.
    """
    omitted = 0
    used = 0
    for feature in body.get("features") or []:
        geometry = feature.get("geometry")
        if geometry is None:
            continue
        size = len(json.dumps(geometry, separators=(",", ":")))
        if used + size > constants.GEOMETRY_BYTES_MAX:
            feature["geometry"] = None
            omitted += 1
        else:
            used += size
    body["geometry_omitted"] = omitted
    return body


async def query_layer(
    type_name: str,
    *,
    cql_filter: str | None = None,
    property_names: str | None = None,
    include_geometry: bool = False,
    sort_by: str | None = None,
    limit: int = constants.ROWS_LIMIT_DEFAULT,
    offset: int = 0,
    lang: str = "en",
) -> LayerQueryResult:
    """Query any BCGW layer by its type_name (e.g.
    "WHSE_MINERAL_TENURE.MTA_ACQUIRED_TENURE_SVW").

    Discover a layer's type_name via ckan_* (portal="bc") -- a WFS/WMS-queryable
    dataset's package carries a resource whose URL embeds it right after
    "openmaps.gov.bc.ca/geo/pub/". `property_names` is a comma-separated
    field list; when omitted and `include_geometry` is false, the layer's
    own non-geometry fields (from DescribeFeatureType, cached) are asked
    for, so no geometry is downloaded.

    Confirmed live 2026-09-22: this GeoServer instance answers HTTP 400
    ("Cannot do natural order without a primary key") whenever a request
    would genuinely page (more rows match than `limit`) with no `sort_by`
    given -- reproduced against the mining tenure layer, not a one-off.
    `sort_by` therefore defaults to "OBJECTID" here when the caller
    doesn't supply one, since that is BCGW's standard ArcSDE row
    identifier and present on the layers checked; pass a different
    `sort_by` explicitly if a specific layer genuinely lacks it.
    """
    _check_limit_offset(limit, offset, lang)
    type_name = type_name.strip()
    if not type_name:
        raise_localized(
            InvalidInput,
            "type_name must not be empty.",
            "type_name ne doit pas être vide.",
            lang,
        )
    effective_sort_by = sort_by if sort_by is not None else constants.DEFAULT_SORT_FIELD
    # Without a field list GeoServer sends every polygon, only for this function
    # to drop it (live 2026-10-03: 25 mining tenures were 36 KB with geometry).
    # Name the layer's own non-geometry fields instead, so none is downloaded.
    requested_fields = property_names
    if not property_names and not include_geometry:
        requested_fields = await _attribute_fields(type_name)
    if include_geometry and property_names:
        # propertyName drops the geometry unless the geometry column is in
        # the list (every record came back "geometry": null before
        # 2026-10-03), and its name varies by layer, so look it up.
        geometry_field = await _geometry_field(type_name, lang)
        listed = {p.strip().upper() for p in property_names.split(",")}
        if geometry_field.upper() not in listed:
            requested_fields = f"{property_names},{geometry_field}"

    requested = limit
    if include_geometry:
        limit = min(limit, constants.GEOMETRY_ROWS_MAX)

    request: dict[str, Any] = {
        "cql_filter": cql_filter,
        "property_names": requested_fields,
        "srs_name": constants.DEFAULT_SRS if include_geometry else None,
        "sort_by": effective_sort_by,
        "count": limit,
        "start_index": offset,
    }

    async def fetch() -> dict[str, Any]:
        if not include_geometry:
            return await get_features(CONFIG, type_name, **request)
        return _trim_geometry(await _geometry_features(type_name, request, lang))

    # repr of a tuple, not a ":" join: cql_filter, property_names and sort_by are free
    # text and ECQL time literals hold ":", so a join let two requests share one key.
    request_key = (
        type_name,
        cql_filter,
        property_names,
        include_geometry,
        sort_by,
        limit,
        offset,
    )
    cache_key = f"bcgw:layer:{request_key!r}"
    body, was_cached = await cached_fetch(cache_key, constants.CACHE_TTL_GENERIC_SECONDS, fetch)
    features = body.get("features") or []
    omitted = int(body.get("geometry_omitted") or 0)
    records = [
        {**(feature.get("properties") or {}), "geometry": feature.get("geometry")}
        if include_geometry
        else dict(feature.get("properties") or {})
        for feature in features
    ]
    total_matched = body.get("numberMatched") or body.get("totalFeatures") or len(records)
    notes: list[str] = []
    budget_mb = constants.GEOMETRY_BYTES_MAX // 1_000_000
    if limit < requested:
        notes.append(
            pick(
                lang,
                f"With geometry, at most {limit} features are returned per call (a polygon "
                f"layer can hold megabytes per feature); continue with "
                f"offset={offset + len(records)}.",
                f"Avec la géométrie, au plus {limit} entités sont renvoyées par appel (une "
                f"couche de polygones peut peser plusieurs Mo par entité) ; continuez avec "
                f"offset={offset + len(records)}.",
            )
        )
    if omitted:
        notes.append(
            pick(
                lang,
                f"{omitted} geometry(ies) left out: together the geometries exceed the "
                f"{budget_mb} MB budget. Ask for those features one at a time with a "
                "narrower cql_filter.",
                f"{omitted} géométrie(s) omise(s) : ensemble, les géométries dépassent le "
                f"budget de {budget_mb} Mo. Demandez ces entités une à la fois avec un "
                "cql_filter plus étroit.",
            )
        )

    return LayerQueryResult(
        type_name=type_name,
        records=records,
        returned_count=len(records),
        total_matched=total_matched,
        limit=limit,
        offset=offset,
        cql_filter=cql_filter,
        geometry_omitted=omitted,
        note=" ".join(notes) or None,
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=feature_url(CONFIG, type_name, **request),
            cached=was_cached,
            schema_name="bcgw.LayerQueryResult",
            coverage=pick(
                lang,
                f"{len(records)} of {total_matched} total matching records returned",
                f"{len(records)} enregistrements renvoyés sur {total_matched} correspondants ; "
                "noms de champs et valeurs tels que publiés par la source, en anglais",
            ),
            lang=lang,
        ),
    )
