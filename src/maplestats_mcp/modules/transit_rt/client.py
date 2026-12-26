"""Client for the transit_rt family of GTFS-Realtime feeds. See the module
docstring for the feed shapes and per-agency quirks confirmed live.
"""

from __future__ import annotations

import asyncio
import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, NoReturn
from zoneinfo import ZoneInfo

import httpx
from google.protobuf.message import DecodeError
from google.transit import gtfs_realtime_pb2

from maplestats_mcp.modules.transit_rt import constants
from maplestats_mcp.modules.transit_rt.constants import System
from maplestats_mcp.modules.transit_rt.schemas import (
    AlertPeriod,
    ServiceAlert,
    ServiceAlerts,
    StopTimePrediction,
    StopTimePredictions,
    SystemInfo,
    SystemList,
    VehiclePosition,
    VehiclePositions,
)
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.csv_files import MAX_FILE_BYTES
from maplestats_mcp.shared.envelope import make_provenance, raise_localized
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import get_raw
from maplestats_mcp.shared.i18n import pick
from maplestats_mcp.shared.limits import join_limits
from maplestats_mcp.shared.rate_limiter import get_limiter

_FRESHNESS = "real-time; each agency regenerates its feeds every few seconds"
_FRESHNESS_FR = "temps réel ; chaque société régénère ses flux toutes les quelques secondes"
_CANCELED = gtfs_realtime_pb2.TripDescriptor.ScheduleRelationship.Value("CANCELED")
_EFFECTS = frozenset(gtfs_realtime_pb2.Alert.Effect.keys())
_TAG = re.compile(r"<[a-zA-Z/][^>]*>")
_DATA_EFFECT = re.compile(r'data-effect="([A-Z_]+)"')


def _now() -> datetime:
    return datetime.now(UTC)


def resolve_system(system: str, lang: str = "en") -> System:
    key = system.strip().lower()
    if key not in constants.SYSTEMS:
        known = ", ".join(constants.SYSTEMS)
        raise_localized(
            InvalidInput,
            f"Unknown system {system!r}. Known: {known}. Edmonton is in ets_*, BC Transit in "
            "bc_transit_*.",
            f"Réseau inconnu : {system!r}. Réseaux connus : {known}. Edmonton est dans ets_*, "
            "BC Transit dans bc_transit_*.",
            lang,
        )
    return constants.SYSTEMS[key]


class _FeedFailure(Exception):
    """A feed that could not be read, with its message in both languages.

    Raised inside the cached fetch, whose waiters all receive the exception of the call
    that started it (shared/cache.py): a typed error built there carries that first
    caller's language to every other caller. `_fetch_feed` turns this into the typed
    error in each caller's own language.
    """

    def __init__(self, error: type[ValueError], en: str, fr: str) -> None:
        super().__init__(en)
        self.error = error
        self.en = en
        self.fr = fr


def _failure_text(failure: _FeedFailure | UpstreamError | UpstreamUnavailable, lang: str) -> str:
    if isinstance(failure, _FeedFailure):
        return pick(lang, failure.en, failure.fr)
    return str(failure)


def _redirect_target(system: System, current: str, location: str, label: str) -> str:
    """The URL a redirect points to, once it is known to stay inside `system.hosts` over https.

    A Location header is the upstream's word, and a feed read must not be steered
    to a host its publisher never named. The URL is parsed with httpx, the library
    that makes the next request, so the host checked is the host connected to
    ("https://data.calgary.ca@other.example/" names other.example).
    """
    try:
        target = httpx.URL(current).join(location)
    except httpx.InvalidURL:
        raise _FeedFailure(
            UpstreamError,
            f"{label} redirected to an address that is not a valid URL; not followed.",
            f"{label} a redirigé vers une adresse qui n'est pas une URL valide ; redirection "
            "non suivie.",
        ) from None
    if target.scheme != "https":
        raise _FeedFailure(
            UpstreamError,
            f"{label} redirected away from https ({target.scheme}://{target.host}); not followed.",
            f"{label} a redirigé hors de https ({target.scheme}://{target.host}) ; redirection "
            "non suivie.",
        )
    # httpx reports the default port (443) as None, so any other port is another service.
    if target.host not in system.hosts or target.port is not None:
        where = f"{target.host}:{target.port}" if target.port else target.host
        raise _FeedFailure(
            UpstreamError,
            f"{label} redirected to {where}, which is not one of the hosts {system.name} "
            "publishes its feeds from; not followed.",
            f"{label} a redirigé vers {where}, qui n'est pas l'un des hôtes d'où {system.name} "
            "publie ses flux ; redirection non suivie.",
        )
    return str(target)


