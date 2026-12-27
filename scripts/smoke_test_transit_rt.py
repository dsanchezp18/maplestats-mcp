"""Live smoke test for the transit_rt family of GTFS-Realtime feeds.

Every system's feeds are read through the four tools' client functions; the
route and stop filters are checked against what the unfiltered feed holds.
A system with no vehicle out (late night) is not a failure; a bad, empty or
frozen feed raises.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime

from maplestats_mcp.modules.transit_rt import client, constants
from maplestats_mcp.shared.errors import InvalidInput


async def check_system(key: str) -> int:
    failures = 0
    system = constants.SYSTEMS[key]
    vehicles = await client.get_vehicle_positions(key, limit=1000)
    failures += vehicles.feed_timestamp is None
    in_service = [v for v in vehicles.vehicles if v.route_id]
    route = in_service[0].route_id if in_service else None
    line = f"OK: {key}: vehicles={vehicles.total_matches} without_trip={vehicles.without_trip}"
    if route:
        expected = sum(v.route_id == route for v in vehicles.vehicles)
        on_route = await client.get_vehicle_positions(key, route, limit=1000)
        failures += on_route.total_matches != expected
        failures += in_service[0].latitude is None
        predictions = await client.get_stop_predictions(key, route_id=route, limit=1000)
        line += f" route {route}: vehicles={on_route.total_matches}/{expected}"
        line += f" predictions={predictions.total_matches} cancelled={predictions.cancelled_trips}"
        stop = next((p.stop_id for p in predictions.predictions if p.stop_id), None)
        if stop:
            asked_at = datetime.now(UTC)
            at_stop = await client.get_stop_predictions(key, stop_id=stop, lang="fr")
            failures += at_stop.total_matches == 0
            # include_past=False cuts at the time of the call, by this machine's clock.
            failures += any(
                p.predicted_time is not None and p.predicted_time < asked_at
                for p in at_stop.predictions
            )
            failures += any(p.stop_id != stop for p in at_stop.predictions)
            failures += any(
                p.predicted_time is not None and p.predicted_time.utcoffset() is None
                for p in at_stop.predictions
            )
            failures += system.licence_url not in (at_stop.provenance.licence or "")
            line += f" stop {stop}: {at_stop.total_matches}"
    unknown = await client.get_stop_predictions(key, stop_id="NO-SUCH-STOP")
    failures += unknown.total_matches != 0 or "Nothing matched" not in (
        unknown.provenance.limits or ""
    )
    if "alerts" in system.feeds:
        alerts = await client.get_service_alerts(key, limit=1000)
        failures += alerts.feed_timestamp is None
        failures += any("<" in (a.description or "") for a in alerts.alerts)
        line += f" alerts={alerts.total_matches}"
        tagged = next((a.route_ids[0] for a in alerts.alerts if a.route_ids), None)
        if tagged:
            by_route = await client.get_service_alerts(key, route_id=tagged, limit=1000)
            expected = sum(tagged in a.route_ids for a in alerts.alerts)
            # An agency-wide alert (no route, no stop) is returned for every route too.
            matched = sum(tagged in a.route_ids for a in by_route.alerts)
            failures += matched != expected
            failures += any(a.route_ids and tagged not in a.route_ids for a in by_route.alerts)
            line += f" (route {tagged}: {matched}/{expected})"
    else:
        try:
            await client.get_service_alerts(key)
            failures += 1
        except InvalidInput:
            line += " alerts=none published"
    print(line if not failures else f"FAIL: {line}")
    return failures


async def main() -> int:
    listing = client.list_systems()
    failures = int(listing.total != len(constants.SYSTEMS))
    print(f"OK: {listing.total} systems: {', '.join(s.system for s in listing.systems)}")
    for key in constants.SYSTEMS:
        try:
            failures += await check_system(key)
        except ValueError as exc:
            failures += 1
            print(f"FAIL: {key}: {type(exc).__name__}: {exc}")
    try:
        await client.get_vehicle_positions("toronto", lang="fr")
        failures += 1
    except InvalidInput as exc:
        print(f"OK: unknown system refused: {str(exc)[:60]}")
    print("TRANSIT RT SMOKE TEST " + ("PASSED" if not failures else f"FAILED ({failures})"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
