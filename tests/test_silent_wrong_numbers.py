"""Figures that used to come out wrong with nothing said (review of 2026-12-24)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from maplestats_mcp.modules.calc import compute
from maplestats_mcp.modules.calc.schemas import InputSeries
from maplestats_mcp.modules.statcan.pumf import tabulate
from maplestats_mcp.modules.statcan.wds import transforms
from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.transform import TransformRequest, aggregate, transform_series

QUARTERS = [(date(2025, m, 1), 3_000_000.0) for m in (1, 4, 7, 10)]
MONTHS = [(date(2025, m, 1), 6.5) for m in range(1, 13)]


def _days(first: date, count: int, step: int = 1) -> list[date]:
    return [first + timedelta(days=step * i) for i in range(count)]


@pytest.mark.parametrize(
    ("points", "ppy", "extra"),
    [
        (QUARTERS, 4, {"title": "Canada;Seasonally adjusted at annual rates;Chained dollars"}),
        (QUARTERS, 4, {"title": "Canada;Désaisonnalisées au taux annuel;Dollars enchaînés"}),
        (MONTHS, 12, {"rate_unit": True, "units": "Percent"}),
        (MONTHS, 12, {"units": "2002=100"}),
    ],
)
def test_a_sum_that_means_nothing_is_refused(points, ppy, extra):
    with pytest.raises(InvalidInput, match="aggregation='sum' would give a wrong figure"):
        transform_series(points, source_ppy=ppy, frequency="annual", aggregation="sum", **extra)
    averaged = transform_series(points, source_ppy=ppy, frequency="annual", **extra)
    assert averaged.points[-1].value == pytest.approx(points[0][1])


def test_a_flow_still_adds_up():
    result = transform_series(
        QUARTERS, source_ppy=4, frequency="annual", aggregation="sum", units="Dollars"
    )
    assert result.points[-1].value == 12_000_000


def test_calc_refuses_the_same_sum():
    info = InputSeries(
        source="statcan",
        id="v1",
        label="Canada;Seasonally adjusted at annual rates",
        citation="",
        url="",
        unit="Dollars",
        frequency="quarterly",
        periods_per_year=4,
    )
    loaded = compute.Loaded(info=info, points=list(QUARTERS))
    with pytest.raises(InvalidInput, match="at annual rates"):
        compute.periods(loaded, "annual", "sum", "en")
    assert compute.periods(loaded, "annual", "average", "en")[1] == {date(2025, 1, 1): 3_000_000}


def test_a_weekly_sum_with_missing_weeks_is_null_and_an_average_is_not():
    days = _days(date(2024, 1, 1), 53, 7)
    points = [(d, None if 10 <= i < 20 else 100.0) for i, d in enumerate(days)]
    assert aggregate(points, None, 1, "sum")[0] == [(date(2024, 1, 1), None)]
    assert aggregate(points, None, 1, "average")[0] == [(date(2024, 1, 1), 100.0)]


def test_a_long_hole_leaves_the_period_incomplete():
    business = [d for d in _days(date(2024, 1, 1), 366) if d.weekday() < 5]
    whole = [(d, 1.0) for d in business]
    assert aggregate(whole, None, 1, "average")[1] == set()
    holed = [(d, v) for d, v in whole if not date(2024, 2, 1) <= d <= date(2024, 11, 30)]
    levels, incomplete = aggregate(holed, None, 1, "average")
    assert levels == [(date(2024, 1, 1), None)]
    assert incomplete == {date(2024, 1, 1)}


def test_a_holiday_week_is_not_a_hole():
    points = [(d, 1.0) for d in _days(date(2024, 12, 1), 31) if not 24 <= d.day <= 28]
    assert aggregate(points, None, 12, "average")[0] == [(date(2024, 12, 1), 1.0)]


def test_an_index_base_the_daily_data_only_partly_cover_is_refused():
    points = [(d, 100.0 + i) for i, d in enumerate(_days(date(2025, 1, 1), 365))]
    whole = transform_series(points, source_ppy=None, transform="index", index_base="2025")
    assert whole.points[-1].value == pytest.approx(100 * 464 / 282)
    with pytest.raises(InvalidInput, match="no complete data"):
        transform_series(points[-60:], source_ppy=None, transform="index", index_base="2025")


async def test_a_rate_is_known_by_its_code_when_the_units_cannot_be_read(monkeypatch):
    async def unread(*_):
        return None, None

    monkeypatch.setattr(transforms, "unit_descriptions", unread)
    points: list[tuple[date, float | None]] = [(date(2024, 1, 1), 5.0), (date(2025, 1, 1), 7.0)]
    for code, value in ((239, 2.0), (249, 40.0)):
        result = await transforms.compute(
            points,
            source_ppy=1,
            uom_code=code,
            scalar_code=0,
            request=TransformRequest(transform="yoy_pct_change"),
            lang="en",
        )
        assert result.points[-1].value == pytest.approx(value)


@pytest.mark.parametrize(
    ("label", "reserve"),
    [
        ("Not available", True),
        ("Non disponible", True),
        ("Unknown", True),
        ("Not stated", True),
        ("Available for work", False),
        ("Total income", False),
    ],
)
def test_reserve_code_labels(label, reserve):
    assert bool(tabulate._RESERVE_LABEL.search(label)) is reserve