async def _pace(url: str) -> None:
    """Wait for this host's turn: one request a second to each host, redirect hops included.

    data.calgary.ca's robots.txt asks for a Crawl-delay of 1, and one feed read there is
    three requests (two on data.calgary.ca, one on its storage host), so the turn is
    taken for every request, not once per feed. A bucket of one token allows no burst.
    A retry inside get_raw needs no turn of its own: its backoff waits at least a second
    (shared/http.py, wait_exponential(min=1)) and more when the server sends Retry-After.
    """
    await get_limiter(
        f"{constants.SOURCE}:{httpx.URL(url).host}",
        rate=constants.RATE_LIMIT_PER_SECOND,
        capacity=constants.RATE_LIMIT_CAPACITY,
    ).acquire()


async def _get(system: System, url: str, label: str) -> httpx.Response:
    """GET through the shared client, following the redirects Calgary answers with.

    data.calgary.ca/download/<id>/... answers 302 to its file endpoint, which
    answers 303 to a signed storage URL (checked 2026-11-29). The shared
    get_raw does not follow redirects, so each hop is its own get_raw call, and
    each hop is checked against the system's hosts before it is requested.
    """
    for _ in range(constants.MAX_REDIRECTS + 1):
        await _pace(url)
        try:
            return await get_raw(url, timeout=60.0, max_bytes=MAX_FILE_BYTES)
        except httpx.HTTPStatusError as exc:
            location = exc.response.headers.get("location")
            if not (exc.response.is_redirect and location):
                raise
            url = _redirect_target(system, url, location, label)
    raise _FeedFailure(
        UpstreamError,
        f"{label} redirected more than {constants.MAX_REDIRECTS} times.",
        f"{label} a redirigé plus de {constants.MAX_REDIRECTS} fois.",
    )


class _Unreadable(Exception):
    """A body that did not parse; fetch() reads once more before raising `failure`."""

    def __init__(self, failure: Exception) -> None:
        super().__init__(str(failure))
        self.failure = failure


async def _fetch_one(system: System, url: str, label: str, ttl: int) -> tuple[Any, bool]:
    async def fetch() -> Any:
        # A feed is now and then caught empty or half-written. Grand River's alerts feed
        # answered HTTP 200 with an empty body, and Calgary's trip updates (a file behind
        # a signed S3 link) a partial one, 69,632 or 98,304 bytes (whole 4 KB blocks, with
        # a matching Content-Length) where the file is 143,689, for several seconds at a
        # time (live, 2026-11-30). The feed is read again after each pause; one still
        # empty or partial after the last is the feed being down.
        pauses = constants.BAD_FEED_RETRY_PAUSES
        for attempt in range(len(pauses) + 1):
            last = attempt == len(pauses)
            try:
                message = await read()
            except _Unreadable as bad:
                if last:
                    raise bad.failure from None
            else:
                if message.header.timestamp or last:
                    return _checked(message)
            await asyncio.sleep(pauses[attempt])
        raise AssertionError("unreachable")

    async def read() -> Any:
        try:
            response = await _get(system, url, label)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise _FeedFailure(
                UpstreamError,
                f"{label} returned HTTP {status}.",
                f"{label} a renvoyé le code HTTP {status}.",
            ) from None
        except httpx.HTTPError:
            raise _FeedFailure(
                UpstreamUnavailable,
                f"{label} did not respond in time.",
                f"{label} n'a pas répondu à temps.",
            ) from None
        message = gtfs_realtime_pb2.FeedMessage()
        try:
            message.ParseFromString(response.content)
        except (DecodeError, ValueError):
            # A web page served with HTTP 200 (Kingston's maintenance page) or a body
            # cut off mid-download is the feed being down, not a different API. The
            # default (upb) backend raises DecodeError; the pure-Python backend raises
            # UnicodeDecodeError, a ValueError, for invalid text (checked 2026-11-29).
            raise _Unreadable(
                _FeedFailure(
                    UpstreamUnavailable,
                    f"{label} returned a body that is not a readable GTFS-RT feed (a web page "
                    "or a cut-off download, not Protocol Buffers). Try again shortly.",
                    f"{label} a renvoyé un contenu qui n'est pas un flux GTFS-RT lisible (une "
                    "page web ou un téléchargement interrompu, pas du Protocol Buffers). "
                    "Réessayez sous peu.",
                )
            ) from None
        return message

    def _checked(message: Any) -> Any:
        # An empty body parses into a feed with no entities and header timestamp 0,
        # which would read (and be cached) as "no vehicles / predictions / alerts".
        # Every live feed of 2026-11-29 carried its timestamp, the empty alert feeds
        # of Grand River included (15 bytes: a header and nothing else).
        if not message.header.timestamp:
            raise _FeedFailure(
                UpstreamUnavailable,
                f"{label} returned an empty or incomplete GTFS-RT feed (no header "
                "timestamp). Try again shortly.",
                f"{label} a renvoyé un flux GTFS-RT vide ou incomplet (sans horodatage "
                "d'en-tête). Réessayez sous peu.",
            )
        # Grand River's old URLs still answer HTTP 200 with a feed generated on
        # 2026-02-17: a well-formed feed can be months old.
        age = _now().timestamp() - message.header.timestamp
        if age > constants.STALE_REFUSE_SECONDS:
            generated = datetime.fromtimestamp(message.header.timestamp, tz=UTC)
            raise _FeedFailure(
                UpstreamUnavailable,
                f"{label} is frozen: the feed was last generated at {generated:%Y-%m-%d %H:%M} "
                "UTC. It is not served as current.",
                f"{label} est figé : le flux a été généré pour la dernière fois le "
                f"{generated:%Y-%m-%d à %H:%M} UTC. Il n'est pas servi comme courant.",
            )
        return message

    return await cached_fetch(label, ttl, fetch)


