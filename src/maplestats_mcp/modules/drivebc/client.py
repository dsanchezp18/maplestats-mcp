"""Client for DriveBC's Open511 API. See the package docstring for what was
confirmed live (licence, paging, the hard rate limit).

The whole active list is fetched once (one or two requests) and cached for
three minutes; every filter is applied in memory, so a burst of tool calls
costs one upstream request rather than one per call.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime
from itertools import pairwise
from typing import Any

import httpx

from maplestats_mcp.modules.drivebc import constants as c
from maplestats_mcp.modules.drivebc.schemas import (
    Area,
    AreaList,
    EventArea,
    EventCount,
    EventDetail,
    EventRoad,
    EventSearch,
    EventSummary,
    RoadEvent,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import api_get
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.models import Provenance
from maplestats_mcp.shared.rate_limiter import get_limiter

_FRESHNESS = "Live: DriveBC updates events as they change; cached here for three minutes."
_FRESHNESS_FR = (
    "En direct : DriveBC met à jour les événements à mesure qu'ils changent ; conservés ici en "
    "cache trois minutes."
)


async def _get(url: str, params: dict[str, Any], lang: str = "en") -> Any:
    await get_limiter(c.SOURCE, c.RATE_LIMIT_PER_SECOND, c.RATE_LIMIT_CAPACITY).acquire()
    try:
        return await api_get(url, params={"format": "json", **params}, timeout=60.0)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 429:
            raise_localized(
                UpstreamUnavailable,
                "DriveBC's Open511 API is rate-limiting requests (HTTP 429); try again in a minute.",
                "l'API Open511 de DriveBC limite le nombre de requêtes (HTTP 429) ; réessayez dans "
                "une minute.",
                lang,
            )
        if status >= 500:
            raise_localized(
                UpstreamUnavailable,
                f"DriveBC's Open511 API answered HTTP {status}.",
                f"l'API Open511 de DriveBC a répondu par une erreur HTTP {status}.",
                lang,
            )
        raise_localized(
            UpstreamError,
            f"DriveBC's Open511 API answered HTTP {status} for {url}.",
            f"l'API Open511 de DriveBC a répondu par une erreur HTTP {status} pour {url}.",
            lang,
        )
    except (httpx.TimeoutException, httpx.NetworkError) as exc:
        raise_localized(
            UpstreamUnavailable,
            f"DriveBC's Open511 API did not answer: {exc}",
            f"l'API Open511 de DriveBC n'a pas répondu ({exc})",
            lang,
        )
    except httpx.DecodingError:
        raise_localized(
            UpstreamError,
            f"DriveBC's Open511 API returned non-JSON from {url}.",
            f"l'API Open511 de DriveBC a renvoyé autre chose que du JSON pour {url}.",
            lang,
        )
    except httpx.HTTPError as exc:
        # What is left after the cases above: a server that drops the
        # connection mid-response (RemoteProtocolError) or loops through
        # redirects (TooManyRedirects). Neither is a typed error otherwise.
        raise_localized(
            UpstreamUnavailable,
            f"DriveBC's Open511 API could not be read ({type(exc).__name__}: {exc}).",
            f"l'API Open511 de DriveBC n'a pas pu être lue ({type(exc).__name__} : {exc}).",
            lang,
        )


async def _events(lang: str = "en") -> tuple[list[dict[str, Any]], bool]:
    """Every ACTIVE event, all pages (the API reports no total, only an offset)."""

    async def fetch() -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for page in range(c.MAX_PAGES):
            body = await _get(
                c.EVENTS_URL,
                {"status": "ACTIVE", "limit": c.PAGE_SIZE, "offset": page * c.PAGE_SIZE},
                lang,
            )
            if not isinstance(body, dict) or "events" not in body:
                raise_localized(
                    UpstreamError,
                    "DriveBC's Open511 events response has no 'events' list.",
                    "la réponse des événements de l'API Open511 de DriveBC n'a pas de liste "
                    "« events ».",
                    lang,
                )
            batch = list_or_empty(body, "events")
            events.extend(batch)
            if len(batch) < c.PAGE_SIZE:
                return events
        raise_localized(
            UpstreamError,
            f"DriveBC listed more than {c.PAGE_SIZE * c.MAX_PAGES} active events; refusing to "
            "page further.",
            f"DriveBC liste plus de {c.PAGE_SIZE * c.MAX_PAGES} événements actifs ; la lecture "
            "s'arrête là.",
            lang,
        )

    return await cached_fetch("drivebc:events", c.CACHE_TTL_EVENTS, fetch)


async def _areas(lang: str = "en") -> tuple[list[dict[str, Any]], bool]:
    async def fetch() -> list[dict[str, Any]]:
        body = await _get(c.AREAS_URL, {}, lang)
        if not isinstance(body, dict) or "areas" not in body:
            raise_localized(
                UpstreamError,
                "DriveBC's Open511 areas response has no 'areas' list.",
                "la réponse des districts de l'API Open511 de DriveBC n'a pas de liste « areas ».",
                lang,
            )
        return list_or_empty(body, "areas")

    return await cached_fetch("drivebc:areas", c.CACHE_TTL_AREAS, fetch)


def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None
    # Seen live with a -07:00 offset; a naive value is read as UTC so sorting never mixes kinds.
    return parsed.replace(tzinfo=UTC) if parsed and parsed.tzinfo is None else parsed


def _first_point(geography: dict[str, Any]) -> tuple[float | None, float | None]:
    coords: Any = geography.get("coordinates")
    # Point: [lon, lat]; LineString: [[lon, lat], ...]; deeper for Multi*.
    while isinstance(coords, list) and coords and isinstance(coords[0], list):
        coords = coords[0]
    if isinstance(coords, list) and len(coords) >= 2:
        try:
            return float(coords[1]), float(coords[0])
        except (TypeError, ValueError):
            return None, None
    return None, None


def _record(raw: dict[str, Any]) -> RoadEvent:
    geography = raw.get("geography") or {}
    latitude, longitude = _first_point(geography)
    return RoadEvent(
        event_id=str(raw.get("id", "")),
        headline=raw.get("headline") or None,
        event_type=str(raw.get("event_type") or ""),
        subtypes=[str(s) for s in list_or_empty(raw, "event_subtypes")],
        severity=raw.get("severity") or None,
        status=raw.get("status") or None,
        description=raw.get("description") or None,
        roads=[
            EventRoad(
                name=r.get("name") or None,
                from_point=r.get("from") or None,
                to_point=r.get("to") or None,
                direction=r.get("direction") or None,
                state=r.get("state") or None,
            )
            for r in list_or_empty(raw, "roads")
        ],
        areas=[
            EventArea(area_id=str(a.get("id", "")), name=str(a.get("name", "")))
            for a in list_or_empty(raw, "areas")
        ],
        created=_time(raw.get("created")),
        updated=_time(raw.get("updated")),
        schedule=[str(i) for i in list_or_empty(raw.get("schedule") or {}, "intervals")],
        geometry_type=geography.get("type"),
        latitude=latitude,
        longitude=longitude,
        url=str(raw.get("url") or f"{c.EVENTS_URL}/{raw.get('id', '')}"),
    )


def _provenance(
    schema: str, cached: bool, coverage: str | None = None, lang: str = "en"
) -> Provenance:
    return make_provenance(
        source=c.SOURCE,
        url=f"{c.EVENTS_URL}?format=json&status=ACTIVE&limit={c.PAGE_SIZE}",
        cached=cached,
        schema_name=schema,
        freshness=pick(lang, _FRESHNESS, _FRESHNESS_FR),
        coverage=coverage,
        limits=pick(
            lang,
            "Active events on provincial highways managed by the BC government; municipal "
            "streets are not covered. Text is English only.",
            "Événements actifs sur les routes provinciales gérées par le gouvernement de la "
            "Colombie-Britannique ; les rues municipales ne sont pas couvertes. Les textes "
            "(titres, descriptions, noms de routes et de districts) n'existent qu'en anglais "
            "à la source.",
        ),
        licence=pick(lang, c.LICENCE, c.LICENCE_FR),
        lang=lang,
    )


def _upper(value: str | None, allowed: tuple[str, ...], name: str, lang: str = "en") -> str | None:
    if value is None or not value.strip():
        return None
    wanted = value.strip().upper().replace(" ", "_")
    if wanted not in allowed:
        raise_localized(
            InvalidInput,
            f"{name} must be one of {', '.join(allowed)}; got '{value}'.",
            f"{name} doit valoir l'une des valeurs {', '.join(allowed)} (reçu « {value} »).",
            lang,
        )
    return wanted


def _bbox(bbox: list[float] | None, lang: str = "en") -> tuple[float, float, float, float] | None:
    if bbox is None:
        return None
    if len(bbox) != 4:
        raise_localized(
            InvalidInput,
            "bbox is [min_lon, min_lat, max_lon, max_lat].",
            "bbox s'écrit [min_lon, min_lat, max_lon, max_lat].",
            lang,
        )
    min_lon, min_lat, max_lon, max_lat = bbox
    if not (min_lon < max_lon and min_lat < max_lat):
        raise_localized(
            InvalidInput,
            f"bbox must have min < max on both axes, got {bbox}.",
            f"bbox doit avoir min < max sur les deux axes (reçu {bbox}).",
            lang,
        )
    return min_lon, min_lat, max_lon, max_lat


def _points(geography: dict[str, Any]) -> list[tuple[float, float]]:
    coords: Any = geography.get("coordinates")
    if geography.get("type") == "Point":
        coords = [coords]
    points: list[tuple[float, float]] = []
    for pair in coords or []:
        if isinstance(pair, list) and len(pair) >= 2:
            try:
                points.append((float(pair[0]), float(pair[1])))
            except (TypeError, ValueError):
                continue
    return points


def _segment_crosses(
    box: tuple[float, float, float, float],
    start: tuple[float, float],
    end: tuple[float, float],
) -> bool:
    """Liang-Barsky: True when the segment start-end passes through the box."""
    west, south, east, north = box
    (x0, y0), (x1, y1) = start, end
    t_in, t_out = 0.0, 1.0
    for p, q in (
        (x0 - x1, x0 - west),
        (x1 - x0, east - x0),
        (y0 - y1, y0 - south),
        (y1 - y0, north - y0),
    ):
        if p == 0:
            # Parallel to this edge: it misses the box unless it lies between the edges.
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            t_in = max(t_in, t)
        else:
            t_out = min(t_out, t)
        if t_in > t_out:
            return False
    return True


def _touches_box(box: tuple[float, float, float, float], points: list[tuple[float, float]]) -> bool:
    """True when a vertex is in the box or a segment between consecutive vertices crosses it.

    A long road segment can cross a small box with no vertex inside it, so
    the vertices alone miss it. `_points` returns one Point or one LineString
    (the only types DriveBC sends), so consecutive points are one line.
    """
    if any(box[0] <= lon <= box[2] and box[1] <= lat <= box[3] for lon, lat in points):
        return True
    return any(_segment_crosses(box, a, b) for a, b in pairwise(points))


# A highway number with its optional letter suffix (1, 16, 7B, 97C): one designator.
_DESIGNATOR = re.compile(r"\d+[a-z]?")


def _road_matches(raw: dict[str, Any], road: str) -> bool:
    """'Highway 1', 'hwy 1', '1' all match Highway 1 but not Highway 16; '7B' is not 97B."""
    wanted = road.strip().casefold()
    for prefix in ("highway ", "hwy ", "hwy"):
        wanted = wanted.removeprefix(prefix)
    # A designator is a whole token of the name: as a substring "7b" would also match
    # "Highway 97B" and "1a" "Highway 11A", and compared with the whole name it would miss
    # "Highway 97C (Okanagan Connector)". Anything else is a name ("Coquihalla"), searched
    # as text.
    designator = _DESIGNATOR.fullmatch(wanted) is not None
    token = re.compile(rf"(?<![0-9a-z]){re.escape(wanted)}(?![0-9a-z])")
    for r in list_or_empty(raw, "roads"):
        name = str(r.get("name") or "").casefold()
        found = token.search(name) is not None if designator else wanted in name
        if found:
            return True
    return False


def _area_matches(raw: dict[str, Any], area: str) -> bool:
    wanted = area.strip().casefold()
    for a in list_or_empty(raw, "areas"):
        area_id = str(a.get("id", "")).casefold()
        name = str(a.get("name", "")).casefold()
        if wanted in (area_id, area_id.removeprefix("drivebc.ca/")) or wanted in name:
            return True
    return False


def _filter(
    events: list[dict[str, Any]],
    *,
    event_type: str | None,
    severity: str | None,
    subtype: str | None,
    area: str | None,
    road: str | None,
    bbox: list[float] | None,
    query: str | None,
    lang: str = "en",
) -> list[dict[str, Any]]:
    kind = _upper(event_type, c.EVENT_TYPES, "event_type", lang)
    level = _upper(severity, c.SEVERITIES, "severity", lang)
    box = _bbox(bbox, lang)
    sub = subtype.strip().upper().replace(" ", "_") if subtype and subtype.strip() else None
    needle = query.strip().casefold() if query and query.strip() else None
    kept = []
    for raw in events:
        if kind and raw.get("event_type") != kind:
            continue
        if level and raw.get("severity") != level:
            continue
        if sub and sub not in list_or_empty(raw, "event_subtypes"):
            continue
        if area and not _area_matches(raw, area):
            continue
        if road and not _road_matches(raw, road):
            continue
        if box and not _touches_box(box, _points(raw.get("geography") or {})):
            continue
        if needle and needle not in str(raw.get("description") or "").casefold():
            continue
        kept.append(raw)
    return kept


def _sort(events: list[dict[str, Any]]) -> None:
    """MAJOR first, then most recently updated (two stable sorts)."""
    events.sort(
        key=lambda raw: _time(raw.get("updated")) or datetime.min.replace(tzinfo=UTC), reverse=True
    )
    events.sort(key=lambda raw: raw.get("severity") != "MAJOR")


async def search_events(
    *,
    event_type: str | None = None,
    severity: str | None = None,
    subtype: str | None = None,
    area: str | None = None,
    road: str | None = None,
    bbox: list[float] | None = None,
    query: str | None = None,
    limit: int = c.LIMIT_DEFAULT,
    lang: str = "en",
) -> EventSearch:
    """Active events matching every filter given, MAJOR first, newest first."""
    if not 1 <= limit <= c.LIMIT_MAX:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {c.LIMIT_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {c.LIMIT_MAX} (reçu {limit}).",
            lang,
        )
    filters = {
        "event_type": event_type,
        "severity": severity,
        "subtype": subtype,
        "area": area,
        "road": road,
        "bbox": bbox,
        "query": query,
    }
    _filter([], **filters, lang=lang)  # bad arguments fail before any request
    events, cached = await _events(lang)
    kept = _filter(events, **filters, lang=lang)
    _sort(kept)
    return EventSearch(
        total_active=len(events),
        total_matches=len(kept),
        events=[_record(raw) for raw in kept[:limit]],
        provenance=_provenance(
            "drivebc.EventSearch",
            cached,
            pick(
                lang,
                f"{len(kept)} of {len(events)} active events match; showing "
                f"{min(limit, len(kept))}.",
                f"{len(kept)} événements actifs sur {len(events)} correspondent ; "
                f"{min(limit, len(kept))} affichés.",
            ),
            lang,
        ),
    )


async def get_event(event_id: str, lang: str = "en") -> EventDetail:
    """One active event with its full GeoJSON geometry."""
    wanted = event_id.strip()
    if not wanted:
        raise_localized(
            InvalidInput,
            "event_id must not be empty (e.g. 'drivebc.ca/RIDE-102765').",
            "event_id ne doit pas être vide (p. ex. « drivebc.ca/RIDE-102765 »).",
            lang,
        )
    events, cached = await _events(lang)
    for raw in events:
        ident = str(raw.get("id", ""))
        if wanted in (ident, ident.removeprefix("drivebc.ca/")):
            km = raw.get("+linear_reference_km")
            return EventDetail(
                event=_record(raw),
                geometry=raw.get("geography") or {},
                linear_reference_km=float(km) if isinstance(km, int | float) else None,
                provenance=_provenance("drivebc.EventDetail", cached, lang=lang),
            )
    raise_localized(
        NotFound,
        f"No active DriveBC event '{event_id}'. It may have ended; use drivebc_search_events.",
        f"aucun événement DriveBC actif « {event_id} ». Il est peut-être terminé ; utilisez "
        "drivebc_search_events.",
        lang,
    )


def _group_values(raw: dict[str, Any], group_by: str) -> list[str]:
    if group_by == "event_type":
        return [str(raw.get("event_type") or "unknown")]
    if group_by == "severity":
        return [str(raw.get("severity") or "unknown")]
    if group_by == "subtype":
        return [str(s) for s in list_or_empty(raw, "event_subtypes")] or ["none"]
    if group_by == "area":
        return [str(a.get("name") or a.get("id")) for a in list_or_empty(raw, "areas")] or ["none"]
    return [str(r.get("name") or "unnamed") for r in list_or_empty(raw, "roads")] or ["none"]


async def summarize_events(
    group_by: str = "area",
    *,
    event_type: str | None = None,
    severity: str | None = None,
    area: str | None = None,
    road: str | None = None,
    lang: str = "en",
) -> EventSummary:
    """Counts of active events by one field, after the same filters as the search."""
    if group_by not in c.GROUP_FIELDS:
        raise_localized(
            InvalidInput,
            f"group_by must be one of {', '.join(c.GROUP_FIELDS)}.",
            f"group_by doit valoir l'une des valeurs {', '.join(c.GROUP_FIELDS)}.",
            lang,
        )
    _filter(
        [],
        event_type=event_type,
        severity=severity,
        subtype=None,
        area=area,
        road=road,
        bbox=None,
        query=None,
        lang=lang,
    )
    events, cached = await _events(lang)
    kept = _filter(
        events,
        event_type=event_type,
        severity=severity,
        subtype=None,
        area=area,
        road=road,
        bbox=None,
        query=None,
        lang=lang,
    )
    totals: Counter[str] = Counter()
    major: Counter[str] = Counter()
    for raw in kept:
        for value in _group_values(raw, group_by):
            totals[value] += 1
            major[value] += raw.get("severity") == "MAJOR"
    return EventSummary(
        group_by=group_by,
        total_matches=len(kept),
        groups=[
            EventCount(value=value, events=count, major=major[value])
            for value, count in totals.most_common()
        ],
        provenance=_provenance("drivebc.EventSummary", cached, lang=lang),
    )


async def list_areas(lang: str = "en") -> AreaList:
    """The 11 Ministry districts, with the number of active events in each."""
    areas, areas_cached = await _areas(lang)
    events, events_cached = await _events(lang)
    counts: Counter[str] = Counter(
        str(a.get("id", "")) for raw in events for a in list_or_empty(raw, "areas")
    )
    return AreaList(
        areas=[
            Area(
                area_id=str(a.get("id", "")),
                name=str(a.get("name", "")),
                geonames_url=a.get("url") or None,
                active_events=counts[str(a.get("id", ""))],
            )
            for a in areas
        ],
        provenance=make_provenance(
            source=c.SOURCE,
            url=f"{c.AREAS_URL}?format=json",
            cached=areas_cached and events_cached,
            schema_name="drivebc.AreaList",
            freshness=pick(
                lang,
                "Districts are static; event counts are live (cached three minutes).",
                "Les districts ne changent pas ; les nombres d'événements sont en direct (en "
                "cache trois minutes). Noms de districts en anglais, comme à la source.",
            ),
            licence=pick(lang, c.LICENCE, c.LICENCE_FR),
            lang=lang,
        ),
    )
