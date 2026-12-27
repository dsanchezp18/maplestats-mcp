"""Tests for modules/earthquakes/client.py, shaped on the FDSN text format."""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest

from maplestats_mcp.modules.earthquakes import client
from maplestats_mcp.shared.errors import UpstreamError

# Real shape, captured live 2026-09-24.
_TEXT = (
    "#EventID|Time|Latitude|Longitude|Depth/km|MagType|Magnitude|EventLocationName\n"
    "20260901.1000001|2026-09-01T10:00:00.500Z|49.3|-123.1|12|ML|2.4|"
    "10 km W of Vancouver, BC/10 km O de Vancouver, BC\n"
    "20260910.0315002|2026-09-10T03:15:00.000Z|48.9|-124.0|30.1|Mw'|3.1|"
    "Vancouver Island, BC/Île de Vancouver, BC\n"
)


async def test_search_parses_by_header_newest_first_and_sends_params(httpx_mock):
    httpx_mock.add_response(text=_TEXT)
    result = await client.search(
        start="2026-09-01",
        end="2026-09-20",
        min_magnitude=2,
        latitude=49.28,
        longitude=-123.12,
        radius_km=111.19,
        limit=1,
    )
    # Two events came back for limit=1 (limit + 1 is requested), so more match.
    assert result.total_matches is None and result.has_more and result.returned_count == 1
    quake = result.earthquakes[0]
    assert quake.event_id == "20260910.0315002"
    assert quake.time == datetime(2026, 9, 10, 3, 15, tzinfo=UTC)
    assert (quake.magnitude, quake.magnitude_type, quake.depth_km) == (3.1, "Mw'", 30.1)
    assert quake.location == "Vancouver Island, BC"
    query = parse_qs(urlparse(str(httpx_mock.get_request().url)).query)
    assert query["starttime"] == ["2026-09-01T00:00:00"]
    assert query["maxradius"] == ["1.0"]
    assert query["format"] == ["text"]
    assert query["limit"] == ["2"]


async def test_event_id_queries_by_minute_and_returns_that_minute(httpx_mock):
    httpx_mock.add_response(text=_TEXT)
    result = await client.search(event_id="20260910.0315", lang="fr")
    assert result.earthquakes[0].lookup_id == "20260910.0315"
    assert result.earthquakes[0].location == "Île de Vancouver, BC"
    query = parse_qs(urlparse(str(httpx_mock.get_request().url)).query)
    assert query["eventid"] == ["20260910.0315"]


async def test_404_is_an_upstream_fault_not_an_empty_result(httpx_mock):
    # FDSN answers 204 for "no event matches", so a 404 is a moved endpoint.
    # It used to read as "no earthquakes" and was cached for 5 minutes.
    httpx_mock.add_response(status_code=404)
    with pytest.raises(UpstreamError, match="HTTP 404.*endpoint may have moved"):
        await client.search(start="2026-09-01", end="2026-09-02")
    httpx_mock.add_response(text=_TEXT)
    result = await client.search(start="2026-09-01", end="2026-09-02")
    # The failed attempt was not cached as an empty answer.
    assert result.returned_count > 0