@dataclass
class _FeedRead:
    """One feed kind as read: its entities, and what the result's provenance needs."""

    entities: list[Any]
    # True when every feed that answered came from the cache.
    cached: bool
    # Header time of the oldest feed that answered.
    epoch: int
    # The first feed that answered.
    url: str
    # One note for each feed of this kind that did not answer.
    missing: list[str]


def _combined(read: _FeedRead, other: _FeedRead) -> _FeedRead:
    """The provenance of a result built from two feeds: as old, and as cached, as the weaker."""
    return _FeedRead(
        entities=read.entities,
        cached=read.cached and other.cached,
        epoch=min(read.epoch, other.epoch),
        url=read.url,
        missing=[*read.missing, *other.missing],
    )


def _part_name(system: System, index: int) -> str:
    return system.feed_parts[index] if index < len(system.feed_parts) else f"#{index + 1}"


def _missing_note(
    system: System,
    feed: str,
    index: int,
    failure: _FeedFailure | UpstreamError | UpstreamUnavailable,
    lang: str,
) -> str:
    part = _part_name(system, index)
    # The failure's own message names the feed and says why.
    detail = _failure_text(failure, lang).rstrip(".")
    return pick(
        lang,
        f"The {part} {feed} feed did not answer and is missing from this result: {detail}",
        f"Le flux {feed} {part} n'a pas répondu et est absent de ce résultat : {detail}",
    )


def _raise_all_failed(
    system: System,
    feed: str,
    failures: list[tuple[int, _FeedFailure | UpstreamError | UpstreamUnavailable]],
    lang: str,
) -> NoReturn:
    if len(failures) == 1:
        # One feed of its kind: its own error, as it was.
        failure = failures[0][1]
        if isinstance(failure, _FeedFailure):
            raise_localized(failure.error, failure.en, failure.fr, lang)
        raise failure
    # Several feeds and none answered: name each, so the error does not read as one feed's.
    kinds = [f.error if isinstance(f, _FeedFailure) else type(f) for _, f in failures]
    error = (
        UpstreamUnavailable
        if any(issubclass(k, UpstreamUnavailable) for k in kinds)
        else (UpstreamError)
    )
    en = f"None of the {len(failures)} {feed} feeds of {system.name} answered. " + " ".join(
        f"The {_part_name(system, i)} feed: {_failure_text(f, 'en').rstrip('.')}."
        for i, f in failures
    )
    fr = f"Aucun des {len(failures)} flux {feed} de {system.name} n'a répondu. " + " ".join(
        f"Flux {_part_name(system, i)} : {_failure_text(f, 'fr').rstrip('.')}." for i, f in failures
    )
    raise_localized(error, en, fr, lang)


async def _fetch_feed(system: System, feed: str, ttl: int, *, lang: str = "en") -> _FeedRead:
    """Entities of one feed kind. A feed kind split over several URLs (Grand River) is
    read whole or in part: it fails only when every URL fails, and names each one that did.
    """
    urls = system.feeds.get(feed)
    if not urls:
        raise_localized(
            InvalidInput,
            f"{system.name} publishes no {feed} feed. It publishes: {', '.join(system.feeds)}.",
            f"{system.name} ne publie pas de flux {feed}. Flux publiés : "
            f"{', '.join(system.feeds)}.",
            lang,
        )
    answered: list[tuple[str, Any, bool]] = []
    failures: list[tuple[int, _FeedFailure | UpstreamError | UpstreamUnavailable]] = []
    for index, url in enumerate(urls):
        label = f"{constants.SOURCE}:{system.key}:{feed}"
        if len(urls) > 1:
            label += f":{index + 1}"
        try:
            message, was_cached = await _fetch_one(system, url, label, ttl)
        except (_FeedFailure, UpstreamError, UpstreamUnavailable) as exc:
            failures.append((index, exc))
            continue
        answered.append((url, message, was_cached))
    if not answered:
        _raise_all_failed(system, feed, failures, lang)
    return _FeedRead(
        entities=[entity for _, message, _ in answered for entity in message.entity],
        cached=all(was_cached for _, _, was_cached in answered),
        epoch=min(message.header.timestamp for _, message, _ in answered),
        url=answered[0][0],
        missing=[_missing_note(system, feed, index, exc, lang) for index, exc in failures],
    )


