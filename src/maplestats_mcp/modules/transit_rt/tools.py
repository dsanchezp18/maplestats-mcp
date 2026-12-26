"""MCP tools for the transit_rt family of GTFS-Realtime feeds."""

from __future__ import annotations

from typing import Literal

from fastmcp.tools import tool

from maplestats_mcp.modules.transit_rt import client
from maplestats_mcp.modules.transit_rt.schemas import (
    ServiceAlerts,
    StopTimePredictions,
    SystemKey,
    SystemList,
    VehiclePositions,
)

Lang = Literal["en", "fr"]


@tool
async def transit_rt_list_systems(lang: Lang = "en") -> SystemList:
    """The transit agencies whose real-time GTFS feeds the transit_rt_ tools
    read: for each, the `system` key to pass, its time zone, which feeds
    it publishes (vehicles, trip_updates, alerts), the page and licence
    it publishes them under, and what its feeds leave out (no delay, no
    route on vehicles, no alerts feed).

    A fixed list, no request is made. Other real-time families: ets_
    and bc_transit_. Schedules, stops and routes: transit_.
    Use for: which agencies have live vehicle positions here, which key
    to pass as system, which licence covers a real-time feed.
    Keywords: transit agencies, real-time feeds, GTFS-RT, GTFS-Realtime,
    supported systems, system key, feed licence, time zone, coverage.
    Mots-clés : sociétés de transport, flux en temps réel, GTFS-RT,
    réseaux couverts, clé du réseau, licence du flux, fuseau horaire,
    couverture, transport en commun.
    """
    return client.list_systems(lang=lang)


@tool
async def transit_rt_get_vehicle_positions(
    system: SystemKey, route_id: str | None = None, limit: int = 50, lang: Lang = "en"
) -> VehiclePositions:
    """Live positions of the buses (and Waterloo's ION trains) of one
    transit agency: latitude/longitude, bearing, speed (km/h), route,
    trip, the stop being approached and occupancy, where the agency
    publishes them.

    system is calgary (Calgary Transit), grt (Grand River Transit:
    Kitchener, Waterloo, Cambridge), durham (Durham Region Transit:
    Oshawa, Whitby, Ajax, Pickering), halifax (Halifax Transit) or
    kingston (Kingston Transit, Ontario). route_id is the route number,
    whole (case ignored). total_matches counts every match before limit
    (1-1000); without_trip counts vehicles not in service (Kingston
    lists them all). Times are local to the agency. If one of Grand
    River's two feeds (bus, ION) does not answer, the other's vehicles
    come back and provenance.limits names the missing one. Edmonton is
    in ets_, Victoria and Kelowna in bc_transit_.
    Use for: where is my bus in Calgary, Halifax or Kingston, how many
    buses are on a route right now, live transit maps.
    Keywords: bus, real-time, GTFS-RT, vehicle positions, live location,
    where is my bus, occupancy, Calgary Transit, Grand River Transit,
    ION light rail, Durham Region Transit, Halifax Transit, Kingston
    Transit.
    Mots-clés : autobus, temps réel, GTFS-RT, position des véhicules,
    localisation en direct, où est mon autobus, achalandage, transport
    en commun, Calgary, Waterloo, Durham, Halifax, Kingston.
    """
    return await client.get_vehicle_positions(system, route_id, limit=limit, lang=lang)


@tool
async def transit_rt_get_stop_predictions(
    system: SystemKey,
    stop_id: str | None = None,
    route_id: str | None = None,
    include_past: bool = False,
    include_cancelled: bool = True,
    limit: int = 50,
    lang: Lang = "en",
) -> StopTimePredictions:
    """Real-time predicted departure times at a transit stop, in the
    agency's own time zone, soonest first, with delay in seconds
    (positive = late) where the agency publishes one, and cancelled
    trips and skipped stops flagged (trip_status CANCELED, stop_status
    SKIPPED: that bus will not come).

    system is calgary, grt (Waterloo Region), durham, halifax or
    kingston. Pass stop_id (the agency's own id, as in its GTFS
    schedule: "5664", Kingston "00353"), route_id (whole), or both.
    Calgary, Grand River and Durham give times only (delay_seconds is
    None); Halifax delays come from the feed's scheduled time, Kingston's
    from its delay field (delay_source). Stops already served are
    dropped unless include_past is true: served means before the moment
    of the call, by the server's clock, not the feed's own timestamp
    (the result says when that cut was); a skipped or cancelled stop with
    no time goes when its trip is over. If one of Grand River's two
    feeds does not answer, the other's predictions come back and
    provenance.limits names the missing one. limit is 1-1000.
    Use for: next bus at a stop, is my bus late or cancelled, how late a
    route is running in Calgary, Halifax or Kingston.
    Keywords: next bus, arrival times, departures, delays, cancelled
    trips, real-time, GTFS-RT, trip updates, bus stop, Calgary Transit,
    Grand River Transit, Halifax Transit, Kingston Transit.
    Mots-clés : prochain autobus, heures de passage, départs, retards,
    trajets annulés, temps réel, GTFS-RT, arrêt d'autobus, Calgary,
    Waterloo, Durham, Halifax, Kingston.
    """
    return await client.get_stop_predictions(
        system,
        stop_id,
        route_id,
        include_past=include_past,
        include_cancelled=include_cancelled,
        limit=limit,
        lang=lang,
    )


@tool
async def transit_rt_get_service_alerts(
    system: SystemKey,
    route_id: str | None = None,
    stop_id: str | None = None,
    limit: int = 50,
    lang: Lang = "en",
) -> ServiceAlerts:
    """Current service alerts of one transit agency: detours, stop
    closures and moved stops, with cause, effect, severity, affected
    routes and stops, and active periods in local time. Text is plain
    (markup removed) and English only; Calgary and Kingston alerts have
    no header, so read the description.

    system is calgary, grt (Waterloo Region), halifax or kingston;
    durham publishes no alerts feed. Optionally filter by route_id
    and/or stop_id (whole ids); alerts about the whole agency are kept.
    Without a filter, an empty list means the agency has no alert now.
    limit is 1-1000.
    Use for: is my route on detour, closed or moved stops, construction
    affecting buses in Calgary, Halifax or Kingston.
    Keywords: service alerts, detours, stop closures, disruptions,
    construction, bus, GTFS-RT, Calgary Transit, Grand River Transit,
    Halifax Transit, Kingston Transit.
    Mots-clés : avis de service, alertes, détours, déviations,
    fermetures d'arrêts, perturbations, travaux, autobus, transport en
    commun, Calgary, Waterloo, Halifax, Kingston.
    """
    return await client.get_service_alerts(system, route_id, stop_id, limit=limit, lang=lang)
