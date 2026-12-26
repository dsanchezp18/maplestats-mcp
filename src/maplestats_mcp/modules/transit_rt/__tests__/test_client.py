"""Tests for transit_rt/client.py on fixtures cut from the live feeds of
2026-11-29 (a few entities each, stop lists shortened; see the module
docstring for the quirks they carry), and on small feeds built in the test
where a case needs exact times or a body no agency has served.
"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, get_args
from zoneinfo import ZoneInfo

import httpx
import pytest
from google.transit import gtfs_realtime_pb2

from maplestats_mcp.modules.transit_rt import client, constants
from maplestats_mcp.modules.transit_rt.schemas import SystemKey
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError, UpstreamUnavailable

FIXTURES = Path(__file__).parent / "fixtures"
# A few minutes after the captures (05:57 to 06:09 UTC).
NOW = datetime(2026, 11, 29, 6, 5, tzinfo=UTC)
# Where data.calgary.ca's file endpoint sends the client (303), read on 2026-11-29. Written
# out here, not read from constants, so a change to the allow-list shows up as a failure.
CALGARY_STORAGE = "sa-core-blob-storage-us-east-1-fedramp-prod.s3-fips.us-east-1.amazonaws.com"


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    cache_module._caches.clear()
    monkeypatch.setattr(client, "_now", lambda: NOW)
    yield


def _bytes(name: str) -> bytes:
    return (FIXTURES / f"{name}.pb").read_bytes()


def _url(system: str, feed: str, index: int = 0) -> str:
    return constants.SYSTEMS[system].feeds[feed][index]


def _mock(httpx_mock, system: str, feed: str, fixture: str | None = None, index: int = 0):
    httpx_mock.add_response(
        url=_url(system, feed, index), content=_bytes(fixture or f"{system}_{feed}")
    )


def _epoch(moment: datetime) -> int:
    return int(moment.timestamp())


def _feed(header: datetime) -> Any:
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = _epoch(header)
    return feed


def _add_trip(
    feed: Any,
    trip_id: str,
    route_id: str,
    *stops: tuple[str, datetime | None, datetime | None],
    start: tuple[str, str] | None = None,
    cancelled: bool = False,
) -> None:
    """Add a trip to a trip updates feed, from (stop id, predicted time, scheduled time).

    A stop with no predicted time is SKIPPED, as Halifax publishes it. `start` is the
    trip's (service date, GTFS start time).
    """
    entity = feed.entity.add()
    entity.id = trip_id
    trip = entity.trip_update.trip
    trip.trip_id = trip_id
    trip.route_id = route_id
    if start:
        trip.start_date, trip.start_time = start
    if cancelled:
        trip.schedule_relationship = gtfs_realtime_pb2.TripDescriptor.CANCELED
    for stop_id, predicted, scheduled in stops:
        update = entity.trip_update.stop_time_update.add()
        update.stop_id = stop_id
        if predicted is None:
            update.schedule_relationship = gtfs_realtime_pb2.TripUpdate.StopTimeUpdate.SKIPPED
            continue
        update.departure.time = _epoch(predicted)
        if scheduled is not None:
            update.departure.scheduled_time = _epoch(scheduled)


def _trip_updates(
    header: datetime,
    route_id: str,
    *stops: tuple[str, datetime | None, datetime | None],
) -> bytes:
    """A trip updates feed of one trip."""
    feed = _feed(header)
    _add_trip(feed, "t1", route_id, *stops)
    return feed.SerializeToString()


def _starts_at(moment: datetime, zone: str) -> tuple[str, str]:
    """(service date, GTFS start time) of a trip that starts at `moment`, in `zone`."""
    local = moment.astimezone(ZoneInfo(zone))
    return local.strftime("%Y%m%d"), local.strftime("%H:%M:%S")


def _record_turns(monkeypatch) -> list[str]:
    """Replace the rate limiter with one that notes whose turn each request takes."""
    turns: list[str] = []

    class Bucket:
        def __init__(self, key: str) -> None:
            self.key = key

        async def acquire(self) -> None:
            turns.append(self.key)

    def limiter(source: str, rate: float, capacity: float) -> Bucket:
        # data.calgary.ca asks for a crawl delay of one second: no burst.
        assert (rate, capacity) == (1.0, 1.0)
        return Bucket(source)

    monkeypatch.setattr(client, "get_limiter", limiter)
    return turns


# Configuration ---------------------------------------------------------------


def test_system_keys_match_the_literal():
    assert set(get_args(SystemKey)) == set(constants.SYSTEMS)
    for key, system in constants.SYSTEMS.items():
        assert system.key == key
        assert set(system.feeds) <= set(constants.FEED_KINDS)
        # The licence gate: no agency without a licence name, page and both texts.
        assert system.licence_name and system.licence_url.startswith("http")
        assert system.licence_url in system.licence and system.licence_url in system.licence_fr
        assert system.source_page.startswith("https://")
        for urls in system.feeds.values():
            # The first request of a call goes to the configured URL unchecked, so it must
            # be https and on one of the system's own hosts; redirects are checked.
            for url in urls:
                assert httpx.URL(url).scheme == "https" and httpx.URL(url).host in system.hosts
            if len(urls) > 1:
                assert len(system.feed_parts) == len(urls)


def test_list_systems_in_both_languages():
    listing = client.list_systems()
    assert listing.total == 5
    assert [s.system for s in listing.systems] == [
        "calgary",
        "grt",
        "durham",
        "halifax",
        "kingston",
    ]
    durham = next(s for s in listing.systems if s.system == "durham")
    assert durham.feeds == ["vehicles", "trip_updates"]
    assert durham.timezone == "America/Toronto"
    assert "Region of Durham Open Data Licence" in durham.licence_name
    assert listing.provenance.commercial_use == "varies"
    french = client.list_systems("fr")
    french_durham = next(s for s in french.systems if s.system == "durham")
    assert "Aucun flux d'avis" in (french_durham.notes or "")
    assert "propre licence" in (french.provenance.licence or "")


def test_route_key_matches_whole_ids_only():
    assert client.route_key(" n1 ") == "N1"
    assert client.route_key("10b") == client.route_key("10B")
    assert client.route_key("6") != client.route_key("60")
    assert client.route_key("6") != client.route_key("106")
    # No agency here zero-pads its route ids, so "06" is not "6".
    assert client.route_key("06") != client.route_key("6")


@pytest.fixture(autouse=True)
def _no_retry_pause(monkeypatch):
    monkeypatch.setattr(constants, "BAD_FEED_RETRY_PAUSES", (0.0, 0.0))


async def test_unknown_system_and_bad_limit():
    with pytest.raises(InvalidInput, match="calgary, grt, durham, halifax, kingston"):
        await client.get_vehicle_positions("toronto")
    with pytest.raises(InvalidInput, match="Réseau inconnu"):
        await client.get_service_alerts("york", lang="fr")
    with pytest.raises(InvalidInput):
        await client.get_vehicle_positions("halifax", limit=0)
    with pytest.raises(InvalidInput):
        await client.get_stop_predictions("calgary")


# Calgary ---------------------------------------------------------------------


async def test_calgary_follows_redirects_and_reads_routes_from_trip_updates(httpx_mock):
    # data.calgary.ca answers 302, then 303, before the signed storage URL (2026-11-29).
    start = _url("calgary", "vehicles")
    httpx_mock.add_response(
        url=start, status_code=302, headers={"location": "/api/views/am7c-qe3u/files/abc"}
    )
    httpx_mock.add_response(
        url="https://data.calgary.ca/api/views/am7c-qe3u/files/abc",
        status_code=303,
        headers={"location": f"https://{CALGARY_STORAGE}/files/blob?sig=1"},
    )
    httpx_mock.add_response(
        url=f"https://{CALGARY_STORAGE}/files/blob?sig=1", content=_bytes("calgary_vehicles")
    )
    _mock(httpx_mock, "calgary", "trip_updates")
    result = await client.get_vehicle_positions("calgary")
    # The vehicle feed itself has no route at all: every one comes from the trip feed,
    # and a vehicle whose trip is not there keeps None.
    assert result.total_matches == 4 and result.without_trip == 0
    assert [v.route_id for v in result.vehicles].count("14") == 2
    assert [v.route_id for v in result.vehicles].count(None) == 1
    first = result.vehicles[0]
    assert first.trip_id and first.latitude and first.timestamp is None
    assert result.timezone == "America/Edmonton"
    assert result.feed_timestamp is not None and result.feed_timestamp.utcoffset() is not None
    assert result.feed_timestamp.isoformat() == "2026-11-28T23:57:46-06:00"
    assert "Open Government Licence - City of Calgary" in (result.provenance.licence or "")
    assert result.provenance.commercial_use == "allowed"
    assert result.provenance.source == "transit_rt:calgary"


async def test_calgary_positions_are_as_old_as_the_older_of_their_two_feeds(httpx_mock):
    # The vehicle feed is seven minutes old and fine; the trip feed that gives every
    # vehicle its route is 35 minutes old, and the result's age and note must say so.
    vehicles = gtfs_realtime_pb2.FeedMessage()
    vehicles.ParseFromString(_bytes("calgary_vehicles"))
    old = NOW - timedelta(minutes=35)
    trips = _feed(old)
    for entity in vehicles.entity:
        _add_trip(trips, entity.vehicle.trip.trip_id, "14")
    _mock(httpx_mock, "calgary", "vehicles")
    httpx_mock.add_response(url=_url("calgary", "trip_updates"), content=trips.SerializeToString())
    result = await client.get_vehicle_positions("calgary")
    assert {v.route_id for v in result.vehicles} == {"14"}
    assert result.provenance.as_of == old
    assert "generated 35 minutes ago" in (result.provenance.limits or "")
    # The positions' own feed time is still the vehicle feed's.
    assert result.feed_timestamp is not None
    assert result.feed_timestamp.isoformat() == "2026-11-28T23:57:46-06:00"


async def test_calgary_positions_are_cached_only_when_both_feeds_are(httpx_mock):
    _mock(httpx_mock, "calgary", "vehicles")
    _mock(httpx_mock, "calgary", "trip_updates")
    assert not (await client.get_vehicle_positions("calgary")).provenance.cached
    assert (await client.get_vehicle_positions("calgary")).provenance.cached
    # The trip feed leaves the cache and is fetched again; the vehicle feed is still held.
    cache_module.forget("transit_rt:calgary:trip_updates")
    _mock(httpx_mock, "calgary", "trip_updates")
    assert not (await client.get_vehicle_positions("calgary")).provenance.cached


async def test_calgary_route_filter_uses_the_trip_feed(httpx_mock):
    _mock(httpx_mock, "calgary", "vehicles")
    _mock(httpx_mock, "calgary", "trip_updates")
    result = await client.get_vehicle_positions("calgary", "14")
    assert result.total_matches == 2
    assert {v.route_id for v in result.vehicles} == {"14"}


async def test_calgary_positions_survive_a_trip_feed_outage_without_a_route_filter(httpx_mock):
    _mock(httpx_mock, "calgary", "vehicles")
    httpx_mock.add_response(url=_url("calgary", "trip_updates"), content=b"", is_reusable=True)
    result = await client.get_vehicle_positions("calgary")
    assert result.total_matches == 4 and all(v.route_id is None for v in result.vehicles)
    assert "route_id is empty" in (result.provenance.limits or "")
    with pytest.raises(UpstreamUnavailable):
        await client.get_vehicle_positions("calgary", "14")


async def test_redirect_away_from_https_is_refused(httpx_mock):
    httpx_mock.add_response(
        url=_url("calgary", "alerts"), status_code=302, headers={"location": "http://x.example/a"}
    )
    with pytest.raises(UpstreamError, match="redirected away from https"):
        await client.get_service_alerts("calgary")


@pytest.mark.parametrize(
    ("location", "named"),
    [
        pytest.param("https://evil.example/feed.pb", "evil.example", id="other host"),
        pytest.param("//evil.example/feed.pb", "evil.example", id="scheme-relative"),
        pytest.param(
            "https://data.calgary.ca@evil.example/feed.pb", "evil.example", id="userinfo trick"
        ),
        pytest.param(
            "https://data.calgary.ca:8443/feed.pb", "data.calgary.ca:8443", id="other port"
        ),
        pytest.param(
            f"https://{CALGARY_STORAGE}.evil.example/blob",
            f"{CALGARY_STORAGE}.evil.example",
            id="allowed host as a prefix",
        ),
    ],
)
async def test_redirect_to_a_host_outside_the_allow_list_is_refused(httpx_mock, location, named):
    httpx_mock.add_response(
        url=_url("calgary", "alerts"), status_code=302, headers={"location": location}
    )
    with pytest.raises(UpstreamError, match=f"redirected to {re.escape(named)}"):
        await client.get_service_alerts("calgary")
    # The refused address was never requested.
    assert len(httpx_mock.get_requests()) == 1


async def test_every_redirect_hop_is_checked_not_only_the_first(httpx_mock):
    httpx_mock.add_response(
        url=_url("calgary", "alerts"),
        status_code=302,
        headers={"location": "/api/views/jhgn-ynqj/files/abc"},
    )
    httpx_mock.add_response(
        url="https://data.calgary.ca/api/views/jhgn-ynqj/files/abc",
        status_code=303,
        headers={"location": "https://evil.example/blob"},
    )
    with pytest.raises(UpstreamError, match="a redirigé vers evil.example"):
        await client.get_service_alerts("calgary", lang="fr")
    assert len(httpx_mock.get_requests()) == 2


async def test_redirect_loop_is_refused(httpx_mock):
    start = _url("calgary", "alerts")
    httpx_mock.add_response(
        url=start, status_code=302, headers={"location": start}, is_reusable=True
    )
    with pytest.raises(
        UpstreamError, match=f"redirected more than {constants.MAX_REDIRECTS} times"
    ):
        await client.get_service_alerts("calgary")
    assert len(httpx_mock.get_requests()) == constants.MAX_REDIRECTS + 1


async def test_every_request_takes_a_turn_not_only_every_feed_read(httpx_mock, monkeypatch):
    # One Calgary feed read is three requests: two on data.calgary.ca, one on its storage.
    turns = _record_turns(monkeypatch)
    start = _url("calgary", "alerts")
    httpx_mock.add_response(
        url=start, status_code=302, headers={"location": "/api/views/jhgn-ynqj/files/abc"}
    )
    httpx_mock.add_response(
        url="https://data.calgary.ca/api/views/jhgn-ynqj/files/abc",
        status_code=303,
        headers={"location": f"https://{CALGARY_STORAGE}/files/blob?sig=1"},
    )
    httpx_mock.add_response(
        url=f"https://{CALGARY_STORAGE}/files/blob?sig=1", content=_bytes("calgary_alerts")
    )
    await client.get_service_alerts("calgary")
    assert turns == [
        "transit_rt:data.calgary.ca",
        "transit_rt:data.calgary.ca",
        f"transit_rt:{CALGARY_STORAGE}",
    ]
    # A call served from the cache makes no request and takes no turn.
    await client.get_service_alerts("calgary")
    assert len(turns) == 3


async def test_calgary_alerts_html_and_effect_from_markup(httpx_mock):
    _mock(httpx_mock, "calgary", "alerts")
    result = await client.get_service_alerts("calgary")
    assert result.total_matches == 2
    moved, detour = result.alerts
    # Empty header, effect field unset, HTML description.
    assert moved.header is None and moved.effect == "STOP_MOVED" and detour.effect == "DETOUR"
    assert moved.cause == "UNKNOWN_CAUSE"
    assert moved.description and "<" not in moved.description
    assert "data-effect" not in moved.description
    assert "\n- SB Spruce DR @ Bow TR S.W. (#5664)" in moved.description
    assert moved.route_ids == ["93"] and moved.stop_ids == ["5664"]
    assert moved.active_until is not None
    assert moved.active_until.isoformat() == "2026-11-30T15:00:00-06:00"


async def test_calgary_predictions_give_times_without_delay_and_routeless_cancellations(httpx_mock):
    _mock(httpx_mock, "calgary", "trip_updates")
    result = await client.get_stop_predictions("calgary", route_id="14", include_past=True)
    assert result.total_matches == 8  # two trips, four stops kept in the fixture
    assert all(p.delay_seconds is None and p.delay_source is None for p in result.predictions)
    times = [p.predicted_time for p in result.predictions]
    assert times == sorted(times, key=lambda t: t or datetime.max.replace(tzinfo=UTC))
    assert times[0] is not None and times[0].utcoffset() is not None
    # The cancelled trip has an empty route and no stops: it cannot match, and the result says so.
    assert result.cancelled_trips == 0
    assert "1 trips of this feed carry no route id" in (result.provenance.limits or "")
    assert "Predicted times only" in (result.provenance.limits or "")


# Halifax: scheduled_time in place of delay ------------------------------------


async def test_scheduled_time_gives_the_delay_in_seconds(httpx_mock):
    # Halifax's fixtures all run on time, so the sign of the difference is built here.
    due = NOW + timedelta(minutes=10)
    httpx_mock.add_response(
        url=_url("halifax", "trip_updates"),
        content=_trip_updates(
            NOW,
            "9A",
            ("8001", due + timedelta(seconds=90), due),
            ("8002", due - timedelta(seconds=30), due),
        ),
    )
    result = await client.get_stop_predictions("halifax", route_id="9a")
    by_stop = {p.stop_id: p for p in result.predictions}
    assert by_stop["8001"].delay_seconds == 90 and by_stop["8002"].delay_seconds == -30
    assert {p.delay_source for p in result.predictions} == {"scheduled_time"}
    assert by_stop["8001"].scheduled_time == due
    # Soonest first: the early stop comes before the late one.
    assert [p.stop_id for p in result.predictions] == ["8002", "8001"]


async def test_skipped_stops_have_no_time_sort_last_and_match_any_case(httpx_mock):
    httpx_mock.add_response(
        url=_url("halifax", "trip_updates"),
        content=_trip_updates(
            NOW,
            "9A",
            ("Z10", NOW + timedelta(minutes=10), None),
            ("Z20", None, None),
            ("Z30", NOW + timedelta(minutes=5), None),
        ),
    )
    result = await client.get_stop_predictions("halifax", route_id="9A")
    # A stop with no time is kept, and sorts after every stop with one.
    assert [p.stop_id for p in result.predictions] == ["Z30", "Z10", "Z20"]
    skipped = result.predictions[-1]
    assert skipped.stop_status == "SKIPPED" and skipped.predicted_time is None
    assert skipped.event is None
    by_stop = await client.get_stop_predictions("halifax", stop_id="z20")
    assert [p.stop_id for p in by_stop.predictions] == ["Z20"]


async def test_halifax_modified_and_cancelled_trips(httpx_mock):
    _mock(httpx_mock, "halifax", "trip_updates")
    by_stop = await client.get_stop_predictions("halifax", stop_id="6014")
    # A detoured trip is a modified_trip: no route, its id under affected_trip_id.
    [detoured] = [p for p in by_stop.predictions if p.route_id is None]
    assert detoured.route_id is None and detoured.trip_id == "4656150"
    assert detoured.start_time == "18:40:00" and detoured.start_date == "20261129"
    assert detoured.delay_seconds == 0 and detoured.delay_source == "scheduled_time"
    assert detoured.predicted_time is not None
    assert detoured.predicted_time.isoformat() == "2026-11-29T18:40:00-04:00"

    cancelled = await client.get_stop_predictions("halifax", route_id="ecs")
    assert cancelled.cancelled_trips == 1 and cancelled.total_matches == 3
    assert {p.stop_status for p in cancelled.predictions} == {"SKIPPED"}
    assert all(p.predicted_time is None and p.event is None for p in cancelled.predictions)
    assert "1 trips of this feed carry no route id" in (cancelled.provenance.limits or "")
    kept = await client.get_stop_predictions("halifax", route_id="ecs", include_cancelled=False)
    assert kept.total_matches == 0
    assert "Nothing matched ecs" in (kept.provenance.limits or "")


async def test_halifax_alerts_open_end_and_filters(httpx_mock):
    _mock(httpx_mock, "halifax", "alerts")
    result = await client.get_service_alerts("halifax")
    closure, dated = result.alerts
    # The feed ends an open alert on 3000-01-01.
    assert closure.active_until is None and closure.active_periods[0].end is None
    assert closure.active_from is not None
    assert dated.active_until is not None
    assert closure.header == "Stop Closure @ 8823" and closure.language == "en"
    assert closure.severity == "WARNING" and closure.cause == "CONSTRUCTION"
    by_route = await client.get_service_alerts("halifax", route_id="29")
    assert [a.alert_id for a in by_route.alerts] == [closure.alert_id]
    # "2" and "9" are other routes, "882" is another stop.
    assert (await client.get_service_alerts("halifax", route_id="2")).total_matches == sum(
        "2" in a.route_ids for a in result.alerts
    )
    assert (await client.get_service_alerts("halifax", stop_id="882")).total_matches == 0
    assert (await client.get_service_alerts("halifax", stop_id="8823")).total_matches >= 1


# Stops already served ----------------------------------------------------------


async def test_served_stops_are_dropped_against_the_clock_not_the_feed_time(
    httpx_mock, monkeypatch
):
    # Kingston's feed was generated at 05:58 UTC: one N1 trip is predicted at 06:40-06:42,
    # the next at 07:10-07:12. Asked at 06:55, the first trip has left, but a filter on the
    # feed's own time would still list it as upcoming.
    _mock(httpx_mock, "kingston", "trip_updates")
    later = datetime(2026, 11, 29, 6, 55, tzinfo=UTC)
    monkeypatch.setattr(client, "_now", lambda: later)
    everything = await client.get_stop_predictions("kingston", route_id="N1", include_past=True)
    upcoming = await client.get_stop_predictions("kingston", route_id="N1")
    assert everything.total_matches == 8 and upcoming.total_matches == 4
    assert all(
        p.predicted_time is not None and p.predicted_time >= later for p in upcoming.predictions
    )
    # The result still says when the feed was made, and names the clock the cut used.
    assert upcoming.feed_timestamp is not None
    assert upcoming.feed_timestamp.isoformat() == "2026-11-29T00:58:18-05:00"
    assert "4 stop times before 2026-11-29 01:55 EST" in (upcoming.provenance.limits or "")
    assert "server's clock" in (upcoming.provenance.limits or "")
    assert "stop times before" not in (everything.provenance.limits or "")


async def test_stops_with_no_time_go_when_their_trip_is_over(httpx_mock):
    zone = "America/Halifax"
    feed = _feed(NOW)
    minute = timedelta(minutes=1)
    # Cancelled four hours ago and 30 minutes ago: only the first is past the three hours
    # after its scheduled start that stand in for the end of a trip with no times.
    _add_trip(
        feed,
        "old",
        "9A",
        ("A1", None, None),
        ("A2", None, None),
        start=_starts_at(NOW - 240 * minute, zone),
        cancelled=True,
    )
    _add_trip(
        feed,
        "recent",
        "9A",
        ("B1", None, None),
        ("B2", None, None),
        start=_starts_at(NOW - 30 * minute, zone),
        cancelled=True,
    )
    # A running trip: the skipped stop C2 may be ahead while its stop C3 is.
    _add_trip(
        feed,
        "running",
        "9A",
        ("C1", NOW - 5 * minute, None),
        ("C2", None, None),
        ("C3", NOW + 10 * minute, None),
    )
    # A finished trip: every timed stop has passed, so its skipped stop D2 has too.
    _add_trip(
        feed,
        "finished",
        "9A",
        ("D1", NOW - 20 * minute, None),
        ("D2", None, None),
        ("D3", NOW - 10 * minute, None),
    )
    # No scheduled start (Calgary's cancelled trips): the feed gives nothing to judge by.
    _add_trip(feed, "unknown", "9A", ("E1", None, None), cancelled=True)
    httpx_mock.add_response(url=_url("halifax", "trip_updates"), content=feed.SerializeToString())
    result = await client.get_stop_predictions("halifax", route_id="9A")
    assert [p.stop_id for p in result.predictions] == ["C3", "B1", "B2", "C2", "E1"]
    limits = result.provenance.limits or ""
    assert "3 stop times before 2026-11-29 02:05 AST are left out" in limits
    assert "3 stops with no time (skipped, or on cancelled trips) are left out" in limits
    assert "3 hours have passed since its scheduled start" in limits
    french = await client.get_stop_predictions("halifax", route_id="9A", lang="fr")
    assert "3 arrêts sans heure (ignorés, ou sur des trajets annulés) sont omis" in (
        french.provenance.limits or ""
    )
    everything = await client.get_stop_predictions("halifax", route_id="9A", include_past=True)
    assert everything.total_matches == 11
    assert "stops with no time" not in (everything.provenance.limits or "")


def test_scheduled_start_reads_gtfs_times_past_midnight():
    zone = ZoneInfo("America/Toronto")
    after_midnight = client._scheduled_start("20261128", "24:30:00", zone)
    assert after_midnight == datetime(2026, 11, 29, 0, 30, tzinfo=zone)
    assert client._scheduled_start("", "", zone) is None
    assert client._scheduled_start("20261128", "late", zone) is None
    assert client._scheduled_start("20261128", "", zone) is None


async def test_a_stale_feed_does_not_show_departed_trips_as_upcoming(httpx_mock, monkeypatch):
    # Generated at 06:05, read at 06:35: the 06:07 and 06:25 stops are 28 and 10 minutes
    # gone. Their times are after the feed's own timestamp, which is what the old filter used.
    httpx_mock.add_response(
        url=_url("halifax", "trip_updates"),
        content=_trip_updates(
            NOW,
            "9A",
            ("S1", NOW + timedelta(minutes=2), None),
            ("S2", NOW + timedelta(minutes=20), None),
            ("S3", NOW + timedelta(minutes=40), None),
        ),
    )
    monkeypatch.setattr(client, "_now", lambda: NOW + timedelta(minutes=30))
    upcoming = await client.get_stop_predictions("halifax", route_id="9A")
    assert [p.stop_id for p in upcoming.predictions] == ["S3"]
    limits = upcoming.provenance.limits or ""
    assert "2 stop times before 2026-11-29 02:35 AST" in limits
    assert "not the feed's own timestamp" in limits
    french = await client.get_stop_predictions("halifax", route_id="9A", lang="fr")
    assert "2 heures de passage antérieures à 2026-11-29 02:35 AST" in (
        french.provenance.limits or ""
    )
    everything = await client.get_stop_predictions("halifax", route_id="9A", include_past=True)
    assert [p.stop_id for p in everything.predictions] == ["S1", "S2", "S3"]


# Grand River: two feeds per kind, a frozen feed, an empty alerts feed ----------


async def test_grt_merges_bus_and_rail_feeds(httpx_mock):
    _mock(httpx_mock, "grt", "vehicles", "grt_vehicles_1", 0)
    _mock(httpx_mock, "grt", "vehicles", "grt_vehicles_2", 1)
    result = await client.get_vehicle_positions("grt")
    assert result.total_matches == 2
    assert "301" in {v.route_id for v in result.vehicles}  # ION light rail
    assert result.provenance.url.endswith("/vehiclepositions/1")
    assert "Region of Waterloo Open Data Licence" in (result.provenance.licence or "")
    assert "did not answer" not in (result.provenance.limits or "")


async def test_grt_frozen_feed_is_unavailable_and_not_cached(httpx_mock):
    # The old URL's answer: a valid feed generated on 2026-02-17. With every feed frozen
    # there is nothing to return.
    _mock(httpx_mock, "grt", "vehicles", "grt_vehicles_frozen", 0)
    _mock(httpx_mock, "grt", "vehicles", "grt_vehicles_frozen", 1)
    with pytest.raises(UpstreamUnavailable, match="frozen.*2026-02-17"):
        await client.get_vehicle_positions("grt")
    _mock(httpx_mock, "grt", "vehicles", "grt_vehicles_1", 0)
    _mock(httpx_mock, "grt", "vehicles", "grt_vehicles_2", 1)
    assert (await client.get_vehicle_positions("grt")).total_matches == 2


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        pytest.param({"status_code": 403}, "returned HTTP 403", id="http error"),
        pytest.param({"content": b""}, "empty or incomplete", id="empty body"),
        pytest.param({"content": b"<html>Down</html>"}, "not a readable GTFS-RT feed", id="page"),
        pytest.param({"content": _bytes("grt_vehicles_frozen")}, "is frozen", id="frozen"),
    ],
)
@pytest.mark.parametrize(
    ("failing", "part"),
    [pytest.param(1, "ION", id="rail down"), pytest.param(0, "bus", id="bus down")],
)
async def test_grt_vehicles_survive_one_failed_feed(httpx_mock, answer, reason, failing, part):
    answering = 1 - failing
    httpx_mock.add_response(url=_url("grt", "vehicles", failing), **answer)
    if answer.get("content") in (b"", b"<html>Down</html>"):
        # An empty or unreadable answer is read twice more before the feed counts as down.
        httpx_mock.add_response(url=_url("grt", "vehicles", failing), **answer)
        httpx_mock.add_response(url=_url("grt", "vehicles", failing), **answer)
    _mock(httpx_mock, "grt", "vehicles", f"grt_vehicles_{answering + 1}", answering)
    result = await client.get_vehicle_positions("grt")
    # The feed that answered is returned, and the one that did not is named, with why.
    assert result.total_matches == 1
    limits = result.provenance.limits or ""
    assert f"The {part} vehicles feed did not answer and is missing from this result" in limits
    assert f"transit_rt:grt:vehicles:{failing + 1}" in limits and reason in limits
    assert result.provenance.url == _url("grt", "vehicles", answering)


async def test_grt_missing_feed_is_not_cached_and_the_next_call_is_whole(httpx_mock):
    httpx_mock.add_response(url=_url("grt", "vehicles", 1), status_code=403)
    _mock(httpx_mock, "grt", "vehicles", "grt_vehicles_1", 0)
    partial = await client.get_vehicle_positions("grt")
    assert partial.total_matches == 1 and "did not answer" in (partial.provenance.limits or "")
    _mock(httpx_mock, "grt", "vehicles", "grt_vehicles_2", 1)
    whole = await client.get_vehicle_positions("grt")
    assert whole.total_matches == 2 and "did not answer" not in (whole.provenance.limits or "")


async def test_grt_missing_feed_note_in_french(httpx_mock):
    httpx_mock.add_response(url=_url("grt", "vehicles", 1), status_code=403)
    _mock(httpx_mock, "grt", "vehicles", "grt_vehicles_1", 0)
    result = await client.get_vehicle_positions("grt", lang="fr")
    assert "Le flux vehicles ION n'a pas répondu et est absent de ce résultat" in (
        result.provenance.limits or ""
    )


async def test_grt_predictions_survive_one_failed_feed(httpx_mock):
    httpx_mock.add_response(url=_url("grt", "trip_updates", 0), status_code=403)
    _mock(httpx_mock, "grt", "trip_updates", "grt_trip_updates_2", 1)
    rail = await client.get_stop_predictions("grt", route_id="301", include_past=True)
    assert rail.total_matches == 4 and {p.route_id for p in rail.predictions} == {"301"}
    assert "The bus trip_updates feed did not answer" in (rail.provenance.limits or "")


async def test_grt_fails_only_when_every_feed_fails_and_names_both(httpx_mock):
    httpx_mock.add_response(url=_url("grt", "vehicles", 0), status_code=403)
    httpx_mock.add_response(url=_url("grt", "vehicles", 1), status_code=403)
    with pytest.raises(UpstreamError) as caught:
        await client.get_vehicle_positions("grt")
    message = str(caught.value)
    assert "None of the 2 vehicles feeds of Grand River Transit answered" in message
    assert "The bus feed: transit_rt:grt:vehicles:1 returned HTTP 403" in message
    assert "The ION feed: transit_rt:grt:vehicles:2 returned HTTP 403" in message


async def test_grt_failure_of_both_feeds_is_unavailable_if_either_is_and_in_french(httpx_mock):
    httpx_mock.add_response(url=_url("grt", "vehicles", 0), status_code=403)
    httpx_mock.add_response(url=_url("grt", "vehicles", 1), content=_bytes("grt_vehicles_frozen"))
    with pytest.raises(UpstreamUnavailable) as caught:
        await client.get_vehicle_positions("grt", lang="fr")
    message = str(caught.value)
    assert "Aucun des 2 flux vehicles de Grand River Transit n'a répondu" in message
    assert "bus" in message and "ION" in message
    assert "a renvoyé le code HTTP 403" in message and "est figé" in message


async def test_grt_empty_alerts_feed_is_an_answer(httpx_mock):
    # 15 bytes: a header with its timestamp and no entity.
    _mock(httpx_mock, "grt", "alerts")
    result = await client.get_service_alerts("grt", lang="fr")
    assert result.total_matches == 0 and result.feed_timestamp is not None
    assert "en anglais seulement" in (result.provenance.limits or "")
    assert (result.provenance.freshness or "").startswith("temps réel")
    assert "publiée en anglais seulement" in (result.provenance.licence or "")


async def test_grt_predictions_cover_both_feeds(httpx_mock):
    _mock(httpx_mock, "grt", "trip_updates", "grt_trip_updates_1", 0)
    _mock(httpx_mock, "grt", "trip_updates", "grt_trip_updates_2", 1)
    rail = await client.get_stop_predictions("grt", route_id="301", include_past=True)
    assert rail.total_matches == 4 and {p.route_id for p in rail.predictions} == {"301"}
    assert all(p.delay_seconds is None for p in rail.predictions)
    assert rail.predictions[0].vehicle_id is not None


# Durham: no alerts feed ------------------------------------------------------


async def test_durham_has_no_alerts_feed():
    with pytest.raises(InvalidInput, match="publishes no alerts feed"):
        await client.get_service_alerts("durham")
    with pytest.raises(InvalidInput, match="ne publie pas de flux alerts"):
        await client.get_service_alerts("durham", lang="fr")


async def test_durham_vehicles_and_long_trip_ids(httpx_mock):
    _mock(httpx_mock, "durham", "vehicles")
    result = await client.get_vehicle_positions("durham", limit=1)
    assert result.total_matches == 2 and len(result.vehicles) == 1
    assert "Returned the first 1 of 2 vehicles" in (result.provenance.limits or "")
    assert (result.vehicles[0].trip_id or "").endswith("Timetable_-_2026-10")
    assert result.vehicles[0].current_status == "IN_TRANSIT_TO"


# Kingston --------------------------------------------------------------------


async def test_kingston_vehicles_not_in_service_and_without_a_fix(httpx_mock):
    _mock(httpx_mock, "kingston", "vehicles")
    result = await client.get_vehicle_positions("kingston")
    running, parked, no_fix = result.vehicles
    assert result.total_matches == 3 and result.without_trip == 2
    assert running.route_id == "N1" and running.trip_status == "SCHEDULED"
    assert running.start_time == "24:53:00"
    assert parked.route_id is None and parked.trip_status is None and parked.latitude
    # Latitude 0, longitude 0 in the feed.
    assert no_fix.latitude is None and no_fix.longitude is None
    on_route = await client.get_vehicle_positions("kingston", "n1")
    assert on_route.total_matches == 1 and on_route.without_trip == 0


async def test_kingston_predictions_keep_leading_zeros_and_feed_delay(httpx_mock):
    _mock(httpx_mock, "kingston", "trip_updates")
    result = await client.get_stop_predictions("kingston", stop_id="S09074")
    assert result.total_matches >= 1
    first = result.predictions[0]
    assert first.stop_id == "S09074" and first.delay_source == "feed"
    assert first.delay_seconds == 0 and first.uncertainty_seconds is not None
    assert {p.trip_status for p in result.predictions} <= {"NEW", "SCHEDULED", "ADDED"}
    # The whole id matches in any case; "9074" and "09074" are not this stop.
    lower = await client.get_stop_predictions("kingston", stop_id="s09074")
    assert {p.stop_id for p in lower.predictions} == {"S09074"}
    for other in ("9074", "09074"):
        missed = await client.get_stop_predictions("kingston", stop_id=other)
        assert missed.total_matches == 0
        assert f"Nothing matched stop {other}" in (missed.provenance.limits or "")


async def test_kingston_alerts_without_header_or_language(httpx_mock):
    _mock(httpx_mock, "kingston", "alerts")
    result = await client.get_service_alerts("kingston")
    first, routeless = result.alerts
    assert first.header is None and first.language is None
    assert first.description and "\r" not in first.description
    assert "00353" in first.stop_ids or "00330" in first.stop_ids
    assert routeless.route_ids == []
    assert (await client.get_service_alerts("kingston", route_id="4")).total_matches == 1
    assert (await client.get_service_alerts("kingston", stop_id="330")).total_matches == 0


# Feed validation ---------------------------------------------------------------


async def test_empty_body_is_unavailable_and_not_cached(httpx_mock):
    # Empty three times: the re-reads do not hide a feed that stays down.
    httpx_mock.add_response(url=_url("halifax", "alerts"), content=b"")
    httpx_mock.add_response(url=_url("halifax", "alerts"), content=b"")
    httpx_mock.add_response(url=_url("halifax", "alerts"), content=b"")
    with pytest.raises(UpstreamUnavailable, match="empty or incomplete"):
        await client.get_service_alerts("halifax")
    _mock(httpx_mock, "halifax", "alerts")
    assert (await client.get_service_alerts("halifax")).total_matches == 2


async def test_one_empty_answer_is_read_again(httpx_mock):
    # Grand River's alerts feed answered 200 with an empty body during the live smoke of
    # 2026-11-30, then its real 15-byte header on the next read.
    httpx_mock.add_response(url=_url("grt", "alerts"), content=b"")
    _mock(httpx_mock, "grt", "alerts")
    result = await client.get_service_alerts("grt")
    assert result.total_matches == 0 and result.feed_timestamp is not None
    assert len(httpx_mock.get_requests(url=_url("grt", "alerts"))) == 2


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(
            b"<div>The requested service is temporarily unavailable.</div>", id="web page"
        ),
        pytest.param(
            _bytes("kingston_vehicles")[: len(_bytes("kingston_vehicles")) // 2], id="cut off"
        ),
        pytest.param(b"\xff\xff\xff\xff\xff\xff", id="not protobuf"),
    ],
)
async def test_undecodable_body_is_unavailable_and_not_cached(httpx_mock, body):
    # Three times: the re-reads do not hide a feed that stays unreadable.
    httpx_mock.add_response(url=_url("kingston", "vehicles"), content=body)
    httpx_mock.add_response(url=_url("kingston", "vehicles"), content=body)
    httpx_mock.add_response(url=_url("kingston", "vehicles"), content=body)
    with pytest.raises(UpstreamUnavailable, match="not a readable GTFS-RT feed"):
        await client.get_vehicle_positions("kingston")
    _mock(httpx_mock, "kingston", "vehicles")
    assert (await client.get_vehicle_positions("kingston")).total_matches == 3


async def test_one_unreadable_answer_is_read_again(httpx_mock):
    # Calgary's alerts file did not parse in two of three live smoke runs on 2026-11-30
    # and parsed on the next read.
    half = _bytes("kingston_vehicles")[: len(_bytes("kingston_vehicles")) // 2]
    httpx_mock.add_response(url=_url("kingston", "vehicles"), content=half)
    _mock(httpx_mock, "kingston", "vehicles")
    assert (await client.get_vehicle_positions("kingston")).total_matches == 3
    assert len(httpx_mock.get_requests(url=_url("kingston", "vehicles"))) == 2


async def test_undecodable_body_message_in_french(httpx_mock):
    httpx_mock.add_response(url=_url("kingston", "vehicles"), content=b"<html></html>")
    httpx_mock.add_response(url=_url("kingston", "vehicles"), content=b"<html></html>")
    httpx_mock.add_response(url=_url("kingston", "vehicles"), content=b"<html></html>")
    with pytest.raises(UpstreamUnavailable, match="n'est pas un flux GTFS-RT lisible"):
        await client.get_vehicle_positions("kingston", lang="fr")


async def test_text_error_of_the_pure_python_backend_is_unavailable(httpx_mock, monkeypatch):
    # With PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python, invalid UTF-8 in a text field
    # raises UnicodeDecodeError from ParseFromString, not DecodeError (checked 2026-11-29).
    class Refusing:
        def ParseFromString(self, _body: bytes) -> None:
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

    monkeypatch.setattr(client, "gtfs_realtime_pb2", SimpleNamespace(FeedMessage=Refusing))
    httpx_mock.add_response(url=_url("halifax", "vehicles"), content=b"anything")
    httpx_mock.add_response(url=_url("halifax", "vehicles"), content=b"anything")
    httpx_mock.add_response(url=_url("halifax", "vehicles"), content=b"anything")
    with pytest.raises(UpstreamUnavailable, match="not a readable GTFS-RT feed"):
        await client.get_vehicle_positions("halifax")


async def test_alert_text_that_is_not_utf8_is_unavailable(httpx_mock):
    # The default backend parses this feed and hands the text back as bytes, which used
    # to fail as a TypeError in the markup step; the pure-Python backend refuses it at parse.
    # Either way the feed is unavailable.
    feed = _feed(NOW)
    entity = feed.entity.add()
    entity.id = "a1"
    text = entity.alert.header_text.translation.add()
    text.text = "xx"
    text.language = "en"
    body = feed.SerializeToString().replace(b"xx", b"\xff\xfe")
    httpx_mock.add_response(url=_url("halifax", "alerts"), content=body)
    with pytest.raises(UpstreamUnavailable):
        await client.get_service_alerts("halifax")


@pytest.mark.parametrize("owner", ["en", "fr"])
async def test_waiters_get_a_failed_fetch_in_their_own_language(httpx_mock, owner):
    # Two calls that overlap share one fetch (shared/cache.py), and its exception goes to
    # both: the second caller must not be answered in the first one's language.
    async def slow_forbidden(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.05)
        return httpx.Response(403)

    httpx_mock.add_callback(slow_forbidden, url=_url("durham", "vehicles"))
    waiter = "fr" if owner == "en" else "en"
    first, second = await asyncio.gather(
        client.get_vehicle_positions("durham", lang=owner),
        client.get_vehicle_positions("durham", lang=waiter),
        return_exceptions=True,
    )
    assert len(httpx_mock.get_requests()) == 1  # the second call joined the first one's fetch
    by_language = {owner: first, waiter: second}
    assert isinstance(by_language["en"], UpstreamError)
    assert "returned HTTP 403" in str(by_language["en"])
    assert isinstance(by_language["fr"], UpstreamError)
    assert "a renvoyé le code HTTP 403" in str(by_language["fr"])


async def test_http_403_is_an_upstream_error_in_french(httpx_mock):
    httpx_mock.add_response(url=_url("durham", "vehicles"), status_code=403)
    with pytest.raises(UpstreamError, match="a renvoyé le code HTTP 403"):
        await client.get_vehicle_positions("durham", lang="fr")


async def test_old_feed_is_served_with_a_note(httpx_mock, monkeypatch):
    _mock(httpx_mock, "halifax", "vehicles")
    monkeypatch.setattr(client, "_now", lambda: datetime(2026, 11, 29, 6, 40, tzinfo=UTC))
    result = await client.get_vehicle_positions("halifax")
    assert result.total_matches == 1
    assert "generated 41 minutes ago" in (result.provenance.limits or "")


async def test_second_call_is_served_from_cache(httpx_mock):
    _mock(httpx_mock, "halifax", "vehicles")
    first = await client.get_vehicle_positions("halifax")
    second = await client.get_vehicle_positions("halifax", "3")
    assert not first.provenance.cached and second.provenance.cached
    assert second.vehicles[0].speed_kmh == 48.3


async def test_route_and_stop_filters_keep_alerts_about_the_whole_agency(httpx_mock):
    """A strike names only the agency; route_id="7" answered an empty list."""
    feed = _feed(NOW)
    for alert_id in ("strike", "trip", "r7", "r8", "one-trip"):
        entity = feed.entity.add()
        entity.id = alert_id
        entity.alert.header_text.translation.add().text = alert_id
    informed = [e.alert.informed_entity.add() for e in feed.entity]
    informed[0].agency_id = "CT"
    informed[1].trip.route_id = "7"
    informed[2].route_id = "7"
    informed[3].route_id = "8"
    informed[4].trip.trip_id = "t1"
    httpx_mock.add_response(url=_url("calgary", "alerts"), content=feed.SerializeToString())

    async def ids(**filters: Any) -> list[str]:
        result = await client.get_service_alerts("calgary", **filters)
        return [a.alert_id for a in result.alerts]

    assert await ids() == ["strike", "trip", "r7", "r8", "one-trip"]
    assert await ids(route_id="7") == ["strike", "trip", "r7"]
    assert await ids(stop_id="1234") == ["strike"]