def _local(value: int, zone: ZoneInfo) -> datetime | None:
    # Protobuf reports an unset uint64 as 0, not None.
    return datetime.fromtimestamp(value, tz=zone) if value else None


def _check_limit(limit: int, lang: str = "en") -> None:
    if not 1 <= limit <= constants.LIMIT_MAX:
        raise_localized(
            InvalidInput,
            f"limit must be between 1 and {constants.LIMIT_MAX}, got {limit}.",
            f"limit doit être compris entre 1 et {constants.LIMIT_MAX}; reçu {limit}.",
            lang,
        )


def route_key(route_id: str) -> str:
    """Comparable form of a route id: trimmed, upper case ("n1" matches "N1").

    Every agency here uses the public route number as it is ("N1", "301", "10B",
    "916", none zero-padded as of 2026-11-29), so the match is on the whole id:
    "6" does not match "60" or "106".
    """
    return route_id.strip().upper()


def _same_stop(feed_stop: str, wanted: str) -> bool:
    # Whole value, leading zeros kept: Kingston's "00353" and "S00353" are two ids.
    return feed_stop.strip().upper() == wanted.strip().upper()


def _cut_note(returned: int, total: int, unit: str, unit_fr: str, lang: str) -> str | None:
    if returned >= total:
        return None
    return pick(
        lang,
        f"Returned the first {returned:,} of {total:,} {unit}; raise limit (up to "
        f"{constants.LIMIT_MAX}) or filter for the rest.",
        f"Les {returned} premiers {unit_fr} sur {total} sont renvoyés ; augmentez limit "
        f"(jusqu'à {constants.LIMIT_MAX}) ou filtrez pour obtenir le reste.",
    )


def _stale_note(feed_epoch: int, lang: str) -> str | None:
    age = int(_now().timestamp() - feed_epoch)
    if age <= constants.STALE_NOTE_SECONDS:
        return None
    minutes = age // 60
    return pick(
        lang,
        f"The feed was generated {minutes} minutes ago: it may not show the current situation.",
        f"Le flux a été généré il y a {minutes} minutes : il peut ne pas refléter la "
        "situation actuelle.",
    )


def _provenance(system: System, read: _FeedRead, schema_name: str, lang: str, *notes: str | None):
    return make_provenance(
        source=f"{constants.SOURCE}:{system.key}",
        url=read.url,
        cached=read.cached,
        schema_name=schema_name,
        as_of=datetime.fromtimestamp(read.epoch, tz=UTC),
        freshness=pick(lang, _FRESHNESS, _FRESHNESS_FR),
        # A feed that did not answer comes first: it changes what every count means.
        limits=join_limits(
            *read.missing,
            *notes,
            _stale_note(read.epoch, lang),
            pick(lang, system.notes, system.notes_fr),
        ),
        licence=pick(lang, system.licence, system.licence_fr),
        # Each licence in constants.SYSTEMS grants commercial use in its own words.
        commercial_use="allowed",
        lang=lang,
    )


def _plain_text(text: str) -> str:
    """Feed text as plain text: CRLF folded, and Calgary's HTML markup removed."""
    text = text.replace("\r\n", "\n")
    if not _TAG.search(text):
        return text.strip()
    text = re.sub(r"(?i)<li[^>]*>", "- ", text)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</ul>|</ol>", "\n", text)
    text = html.unescape(_TAG.sub("", text))
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


def _translation(translated: Any, lang: str, source: str) -> tuple[str | None, str | None]:
    """(text, language tag): the call's language if the feed has it, else the first text."""
    found: list[tuple[str, str | None]] = []
    for t in translated.translation:
        # The default (upb) backend returns invalid UTF-8 in a proto2 string as bytes when
        # the field is read, where the pure-Python backend refuses the whole feed at parse
        # (checked 2026-11-29 on protobuf 7.36.2). The same input gets the same answer: a
        # feed whose text cannot be read is unavailable, not a TypeError further down.
        if isinstance(t.text, bytes):
            raise_localized(
                UpstreamUnavailable,
                f"{source} service alerts carry text that is not valid UTF-8, so the feed "
                "cannot be read. Try again shortly.",
                f"Les avis de {source} contiennent du texte qui n'est pas de l'UTF-8 valide ; "
                "le flux est illisible. Réessayez sous peu.",
                lang,
            )
        if t.text.strip():
            found.append((t.text, t.language or None))
    if not found:
        return None, None
    for text, language in found:
        if language and language.lower().startswith(lang):
            return text, language
    return found[0]


def _enum(enum: Any, message: Any, field: str) -> str | None:
    return enum.Name(getattr(message, field)) if message.HasField(field) else None


