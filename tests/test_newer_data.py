"""The "newer data exist" note on date-range requests (shared/newer_data.py).

Agents chose date ranges from an out-of-date sense of today (a 2024 window
asked for in November 2026) and reported those values as current. Each
range tool now says when the series runs past the range asked for.
"""

from __future__ import annotations

from datetime import date

from maplestats_mcp.modules.ab_economic import client as ab_client
from maplestats_mcp.modules.ab_economic import constants as ab_constants
from maplestats_mcp.modules.boc import client as boc_client
from maplestats_mcp.modules.boc import constants as boc_constants
from maplestats_mcp.shared import newer_data
from maplestats_mcp.shared.newer_data import newer_data_note

_TODAY = date(2026, 11, 4)


def _fixed_today(monkeypatch) -> None:
    monkeypatch.setattr(newer_data, "today", lambda: _TODAY)
    monkeypatch.setattr(boc_client, "today", lambda: _TODAY)


def test_note_only_when_the_series_runs_past_the_range(monkeypatch):
    _fixed_today(monkeypatch)
    kwargs = {"latest_args": "latest_n"}
    assert (
        newer_data_note(requested_end=date(2026, 9, 30), latest=date(2026, 9, 1), **kwargs) is None
    )
    assert newer_data_note(requested_end=None, latest=date(2026, 9, 1), **kwargs) is None
    assert newer_data_note(requested_end=date(2024, 12, 31), latest=None, **kwargs) is None
    note = newer_data_note(
        requested_end=date(2024, 12, 31),
        latest=date(2026, 9, 1),
        released="2026-10-09",
        **kwargs,
    )
    assert note == (
        "Newer data exist: the series runs to 2026-09-01, released 2026-10-09, after the end "
        "of the range asked for (2024-12-31). Today is 2026-11-04; for the latest values pass "
        "latest_n instead of a date range."
    )


def _boc_rows(day: str) -> dict[str, object]:
    return {
        "seriesDetail": {"FXUSDCAD": {"label": "USD/CAD"}},
        "observations": [{"d": day, "FXUSDCAD": {"v": "1.39"}}],
    }


async def test_boc_range_before_the_newest_observation_says_so(httpx_mock, monkeypatch):
    _fixed_today(monkeypatch)
    base = f"{boc_constants.BASE_URL}observations/FXUSDCAD/json"
    httpx_mock.add_response(
        url=f"{base}?start_date=2024-01-01&end_date=2024-12-31", json=_boc_rows("2024-12-31")
    )
    httpx_mock.add_response(url=f"{base}?recent=1", json=_boc_rows("2026-11-03"))
    result = await boc_client.get_observations(
        ["FXUSDCAD"], start_date="2024-01-01", end_date="2024-12-31"
    )
    limits = result.provenance.limits or ""
    assert limits.startswith("Newer data exist: the series runs to 2026-11-03, after the end")
    assert "recent, recent_months or recent_years" in limits


async def test_boc_range_reaching_today_makes_no_extra_request(httpx_mock, monkeypatch):
    _fixed_today(monkeypatch)
    httpx_mock.add_response(
        url=f"{boc_constants.BASE_URL}observations/FXUSDCAD/json?start_date=2026-11-01&end_date=2026-11-04",
        json=_boc_rows("2026-11-03"),
    )
    result = await boc_client.get_observations(
        ["FXUSDCAD"], start_date="2026-11-01", end_date="2026-11-04"
    )
    assert result.provenance.limits is None
    assert len(httpx_mock.get_requests()) == 1


async def test_alberta_range_before_the_newest_row_says_so(httpx_mock, monkeypatch):
    _fixed_today(monkeypatch)
    httpx_mock.add_response(
        url=f"{ab_constants.BASE_URL}/api/chart-editor/data-tables",
        json=[{"tableName": "UnemploymentRates_14100287"}],
    )
    httpx_mock.add_response(
        json=[
            {"Date": f"{day}T00:00:00", "GeoName": "Alberta", "Value": value}
            for day, value in (("2024-12-01", 6.8), ("2026-08-01", 6.8), ("2026-09-01", 6.4))
        ]
    )
    result = await ab_client.get_data(
        "UnemploymentRates_14100287", {"GeoName": "Alberta"}, end_date="2024-12-31"
    )
    assert [r["Value"] for r in result.rows] == [6.8]
    limits = result.provenance.limits or ""
    assert limits.startswith("Newer data exist: the series runs to 2026-09-01, after the end")
    assert "limit with no end_date" in limits
