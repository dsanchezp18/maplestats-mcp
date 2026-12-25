"""The Pulse page when its data roll over a year, arrive late or are suppressed."""

from __future__ import annotations

import copy
from datetime import date, timedelta
from typing import Any

import pytest

from scripts import build_site as b

MARKETS = ("BD.CDN.2YR.DQ.YLD", "BD.CDN.10YR.DQ.YLD", "BD.CDN.LONG.DQ.YLD", "BD.CDN.RRB.DQ.YLD")
ALBERTA = 9


@pytest.fixture
def cases(monkeypatch) -> dict[str, Any]:
    original = b.load_case
    names = ("pulse", "pulse_provincial", "pulse_territorial")
    data = {name: copy.deepcopy(original(name)) for name in names}
    monkeypatch.setattr(b, "load_case", lambda name: data.get(name) or original(name))
    return data


def _series(case: dict[str, Any], key: int | str) -> dict[str, Any]:
    for call in case["calls"]:
        series = call["response"].get("series", [])
        if isinstance(series, dict):
            if key in series:
                return series[key]
        else:
            for s in series:
                if s["vector_id"] == key:
                    return s
    raise KeyError(key)


def _markets_through(case: dict[str, Any], last: dict[str, str]) -> None:
    """Weekday values from December 2024 to each series' last day; 3% at the end of 2025."""
    for name, end in last.items():
        day, stop, rows = date(2024, 12, 2), date.fromisoformat(end), []
        while day <= stop:
            if day.weekday() < 5:
                rows.append([day.isoformat(), 3.0 if day.year < 2026 else 3.25])
            day += timedelta(days=1)
        _series(case, name)["observations"] = rows


@pytest.mark.parametrize("fx_last", ["2026-12-31", "2027-01-04"])
def test_the_first_days_of_january_compare_with_one_named_close(cases, fx_last):
    # Yields come out a day after the exchange rate, so in early January the newest
    # yields are still last year's. The build used to stop there with an IndexError.
    _markets_through(cases["pulse"], {**dict.fromkeys(MARKETS, "2026-12-31"), "FXUSDCAD": fx_last})
    page = b.pulse_context("en")
    assert page["pq_since"] == "since 31 December 2025"
    assert "+25" in page["pq_long"]
    assert page["pulse_tiles"].count(" in 2026") == 3


def test_a_new_year_starts_from_the_last_close(cases):
    _markets_through(cases["pulse"], dict.fromkeys((*MARKETS, "FXUSDCAD"), "2027-01-05"))
    page = b.pulse_context("en")
    assert page["pq_since"] == "since 31 December 2026"
    assert page["pulse_tiles"].count(" in 2027") == 3


def test_the_capture_reaches_the_close_two_years_back():
    from scripts import capture_cases as c

    call = next(
        x
        for x in c.CASES["pulse"]
        if x["name"] == "boc_get_observations" and "FXUSDCAD" in x["arguments"]["series_names"]
    )
    assert call["arguments"]["start_date"] == f"{c.datetime.now(c.UTC).year - 2}-12-01"


def test_breakeven_uses_days_both_yields_have(cases):
    before = b.pulse_context("en")
    _series(cases["pulse"], "BD.CDN.LONG.DQ.YLD")["observations"].append(["2026-11-30", 9.0])
    assert b.pulse_context("en")["pq_breakeven"] == before["pq_breakeven"]


def test_a_suppressed_value_moves_every_province_to_the_common_month(cases):
    vector = b.PROVINCIAL_VECTORS["unemployment"][ALBERTA]
    observations = _series(cases["pulse_provincial"], vector)["observations"]
    before = b.pulse_provincial_context("en")["pp_periods"]
    newest = max(observations)[0]
    for row in observations:
        if row[0] == newest:
            row[1] = None
    after = b.pulse_provincial_context("en")["pp_periods"]
    month = b.month_name(newest[:10], "en")
    earlier = b.month_name(b._months_back(newest[:10], 1), "en")
    assert month in before
    assert earlier in after


def test_a_series_that_stopped_does_not_date_the_page_back(cases):
    vector = b.PROVINCIAL_VECTORS["cpi"][ALBERTA]
    series = _series(cases["pulse_provincial"], vector)
    series["observations"] = sorted(series["observations"])[:-8]
    with pytest.raises(SystemExit, match="cpi stops at"):
        b.pulse_provincial_context("en")


def test_releases_that_have_happened_are_not_announced(cases):
    for call in cases["pulse"]["calls"]:
        for entry in call["response"].get("entries", []):
            entry["release_date"] = "2020-01-02"
    page = b.pulse_context("en")
    assert "2020" not in page["pulse_upcoming"] + page["pulse_next"]