def list_systems(lang: str = "en") -> SystemList:
    """The agencies of this family, with their feeds, time zone and licence."""
    systems = [
        SystemInfo(
            system=s.key,
            name=s.name,
            city=s.city,
            province=s.province,
            timezone=s.timezone,
            feeds=list(s.feeds),
            source_page=s.source_page,
            licence_name=s.licence_name,
            licence_url=s.licence_url,
            notes=pick(lang, s.notes, s.notes_fr) or None,
        )
        for s in constants.SYSTEMS.values()
    ]
    return SystemList(
        total=len(systems),
        systems=systems,
        provenance=make_provenance(
            source=constants.SOURCE,
            # No single page lists these agencies; the URL is the first one's.
            url=systems[0].source_page,
            cached=False,
            schema_name="transit_rt.SystemList",
            freshness=pick(
                lang,
                "A fixed list; licences and feed addresses were read on 2026-11-29.",
                "Liste fixe ; les licences et les adresses des flux ont été lues le 2026-11-29.",
            ),
            limits=pick(
                lang,
                "Only agencies whose publisher links the real-time feed under a licence that "
                "permits reuse. Edmonton is in ets_*, BC Transit in bc_transit_*.",
                "Seulement les sociétés dont l'éditeur publie le flux en temps réel sous une "
                "licence qui en permet la réutilisation. Edmonton est dans ets_*, BC Transit "
                "dans bc_transit_*.",
            ),
            licence=pick(
                lang,
                "Each agency publishes under its own licence: see licence_name and licence_url "
                "of each system.",
                "Chaque société publie sous sa propre licence : voir licence_name et "
                "licence_url de chaque réseau.",
            ),
            commercial_use="varies",
            lang=lang,
        ),
    )


async def _trip_routes(system: System, lang: str) -> tuple[dict[str, str], _FeedRead]:
    read = await _fetch_feed(
        system, "trip_updates", constants.CACHE_TTL_REALTIME_SECONDS, lang=lang
    )
    routes = {
        e.trip_update.trip.trip_id: e.trip_update.trip.route_id
        for e in read.entities
        if e.HasField("trip_update") and e.trip_update.trip.route_id
    }
    return routes, read


async def get_vehicle_positions(
    system: str,
    route_id: str | None = None,
    *,
    limit: int = constants.LIMIT_DEFAULT,
    lang: str = "en",
) -> VehiclePositions:
    """Live positions of one agency's vehicles, optionally for one route."""
    _check_limit(limit, lang)
    agency = resolve_system(system, lang)
    zone = ZoneInfo(agency.timezone)
    read = await _fetch_feed(agency, "vehicles", constants.CACHE_TTL_REALTIME_SECONDS, lang=lang)
    trip_routes: dict[str, str] = {}
    routes_note = None
    # The routes come from another feed, so the result is only as fresh, and as cached,
    # as the older of the two.
    provenance_read = read
    if agency.routes_from_trip_updates:
        try:
            trip_routes, trips_read = await _trip_routes(agency, lang)
            provenance_read = _combined(read, trips_read)
        except (UpstreamError, UpstreamUnavailable):
            # Positions are still an answer without the route; a route filter is not.
            if route_id:
                raise
            routes_note = pick(
                lang,
                "The trip updates feed that gives each vehicle's route did not answer: "
                "route_id is empty.",
                "Le flux des trajets, qui donne la ligne de chaque véhicule, n'a pas répondu : "
                "route_id est vide.",
            )
    wanted = route_key(route_id) if route_id else None
    rt = gtfs_realtime_pb2
    vehicles: list[VehiclePosition] = []
    for entity in read.entities:
        if not entity.HasField("vehicle"):
            continue
        vehicle = entity.vehicle
        has_trip = vehicle.HasField("trip") and bool(vehicle.trip.trip_id or vehicle.trip.route_id)
        trip = vehicle.trip
        route = trip.route_id or trip_routes.get(trip.trip_id, "")
        if wanted and route_key(route) != wanted:
            continue
        position = vehicle.position if vehicle.HasField("position") else None
        # Kingston reports a bus with no GPS fix at latitude 0, longitude 0.
        if position and not position.latitude and not position.longitude:
            position = None
        vehicles.append(
            VehiclePosition(
                vehicle_id=vehicle.vehicle.id or None,
                vehicle_label=vehicle.vehicle.label or None,
                route_id=route or None,
                trip_id=trip.trip_id or None,
                # Unset means SCHEDULED in the GTFS-RT spec.
                trip_status=rt.TripDescriptor.ScheduleRelationship.Name(trip.schedule_relationship)
                if has_trip
                else None,
                direction_id=trip.direction_id if trip.HasField("direction_id") else None,
                start_date=trip.start_date or None,
                start_time=trip.start_time or None,
                latitude=position.latitude if position else None,
                longitude=position.longitude if position else None,
                bearing=position.bearing if position and position.HasField("bearing") else None,
                # GTFS-RT speed is metres per second.
                speed_kmh=round(position.speed * 3.6, 1)
                if position and position.HasField("speed")
                else None,
                stop_id=vehicle.stop_id or None,
                current_stop_sequence=vehicle.current_stop_sequence
                if vehicle.HasField("current_stop_sequence")
                else None,
                current_status=_enum(
                    rt.VehiclePosition.VehicleStopStatus, vehicle, "current_status"
                ),
                occupancy_status=_enum(
                    rt.VehiclePosition.OccupancyStatus, vehicle, "occupancy_status"
                ),
                congestion_level=_enum(
                    rt.VehiclePosition.CongestionLevel, vehicle, "congestion_level"
                ),
                timestamp=_local(vehicle.timestamp, zone),
            )
        )
    return VehiclePositions(
        system=agency.key,
        system_name=agency.name,
        timezone=agency.timezone,
        feed_timestamp=_local(read.epoch, zone),
        total_matches=len(vehicles),
        without_trip=sum(v.trip_id is None and v.route_id is None for v in vehicles),
        vehicles=vehicles[:limit],
        provenance=_provenance(
            agency,
            provenance_read,
            "transit_rt.VehiclePositions",
            lang,
            _cut_note(min(limit, len(vehicles)), len(vehicles), "vehicles", "véhicules", lang),
            routes_note,
        ),
    )


