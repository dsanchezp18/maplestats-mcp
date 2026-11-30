"""Tests for modules/earthquakes/client.py, shaped on the FDSN text format."""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest

from maplestats_mcp.modules.earthquakes import client
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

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


async def test_no_data_statuses_are_empty(httpx_mock):
    httpx_mock.add_response(status_code=204)
    assert (await client.search(start="2026-09-01", end="2026-09-02")).total_matches == 0
    httpx_mock.add_response(status_code=204)
    with pytest.raises(NotFound):
        await client.search(event_id="20260901.1000")


async def test_event_id_queries_by_minute_and_returns_that_minute(httpx_mock):
    httpx_mock.add_response(text=_TEXT)
    result = await client.search(event_id="20260910.0315", lang="fr")
    assert result.earthquakes[0].lookup_id == "20260910.0315"
    assert result.earthquakes[0].location == "Île de Vancouver, BC"
    query = parse_qs(urlparse(str(httpx_mock.get_request().url)).query)
    assert query["eventid"] == ["20260910.0315"]


async def test_event_id_with_another_filter_is_refused_not_ignored(httpx_mock):
    # The lookup is by minute only, so a filter next to it used to vanish silently.
    with pytest.raises(InvalidInput, match=r"cannot be combined with min_magnitude, bbox"):
        await client.search(event_id="20260910.0315", min_magnitude=5, bbox=(-130, 45, -120, 55))
    with pytest.raises(InvalidInput, match="ne peut pas être combiné avec start"):
        await client.search(event_id="20260910.0315", start="2026-09-01", lang="fr")
    assert httpx_mock.get_requests() == []
    # limit has a default of its own and is not a filter.
    httpx_mock.add_response(text=_TEXT)
    result = await client.search(event_id="20260910.0315", limit=5)
    assert result.earthquakes[0].lookup_id == "20260910.0315"


async def test_catalogue_id_is_refused_with_the_minute_form(httpx_mock):
    # Live 2026-10-08: ids like ca2026sykh are returned but rejected by `eventid`.
    with pytest.raises(InvalidInput, match=r"20260924\.1414"):
        await client.search(event_id="ca2026sykh")
    with pytest.raises(InvalidInput, match="minute UTC"):
        await client.search(event_id="ca2026sykh", lang="fr")
    assert httpx_mock.get_requests() == []


async def test_422_is_invalid_input(httpx_mock):
    httpx_mock.add_response(status_code=422, json={"errors": [{"msg": "bad"}]})
    with pytest.raises(InvalidInput):
        await client.search(start="2026-09-01", end="2026-09-02", min_magnitude=-99)


async def test_validation():
    with pytest.raises(InvalidInput):
        await client.search(start="2026-09-10", end="2026-09-01")
    with pytest.raises(InvalidInput):
        await client.search(latitude=49.0)
    with pytest.raises(InvalidInput):
        await client.search(bbox=(10, 50, -10, 40))
    with pytest.raises(InvalidInput):
        await client.search(event_id="nope1")
    with pytest.raises(InvalidInput):
        await client.search(start="2000-01-01", end="2026-01-01")


async def test_french_provenance_and_errors(httpx_mock):
    httpx_mock.add_response(text=_TEXT)
    result = await client.search(start="2026-09-01", end="2026-09-20", lang="fr")
    prov = result.provenance
    assert "mis en cache" in (prov.freshness or "") and "jours" in (prov.limits or "")
    assert "Licence du gouvernement ouvert – Canada" in (prov.licence or "")
    # French spacing: a no-break space before the colon.
    with pytest.raises(InvalidInput, match=r"^Entrée invalide\xa0: start .* postérieur"):
        await client.search(start="2026-09-10", end="2026-09-01", lang="fr")
    httpx_mock.add_response(status_code=204)
    with pytest.raises(NotFound, match="aucun événement"):
        await client.search(event_id="20260901.1000", lang="fr")


async def test_english_messages_are_unchanged(httpx_mock):
    with pytest.raises(InvalidInput, match=r"^start 2026-09-10 is after end 2026-09-01\.$"):
        await client.search(start="2026-09-10", end="2026-09-01")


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


async def test_404_is_reported_in_french(httpx_mock):
    httpx_mock.add_response(status_code=404)
    with pytest.raises(UpstreamError, match="a répondu HTTP 404"):
        await client.search(start="2026-09-01", end="2026-09-02", lang="fr")