def _trip_identity(trip: Any) -> tuple[str, str, str]:
    """(trip id, start date, start time) of a trip descriptor.

    Halifax publishes a detoured trip as a `modified_trip`: the descriptor has
    no trip_id and no route_id, and the trip's id, date and start time sit in
    modified_trip (174 of 380 trips at 02:08 on 2026-11-29).
    """
    if not trip.trip_id and trip.HasField("modified_trip"):
        modified = trip.modified_trip
        return modified.affected_trip_id, modified.start_date, modified.start_time
    return trip.trip_id, trip.start_date, trip.start_time


def _prediction(
    update: Any, trip_status: str, stop_update: Any, zone: ZoneInfo
) -> StopTimePrediction:
    rt = gtfs_realtime_pb2
    trip = update.trip
    trip_id, start_date, start_time = _trip_identity(trip)
    # Prefer departure; the last stop of a trip only has arrival. A SKIPPED stop
    # has neither in Halifax: it is kept, with no time.
    if stop_update.HasField("departure") and stop_update.departure.time:
        event, times = "departure", stop_update.departure
    elif stop_update.HasField("arrival") and stop_update.arrival.time:
        event, times = "arrival", stop_update.arrival
    else:
        event, times = None, None
    delay: int | None = None
    delay_source: str | None = None
    scheduled = 0
    if times is not None:
        scheduled = times.scheduled_time if times.HasField("scheduled_time") else 0
        if times.HasField("delay"):
            delay, delay_source = times.delay, "feed"
        elif scheduled:
            # Halifax publishes scheduled_time in place of delay.
            delay, delay_source = times.time - scheduled, "scheduled_time"
    return StopTimePrediction(
        route_id=trip.route_id or None,
        trip_id=trip_id or None,
        vehicle_id=update.vehicle.id or None,
        trip_status=trip_status,
        start_date=start_date or None,
        start_time=start_time or None,
        stop_id=stop_update.stop_id or None,
        stop_sequence=stop_update.stop_sequence if stop_update.HasField("stop_sequence") else None,
        stop_status=rt.TripUpdate.StopTimeUpdate.ScheduleRelationship.Name(
            stop_update.schedule_relationship
        ),
        event=event,
        predicted_time=_local(times.time, zone) if times is not None else None,
        scheduled_time=_local(scheduled, zone),
        delay_seconds=delay,
        delay_source=delay_source,
        uncertainty_seconds=times.uncertainty
        if times is not None and times.HasField("uncertainty")
        else None,
    )


def _scheduled_start(date: str, time: str, zone: ZoneInfo) -> datetime | None:
    """A trip's scheduled start from its service date and GTFS time, or None if the feed gives none.

    GTFS times pass 24:00 for trips after midnight ("24:30:00" on 20261128 is 00:30 on the 29th).
    """
    try:
        day = datetime.strptime(date, "%Y%m%d").replace(tzinfo=zone)
        hours, minutes, seconds = (int(part) for part in time.split(":"))
    except ValueError:
        return None
    return day + timedelta(hours=hours, minutes=minutes, seconds=seconds)


def _trip_is_over(update: Any, zone: ZoneInfo, now: datetime) -> bool:
    """Whether a stop of this trip that has no predicted time is behind us.

    A SKIPPED stop, or any stop of a cancelled trip, has no time to compare with now,
    so its trip stands in. A trip with timed stops is over once the last of them has
    passed (while one is ahead, a skipped stop may be too). A trip with none, a
    cancelled one, is over UNTIMED_TRIP_SECONDS after its scheduled start; a feed that
    gives no start (Calgary's cancelled trips) leaves such a stop in, as it cannot tell.
    """
    last = max((s.departure.time or s.arrival.time for s in update.stop_time_update), default=0)
    if last:
        return last < now.timestamp()
    _, date, time = _trip_identity(update.trip)
    start = _scheduled_start(date, time, zone)
    return start is not None and start + timedelta(seconds=constants.UNTIMED_TRIP_SECONDS) < now


async def get_stop_predictions(
    system: str,
    stop_id: str | None = None,
    route_id: str | None = None,
    *,
    include_past: bool = False,
    include_cancelled: bool = True,
    limit: int = constants.LIMIT_DEFAULT,
    lang: str = "en",
) -> StopTimePredictions:
    """Predicted departure (or final arrival) times in local time, soonest first.

    Without include_past, times before the moment of the call are left out. The
    moment is this server's clock, not the feed's own timestamp: a feed generated
    half an hour ago still lists trips that have since left. A stop with no time
    (skipped, or on a cancelled trip) is judged by its trip: it is left out once the
    trip's last timed stop has passed, or, for a trip with no times, three hours after
    its scheduled start; a feed that gives no scheduled start keeps it.
    """
    _check_limit(limit, lang)
    if not stop_id and not route_id:
        raise_localized(
            InvalidInput,
            "Pass stop_id, route_id, or both: one feed holds thousands of stop updates.",
            "indiquez stop_id, route_id ou les deux ; un flux compte des milliers de passages.",
            lang,
        )
    agency = resolve_system(system, lang)
    zone = ZoneInfo(agency.timezone)
    read = await _fetch_feed(
        agency, "trip_updates", constants.CACHE_TTL_REALTIME_SECONDS, lang=lang
    )
    wanted = route_key(route_id) if route_id else None
    rt = gtfs_realtime_pb2
    # Trips keep the stops they already served, so "next bus" drops what has passed. Passed
    # means before now: the feed's own timestamp would keep, as upcoming, every trip that
    # left since the feed was generated (a cached or stale feed).
    now = _now()
    clock = f"{now.astimezone(zone):%Y-%m-%d %H:%M %Z}"
    predictions: list[StopTimePrediction] = []
    untimed_past = 0
    without_route = 0
    for entity in read.entities:
        if not entity.HasField("trip_update"):
            continue
        update = entity.trip_update
        trip = update.trip
        without_route += not trip.route_id
        if wanted and route_key(trip.route_id) != wanted:
            continue
        if trip.schedule_relationship == _CANCELED and not include_cancelled:
            continue
        trip_status = rt.TripDescriptor.ScheduleRelationship.Name(trip.schedule_relationship)
        matched = [
            _prediction(update, trip_status, stop_update, zone)
            for stop_update in update.stop_time_update
            if not stop_id or _same_stop(stop_update.stop_id, stop_id)
        ]
        if (
            not include_past
            and any(p.predicted_time is None for p in matched)
            and _trip_is_over(update, zone, now)
        ):
            timed = [p for p in matched if p.predicted_time is not None]
            untimed_past += len(matched) - len(timed)
            matched = timed
        predictions.extend(matched)
    past_note = None
    if not include_past:
        upcoming = [p for p in predictions if p.predicted_time is None or p.predicted_time >= now]
        if len(upcoming) < len(predictions):
            past_note = pick(
                lang,
                f"{len(predictions) - len(upcoming)} stop times before {clock} are left out: "
                "that is the time of this call by this server's clock, not the feed's own "
                "timestamp. Pass include_past=true to see them.",
                f"{len(predictions) - len(upcoming)} heures de passage antérieures à {clock} "
                "sont omises : c'est l'heure de cet appel selon l'horloge du serveur, et non "
                "l'horodatage du flux. Passez include_past=true pour les voir.",
            )
        predictions = upcoming
    untimed_note = None
    if untimed_past:
        hours = constants.UNTIMED_TRIP_SECONDS // 3600
        untimed_note = pick(
            lang,
            f"{untimed_past} stops with no time (skipped, or on cancelled trips) are left out "
            f"because their trips are over at {clock}: the trip's last timed stop has passed "
            f"or, for a trip with no times, {hours} hours have passed since its scheduled "
            "start. Pass include_past=true to see them.",
            f"{untimed_past} arrêts sans heure (ignorés, ou sur des trajets annulés) sont "
            f"omis, car leurs trajets sont terminés à {clock} : le dernier arrêt avec heure du "
            f"trajet est passé ou, à défaut, {hours} heures se sont écoulées depuis son "
            "départ prévu. Passez include_past=true pour les voir.",
        )
    far_future = datetime.max.replace(tzinfo=UTC)
    predictions.sort(key=lambda p: p.predicted_time or far_future)
    route_note = None
    if wanted and without_route:
        # Halifax's detoured trips and Calgary's cancelled ones carry no route id.
        route_note = pick(
            lang,
            f"{without_route} trips of this feed carry no route id (detoured or cancelled "
            "trips) and are not matched by route_id; search by stop_id to see them.",
            f"{without_route} trajets de ce flux n'ont pas d'identifiant de ligne (trajets "
            "déviés ou annulés) et ne sont pas trouvés par route_id ; cherchez par stop_id "
            "pour les voir.",
        )
    empty_note = None
    if not predictions:
        asked = " / ".join(filter(None, [stop_id and f"stop {stop_id}", route_id]))
        empty_note = pick(
            lang,
            f"Nothing matched {asked}: the id may not exist in this feed, or no trip is due. "
            "Ids are the agency's own, as in its GTFS schedule.",
            f"Aucun passage pour {asked} : l'identifiant n'existe peut-être pas dans ce flux, "
            "ou aucun trajet n'est prévu. Les identifiants sont ceux de la société, comme dans "
            "son horaire GTFS.",
        )
    return StopTimePredictions(
        system=agency.key,
        system_name=agency.name,
        timezone=agency.timezone,
        feed_timestamp=_local(read.epoch, zone),
        total_matches=len(predictions),
        cancelled_trips=len({p.trip_id for p in predictions if p.trip_status == "CANCELED"}),
        predictions=predictions[:limit],
        provenance=_provenance(
            agency,
            read,
            "transit_rt.StopTimePredictions",
            lang,
            past_note,
            untimed_note,
            _cut_note(
                min(limit, len(predictions)), len(predictions), "predictions", "passages", lang
            ),
            route_note,
            empty_note,
        ),
    )


def _alert(entity: Any, zone: ZoneInfo, lang: str, source: str) -> ServiceAlert:
    rt = gtfs_realtime_pb2
    alert = entity.alert
    header, header_language = _translation(alert.header_text, lang, source)
    description, language = _translation(alert.description_text, lang, source)
    effect = rt.Alert.Effect.Name(alert.effect)
    # Calgary leaves the effect field unset and writes it in the description's
    # markup: <div data-effect="STOP_MOVED"></div>.
    marked = _DATA_EFFECT.search(description or "")
    if not alert.HasField("effect") and marked and marked.group(1) in _EFFECTS:
        effect = marked.group(1)
    periods = [
        AlertPeriod(
            start=_local(p.start, zone),
            end=_local(p.end, zone) if p.end < constants.OPEN_END_EPOCH else None,
        )
        for p in alert.active_period
    ]
    starts = [p.start for p in periods if p.start]
    ends = [p.end for p in periods if p.end]
    open_start = not periods or len(starts) < len(periods)
    open_end = not periods or len(ends) < len(periods)
    return ServiceAlert(
        alert_id=entity.id,
        header=_plain_text(header) if header else None,
        description=_plain_text(description) if description else None,
        language=language or header_language,
        cause=rt.Alert.Cause.Name(alert.cause),
        effect=effect,
        severity=rt.Alert.SeverityLevel.Name(alert.severity_level),
        # A trip's alert names its route inside the trip.
        route_ids=sorted(
            {e.route_id or e.trip.route_id for e in alert.informed_entity} - {""},
        ),
        stop_ids=sorted({e.stop_id for e in alert.informed_entity if e.stop_id}),
        active_from=None if open_start else min(starts),
        active_until=None if open_end else max(ends),
        active_periods=periods,
    )


async def get_service_alerts(
    system: str,
    route_id: str | None = None,
    stop_id: str | None = None,
    *,
    limit: int = constants.LIMIT_DEFAULT,
    lang: str = "en",
) -> ServiceAlerts:
    """Current service alerts (detours, stop closures) of one agency."""
    _check_limit(limit, lang)
    agency = resolve_system(system, lang)
    zone = ZoneInfo(agency.timezone)
    read = await _fetch_feed(agency, "alerts", constants.CACHE_TTL_ALERTS_SECONDS, lang=lang)
    wanted = route_key(route_id) if route_id else None
    alerts: list[ServiceAlert] = []
    for entity in read.entities:
        if not entity.HasField("alert"):
            continue
        alert = _alert(entity, zone, lang, agency.name)
        # An alert that names no route, stop or trip is about the whole agency (a strike),
        # so it is about the route or stop asked for too.
        general = not any(
            e.route_id or e.stop_id or e.HasField("trip") for e in entity.alert.informed_entity
        )
        if wanted and not (general or any(route_key(r) == wanted for r in alert.route_ids)):
            continue
        if stop_id and not (general or any(_same_stop(s, stop_id) for s in alert.stop_ids)):
            continue
        alerts.append(alert)
    return ServiceAlerts(
        system=agency.key,
        system_name=agency.name,
        timezone=agency.timezone,
        feed_timestamp=_local(read.epoch, zone),
        total_matches=len(alerts),
        alerts=alerts[:limit],
        provenance=_provenance(
            agency,
            read,
            "transit_rt.ServiceAlerts",
            lang,
            _cut_note(min(limit, len(alerts)), len(alerts), "alerts", "avis", lang),
            pick(lang, "", f"Le texte des avis vient de {agency.name}, en anglais seulement.")
            or None,
        ),
    )
