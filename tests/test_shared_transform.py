"""shared/transform.py on hand-computed fixtures.

Each expected value below was worked out by hand from the fixture, not
produced by the code under test: monthly and quarterly levels, a gap in
the data (a missing row and a missing value), and the percentage rule.
"""

from __future__ import annotations

from datetime import date

import pytest

from maplestats_mcp.shared.errors import InvalidInput
from maplestats_mcp.shared.transform import (
    TransformRequest,
    adds_up,
    aggregate,
    extra_months,
    infer_periods_per_year,
    is_rate_series,
    is_rate_unit,
    parse_period,
    period_label,
    source_periods_needed,
    transform_series,
)


def _monthly(values: dict[str, float | None]) -> list[tuple[date, float | None]]:
    return [(date.fromisoformat(f"{month}-01"), value) for month, value in values.items()]


# 2024-02 has no row at all and 2024-08 has a row without a value.
MONTHLY = _monthly(
    {
        "2024-01": 100.0,
        "2024-03": 102.0,
        "2024-04": 103.0,
        "2024-05": 104.0,
        "2024-06": 105.0,
        "2024-07": 106.0,
        "2024-08": None,
        "2024-09": 108.0,
        "2024-10": 109.0,
        "2024-11": 110.0,
        "2024-12": 111.0,
        "2025-01": 110.0,
        "2025-02": 111.0,
        "2025-03": 112.2,
    }
)


def _values(result) -> dict[str, float | None]:
    return {p.period: p.value for p in result.points}


def test_yoy_uses_the_same_month_a_year_earlier_not_twelve_rows_back():
    result = transform_series(MONTHLY, source_ppy=12, transform="yoy_pct_change")
    values = _values(result)
    # 2025-01 against 2024-01: 100 * (110 / 100 - 1) = 10.
    assert values["2025-01"] == pytest.approx(10.0)
    # 2024-02 has no row: 2025-02 has no year-ago level. Counting 12 rows back
    # would have compared it with 2024-03 instead.
    assert values["2025-02"] is None
    # 2025-03 against 2024-03: 100 * (112.2 / 102 - 1) = 10.
    assert values["2025-03"] == pytest.approx(10.0)
    assert values["2024-12"] is None  # nothing a year before it
    assert result.formula == (
        "Computed by MapleStats: yoy_pct_change = 100 * (x_t / x_{t-12} - 1), t in months "
        "(the same period a year earlier, matched by date)"
    )
    assert result.unit == "percent"
    assert result.periods_per_year == 12 and result.source_periods_per_year == 12


def test_missing_values_propagate_as_none_never_zero():
    values = _values(transform_series(MONTHLY, source_ppy=12, transform="diff"))
    assert values["2024-07"] == pytest.approx(1.0)  # 106 - 105
    assert values["2024-08"] is None  # its own value is missing
    assert values["2024-09"] is None  # its previous month is missing
    assert values["2024-03"] is None  # the previous month (2024-02) has no row
    assert values["2024-10"] == pytest.approx(1.0)
    assert 0 not in [v for v in values.values() if v is None]


def test_pct_change_and_yoy_diff_by_hand():
    values = _values(transform_series(MONTHLY, source_ppy=12, transform="pct_change"))
    assert values["2025-03"] == pytest.approx(100 * (112.2 / 111 - 1))  # 1.081081...
    values = _values(transform_series(MONTHLY, source_ppy=12, transform="yoy_diff"))
    assert values["2025-03"] == pytest.approx(10.2)  # 112.2 - 102


QUARTERLY = [
    (date(2024, 1, 1), 100.0),
    (date(2024, 4, 1), 101.0),
    (date(2024, 7, 1), 102.01),
    (date(2024, 10, 1), None),
    (date(2025, 1, 1), 105.0),
]


def test_quarterly_annualized_and_yoy():
    values = _values(transform_series(QUARTERLY, source_ppy=4, transform="annualized_pct_change"))
    # (101 / 100)^4 = 1.04060401
    assert values["2024-Q2"] == pytest.approx(4.060401)
    assert values["2024-Q3"] == pytest.approx(4.060401)  # 102.01 / 101 = 1.01
    assert values["2024-Q4"] is None and values["2025-Q1"] is None
    values = _values(transform_series(QUARTERLY, source_ppy=4, transform="yoy_pct_change"))
    assert values["2025-Q1"] == pytest.approx(5.0)  # 105 / 100: four quarters back


def test_index_to_a_whole_year():
    points = _monthly({f"2020-{m:02d}": 90.0 + 2 * m for m in range(1, 13)})  # mean 103
    points.append((date(2021, 1, 1), 113.3))
    result = transform_series(points, source_ppy=12, transform="index", index_base="2020")
    values = _values(result)
    assert values["2021-01"] == pytest.approx(110.0)  # 100 * 113.3 / 103
    assert result.unit == "index, 2020=100"
    with pytest.raises(InvalidInput):  # 2019 is not in the data
        transform_series(points, source_ppy=12, transform="index", index_base="2019")
    with pytest.raises(InvalidInput):
        transform_series(points, source_ppy=12, transform="index")


def test_monthly_to_quarterly_needs_every_month():
    points = _monthly(
        {"2024-01": 1.0, "2024-02": 2.0, "2024-03": 3.0, "2024-04": 4.0, "2024-05": 5.0}
    )
    levels, incomplete = aggregate(points, 12, 4, "average")
    assert levels == [(date(2024, 1, 1), 2.0), (date(2024, 4, 1), None)]
    assert incomplete == {date(2024, 4, 1)}
    assert aggregate(points, 12, 4, "sum")[0][0] == (date(2024, 1, 1), 6.0)
    assert aggregate(points, 12, 4, "end_of_period")[0][0] == (date(2024, 1, 1), 3.0)
    # A missing value inside the quarter leaves it missing too.
    gap = _monthly({"2024-01": 1.0, "2024-02": None, "2024-03": 3.0})
    assert aggregate(gap, 12, 4, "average")[0] == [(date(2024, 1, 1), None)]
    result = transform_series(points, source_ppy=12, frequency="quarterly", transform="level")
    assert [p.level for p in result.points] == [2.0, None]
    assert "2024-Q2" in result.notes[0]
    with pytest.raises(InvalidInput):
        aggregate(points, 4, 12, "average")


def test_daily_to_monthly_drops_a_month_the_window_only_partly_covers():
    days = [(date(2026, 9, d), float(d)) for d in (1, 8, 15, 22, 29, 30)]
    days += [(date(2026, 10, d), 1.0) for d in (1, 2, 5)]
    levels, incomplete = aggregate(days, None, 12, "average")
    assert levels[0] == (date(2026, 9, 1), pytest.approx(17.5))  # (1+8+15+22+29+30)/6
    assert levels[1] == (date(2026, 10, 1), None)  # data stop on Oct 5
    assert incomplete == {date(2026, 10, 1)}


def test_percent_change_of_a_rate_is_a_point_change():
    rates = _monthly({"2026-07": 6.4, "2026-08": 6.4, "2026-09": 6.5})
    result = transform_series(
        rates, source_ppy=12, transform="pct_change", rate_unit=True, units="Percent"
    )
    assert result.requested_transform == "pct_change"
    assert result.transform == "diff"
    assert result.unit == "percentage points"
    assert _values(result)["2026-09"] == pytest.approx(0.1)
    assert "percentage points" in result.notes[0]
    yoy = transform_series(rates, source_ppy=12, transform="yoy_pct_change", rate_unit=True)
    assert yoy.transform == "yoy_diff"
    french = transform_series(
        rates, source_ppy=12, transform="pct_change", rate_unit=True, lang="fr"
    )
    assert french.unit == "points de pourcentage"
    assert french.formula.startswith("Calculé par MapleStats")


def test_daily_series_need_a_frequency_for_yoy():
    days = [(date(2026, 9, d), 1.0) for d in range(1, 10)]
    with pytest.raises(InvalidInput, match="frequency"):
        transform_series(days, source_ppy=None, transform="yoy_pct_change")
    # A daily diff is against the previous observation.
    values = _values(
        transform_series(
            [(date(2026, 9, 4), 1.0), (date(2026, 9, 8), 1.5)], source_ppy=None, transform="diff"
        )
    )
    assert values == {"2026-09-04": None, "2026-09-08": 0.5}


@pytest.mark.parametrize("transform", ["diff", "pct_change"])
def test_a_daily_change_of_no_observations_is_an_empty_series(transform):
    # A window with no observations used to leave one leading None against zero
    # levels, and the strict zip raised ValueError instead of returning no points.
    result = transform_series([], source_ppy=None, transform=transform)
    assert result.points == []


def test_window_and_latest_n():
    result = transform_series(
        MONTHLY,
        source_ppy=12,
        transform="diff",
        window_start=date(2024, 10, 15),
        window_end=date(2025, 1, 31),
    )
    assert [p.period for p in result.points] == ["2024-10", "2024-11", "2024-12", "2025-01"]
    latest = transform_series(MONTHLY, source_ppy=12, transform="diff", latest_n=2)
    assert [p.period for p in latest.points] == ["2025-02", "2025-03"]


def test_division_by_zero_is_missing():
    values = _values(
        transform_series(
            _monthly({"2024-01": 0.0, "2024-02": 5.0}), source_ppy=12, transform="pct_change"
        )
    )
    assert values["2024-02"] is None


@pytest.mark.parametrize("transform", ["pct_change", "annualized_pct_change"])
def test_percent_change_from_a_negative_level_is_missing(transform):
    # -100 to -50 is a rise; 100 * (-50 / -100 - 1) = -50 would show it as a fall,
    # and -50 to 50 would give -200.
    points = _monthly({"2024-01": -100.0, "2024-02": -50.0, "2024-03": 50.0, "2024-04": 60.0})
    result = transform_series(points, source_ppy=12, transform=transform)
    values = _values(result)
    assert values["2024-02"] is None and values["2024-03"] is None
    assert values["2024-04"] is not None  # from 50, a positive base
    assert sum("negative level" in note for note in result.notes) == 1
    assert any("transform='diff'" in note for note in result.notes)
    french = transform_series(points, source_ppy=12, transform=transform, lang="fr")
    assert any("niveau négatif" in note for note in french.notes)
    # The differences are unchanged: 50 and 100.
    diffs = _values(transform_series(points, source_ppy=12, transform="diff"))
    assert diffs["2024-02"] == pytest.approx(50.0) and diffs["2024-03"] == pytest.approx(100.0)


def test_yoy_percent_change_from_a_negative_level_is_missing():
    points = _monthly({"2024-01": -100.0, "2025-01": -50.0})
    result = transform_series(points, source_ppy=12, transform="yoy_pct_change")
    assert _values(result)["2025-01"] is None
    assert any("negative level" in note for note in result.notes)
    yoy_diff = transform_series(points, source_ppy=12, transform="yoy_diff")
    assert _values(yoy_diff)["2025-01"] == pytest.approx(50.0)
    assert not any("negative level" in note for note in yoy_diff.notes)


def test_negative_level_note_only_when_a_returned_value_was_nulled():
    # 10, 5, -3: the bases are positive, so -50 and -160 are returned and no note.
    falling = _monthly({"2024-01": 10.0, "2024-02": 5.0, "2024-03": -3.0})
    result = transform_series(falling, source_ppy=12, transform="pct_change")
    assert _values(result)["2024-03"] == pytest.approx(-160.0)
    assert not any("negative level" in note for note in result.notes)
    # A negative level only in the history fetched for the lag: no returned value is
    # nulled by it, so no note.
    history = _monthly({"2024-01": -5.0, "2024-02": 5.0, "2024-03": 6.0})
    latest = transform_series(history, source_ppy=12, transform="pct_change", latest_n=1)
    assert not any("negative level" in note for note in latest.notes)
    # The same for a zero level.
    zero = _monthly({"2024-01": 0.0, "2024-02": 5.0, "2024-03": 6.0})
    latest = transform_series(zero, source_ppy=12, transform="pct_change", latest_n=1)
    assert not any("level of 0" in note for note in latest.notes)
    assert any(
        "level of 0" in note
        for note in transform_series(zero, source_ppy=12, transform="pct_change").notes
    )
    # Smoothed: the null change inside the returned period's window counts.
    smoothed = transform_series(
        history, source_ppy=12, transform="pct_change", window=2, latest_n=1
    )
    assert _values(smoothed)["2024-03"] is None
    assert any("negative level" in note for note in smoothed.notes)


# Monthly data through 2026-10: 2025 is a whole year, 2026 is still running.
THROUGH_OCTOBER = [(date(2025 + i // 12, i % 12 + 1, 1), 100.0 + i) for i in range(22)]


def test_latest_n_counts_complete_aggregated_periods():
    result = transform_series(
        THROUGH_OCTOBER, source_ppy=12, frequency="annual", aggregation="average", latest_n=1
    )
    # The mean of 100..111, not a null 2026.
    assert [(p.period, p.value) for p in result.points] == [("2025", pytest.approx(105.5))]
    dropped = (
        "Not aggregated, the data end before the end of the period: 2026 (left out: the "
        "latest periods asked for count complete periods only)."
    )
    assert result.notes == [dropped]
    french = transform_series(
        THROUGH_OCTOBER, source_ppy=12, frequency="annual", latest_n=1, lang="fr"
    )
    assert any("2026 (laissée de côté" in note for note in french.notes)


def test_latest_n_keeps_a_period_a_gap_left_incomplete():
    # 2024-12 to 2026-10 without 2025-06: 2025 is incomplete because of the gap, not
    # because it is running. Only 2026 (the data end inside it) is left out.
    months = [(date(2024 + (11 + i) // 12, (11 + i) % 12 + 1, 1), 100.0 + i) for i in range(23)]
    months = [m for m in months if m[0] != date(2025, 6, 1)]
    result = transform_series(months, source_ppy=12, frequency="annual", latest_n=1)
    assert [(p.period, p.value) for p in result.points] == [("2025", None)]
    assert any("2025" in n and "left null" in n for n in result.notes)
    assert any("2026 (left out" in n for n in result.notes)
    # A series whose last year is cut by a gap but ends on December: nothing left out.
    ended = [m for m in months if m[0] < date(2026, 1, 1)]
    result = transform_series(ended, source_ppy=12, frequency="annual", latest_n=1)
    assert [(p.period, p.value) for p in result.points] == [("2025", None)]
    assert not any("left out" in n for n in result.notes)


def test_latest_n_over_daily_data_is_unchanged():
    # Daily data are fetched by observation count; their partial month stays, null.
    days = [(date(2026, 10, d), 1.0) for d in (1, 2, 5)]
    result = transform_series(days, source_ppy=None, frequency="monthly", latest_n=1)
    assert [(p.period, p.value) for p in result.points] == [("2026-10", None)]


def test_without_latest_n_the_running_period_is_still_returned_null():
    result = transform_series(THROUGH_OCTOBER, source_ppy=12, frequency="annual")
    assert [(p.period, p.value) for p in result.points] == [
        ("2025", pytest.approx(105.5)),
        ("2026", None),
    ]
    windowed = transform_series(
        THROUGH_OCTOBER,
        source_ppy=12,
        frequency="annual",
        window_start=date(2026, 1, 1),
        window_end=date(2026, 10, 1),
    )
    assert [(p.period, p.value) for p in windowed.points] == [("2026", None)]
    assert "2026" in windowed.notes[0] and "left null" in windowed.notes[0]


def test_history_needed():
    assert source_periods_needed(3, "yoy_pct_change", 12, 12) == 15
    assert source_periods_needed(3, "level", 12, 1) == 47  # 3 years + 11 months of slack
    assert source_periods_needed(4, "annualized_pct_change", 12, 4) == 17
    assert extra_months("yoy_pct_change", 12, aggregating=False) == 12
    assert extra_months("diff", 4, aggregating=True) == 6
    assert extra_months("level", None, aggregating=False) == 0


def test_periods_units_and_frequency():
    assert parse_period("2026-07") == (date(2026, 7, 1), 12)
    assert parse_period("2026-Q3") == (date(2026, 7, 1), 4)
    assert parse_period("2026-S2") == (date(2026, 7, 1), 2)
    assert parse_period("2026") == (date(2026, 1, 1), 1)
    assert parse_period("2026-07-15") == (date(2026, 7, 15), None)
    with pytest.raises(ValueError):
        parse_period("2026/07")
    assert period_label(date(2026, 7, 1), 4) == "2026-Q3"
    # getCodeSets uom descriptions and Valet units (checked live 2026-10-27).
    for unit in (
        "Percent",
        "Percentage",
        "Percentage of gross domestic product",
        "Rate",
        "Percentage point",
        "Basis points",
        "Pourcentage",
        "Average percentage",
    ):
        assert is_rate_unit(unit), unit
    for unit in (
        "2002=100",
        "Index (2002=100)",
        "Dollars",
        "Rate per 1,000 population",
        "Canadian dollars per US dollar",
        None,
        "",
    ):
        assert not is_rate_unit(unit), unit
    # StatCan gives the unit "Rate" to crime rates per 100,000 people too (35-10-0177).
    assert is_rate_unit("Rate", "Canada;Participation rate")
    assert not is_rate_unit("Rate", "Canada;Total, all violations;Rate per 100,000 population")
    assert not is_rate_unit("Taux", "Canada;Taux pour 100\u00a0000 habitants")
    assert not is_rate_series(None, 257, "Canada;Crude birth rate per 1,000 population")
    assert is_rate_series(None, 239, None)
    assert infer_periods_per_year([date(2026, m, 1) for m in range(1, 7)]) == 12
    assert infer_periods_per_year([date(2025, 1, 1), date(2025, 4, 1), date(2025, 7, 1)]) == 4
    assert infer_periods_per_year([date(2026, 9, d) for d in (1, 2, 3)]) is None


# Moving averages ---------------------------------------------------------------------


def test_monthly_moving_average_by_hand_with_a_gap():
    result = transform_series(MONTHLY, source_ppy=12, transform="moving_average", window=3)
    values = _values(result)
    # Each window needs its three months by date: 2024-02 has no row and
    # 2024-08 no value, so every window reaching either is None (not 0, not
    # a mean of the two months that are there).
    assert values["2024-01"] is None  # 2023-11 and 2023-12 were not fetched
    assert values["2024-03"] is None and values["2024-04"] is None
    assert values["2024-05"] == pytest.approx((102 + 103 + 104) / 3)  # 103
    assert values["2024-07"] == pytest.approx(105.0)
    assert values["2024-08"] is None and values["2024-09"] is None and values["2024-10"] is None
    assert values["2024-11"] == pytest.approx(109.0)  # (108 + 109 + 110) / 3
    assert values["2025-01"] == pytest.approx((110 + 111 + 110) / 3)  # 110.333...
    assert values["2025-03"] == pytest.approx((110 + 111 + 112.2) / 3)  # 111.0666...
    assert result.transform == "moving_average" and result.window == 3
    assert result.formula == (
        "Computed by MapleStats: moving_average_3 = mean(x_{t-2}, x_{t-1}, x_t), t in months "
        "(trailing, periods matched by date; null if any of them is missing)"
    )
    assert result.unit == "as published"
    assert any("Trailing moving average" in note for note in result.notes)


def test_quarterly_moving_average_by_hand():
    quarters = [
        (date(2023, 1, 1), 10.0),
        (date(2023, 4, 1), 12.0),
        (date(2023, 7, 1), 14.0),
        (date(2023, 10, 1), None),
        (date(2024, 1, 1), 20.0),
        (date(2024, 4, 1), 22.0),
        (date(2024, 7, 1), 24.0),
        (date(2024, 10, 1), 26.0),
    ]
    values = _values(transform_series(quarters, source_ppy=4, transform="moving_average", window=2))
    assert values == {
        "2023-Q1": None,
        "2023-Q2": pytest.approx(11.0),
        "2023-Q3": pytest.approx(13.0),
        "2023-Q4": None,
        "2024-Q1": None,
        "2024-Q2": pytest.approx(21.0),
        "2024-Q3": pytest.approx(23.0),
        "2024-Q4": pytest.approx(25.0),
    }
    four = transform_series(quarters, source_ppy=4, transform="moving_average", window=4)
    # Only 2024-Q4's four quarters are all there: (20 + 22 + 24 + 26) / 4.
    assert [p.value for p in four.points if p.value is not None] == [pytest.approx(23.0)]


# Annual unemployment rates (percent), 2018-2024.
ANNUAL_RATE = [
    (date(2018, 1, 1), 5.8),
    (date(2019, 1, 1), 5.7),
    (date(2020, 1, 1), 9.7),
    (date(2021, 1, 1), 7.5),
    (date(2022, 1, 1), 5.3),
    (date(2023, 1, 1), 5.4),
    (date(2024, 1, 1), 6.4),
]


def test_annual_moving_average_of_a_rate_stays_a_rate():
    result = transform_series(
        ANNUAL_RATE,
        source_ppy=1,
        transform="moving_average",
        window=3,
        rate_unit=True,
        units="Percent",
        window_start=date(2020, 1, 1),
    )
    assert _values(result) == {
        "2020": pytest.approx((5.8 + 5.7 + 9.7) / 3),  # 7.0667
        "2021": pytest.approx((5.7 + 9.7 + 7.5) / 3),  # 7.6333
        "2022": pytest.approx((9.7 + 7.5 + 5.3) / 3),  # 7.5
        "2023": pytest.approx((7.5 + 5.3 + 5.4) / 3),  # 6.0667
        "2024": pytest.approx((5.3 + 5.4 + 6.4) / 3),  # 5.7
    }
    # No percentage-point conversion: the average of a rate is a rate.
    assert result.transform == "moving_average" and result.unit == "Percent"
    assert "moving_average_3 = mean(x_{t-2}, x_{t-1}, x_t), t in years" in result.formula
    assert any("no percentage-point conversion" in note for note in result.notes)


def test_annual_gap_nulls_every_window_that_spans_it():
    gappy = [point for point in ANNUAL_RATE if point[0].year != 2021]
    values = _values(transform_series(gappy, source_ppy=1, transform="moving_average", window=3))
    assert values["2020"] == pytest.approx((5.8 + 5.7 + 9.7) / 3)
    assert values["2022"] is None and values["2023"] is None
    assert values["2024"] == pytest.approx((5.3 + 5.4 + 6.4) / 3)


def test_moving_average_after_annual_aggregation():
    monthly = (
        [(date(2022, m, 1), 10.0) for m in range(1, 13)]
        + [(date(2023, m, 1), 20.0 + (m % 2)) for m in range(1, 13)]  # average 20.5
        + [(date(2024, m, 1), 30.0) for m in range(1, 13)]
        + [(date(2025, m, 1), 40.0) for m in range(1, 12)]  # December not yet published
    )
    result = transform_series(
        monthly, source_ppy=12, transform="moving_average", window=2, frequency="annual"
    )
    assert _values(result) == {
        "2022": None,  # 2021 not fetched
        "2023": pytest.approx((10 + 20.5) / 2),
        "2024": pytest.approx((20.5 + 30) / 2),
        "2025": None,  # 2025 is incomplete, so no annual average to put in a window
    }
    assert "; x = average of the monthly values in each annual period" in result.formula


def test_long_window_formula_and_french():
    result = transform_series(
        MONTHLY, source_ppy=12, transform="moving_average", window=12, lang="fr"
    )
    assert result.formula.replace("\xa0", " ").startswith(
        "Calculé par MapleStats : moving_average_12 = mean(x_{t-11}, ..., x_{t-1}, x_t)"
    )
    assert all(p.value is None for p in result.points)  # no 12 consecutive months


@pytest.mark.parametrize(
    ("transform", "window", "match"),
    [
        ("moving_average", None, "needs window"),
        ("moving_average", 1, "from 2 to 120"),
        ("moving_average", 121, "from 2 to 120"),
        ("yoy_pct_change", 1, "from 2 to 120"),
        ("diff", 121, "from 2 to 120"),
        ("level", 3, "applies to transform='moving_average'"),
        ("index", 3, "does not apply to transform='index'"),
    ],
)
def test_window_is_checked(transform, window, match):
    with pytest.raises(InvalidInput, match=match):
        transform_series(MONTHLY, source_ppy=12, transform=transform, window=window)
    with pytest.raises(InvalidInput, match=match):
        TransformRequest(transform, window=window).check()


def test_daily_moving_average_needs_a_frequency():
    daily = [(date(2026, 9, d), 2.5) for d in range(1, 20)]
    with pytest.raises(InvalidInput, match="frequency"):
        transform_series(daily, source_ppy=None, transform="moving_average", window=5)


def test_history_needed_for_a_moving_average():
    # Three annual averages of a monthly series, each over 3 years: 2 more
    # years before the first, and 11 months for a year not yet complete.
    assert source_periods_needed(3, "moving_average", 12, 1, window=3) == (3 + 2) * 12 + 11
    assert source_periods_needed(4, "moving_average", 12, 12, window=3) == 6
    assert extra_months("moving_average", 1, aggregating=True, window=3) == 36
    assert extra_months("moving_average", 4, aggregating=False, window=4) == 9


# Smoothing a change: `window` with diff, pct_change, yoy_* or annualized_pct_change.

ANNUAL_CPI = [
    (date(2019, 1, 1), 136.0),
    (date(2020, 1, 1), 137.0),
    (date(2021, 1, 1), 141.6),
    (date(2022, 1, 1), 151.2),
    (date(2023, 1, 1), 157.1),
    (date(2024, 1, 1), 160.6),
]


def test_moving_average_of_yearly_inflation_by_hand():
    result = transform_series(ANNUAL_CPI, source_ppy=1, transform="yoy_pct_change", window=3)
    # Yearly changes: 2020 100 * (137 / 136 - 1) = 0.7353, 2021 3.3577,
    # 2022 6.7797, 2023 3.9021, 2024 2.2279; each value averages three of them.
    assert _values(result) == {
        "2019": None,
        "2020": None,
        "2021": None,  # 2019 has no yearly change (2018 not fetched)
        "2022": pytest.approx((0.735294 + 3.357664 + 6.779661) / 3, abs=1e-5),
        "2023": pytest.approx((3.357664 + 6.779661 + 3.902116) / 3, abs=1e-5),
        "2024": pytest.approx((6.779661 + 3.902116 + 2.227880) / 3, abs=1e-5),
    }
    assert _values(result)["2024"] == pytest.approx(4.3032, abs=1e-4)
    assert result.requested_transform == result.transform == "yoy_pct_change"
    assert result.window == 3 and result.unit == "percent"
    assert result.formula.startswith(
        "Computed by MapleStats: moving average over 3 years of yoy_pct_change = "
        "mean(y_{t-2}, y_{t-1}, y_t), y_t = 100 * (x_t / x_{t-1} - 1), t in years"
    )
    assert "null if any y is missing" in result.formula
    assert any("the change is computed first" in note for note in result.notes)


def test_a_missing_change_nulls_every_window_that_reaches_it():
    levels = _monthly(
        {
            "2025-01": 10.0,
            "2025-02": 12.0,
            "2025-03": 15.0,
            "2025-04": None,
            "2025-05": 20.0,
            "2025-06": 21.0,
            "2025-07": 25.0,
            "2025-08": 26.0,
        }
    )
    result = transform_series(levels, source_ppy=12, transform="diff", window=2)
    # Diffs: 02 +2, 03 +3, 04 and 05 none (04 missing), 06 +1, 07 +4, 08 +1.
    assert _values(result) == {
        "2025-01": None,
        "2025-02": None,  # January has no diff
        "2025-03": pytest.approx((2 + 3) / 2),
        "2025-04": None,
        "2025-05": None,
        "2025-06": None,  # its window holds May's missing diff
        "2025-07": pytest.approx((1 + 4) / 2),
        "2025-08": pytest.approx((4 + 1) / 2),
    }
    assert "moving average over 2 months of diff" in result.formula


def test_smoothed_percent_change_of_a_rate_averages_the_point_changes():
    rates = [(date(2019 + i, 1, 1), v) for i, v in enumerate([5.7, 9.7, 7.5, 5.3, 5.4, 6.4])]
    result = transform_series(
        rates, source_ppy=1, transform="pct_change", window=2, rate_unit=True, units="Percent"
    )
    # Point changes: 2020 +4.0, 2021 -2.2, 2022 -2.2, 2023 +0.1, 2024 +1.0.
    assert _values(result) == {
        "2019": None,
        "2020": None,
        "2021": pytest.approx((4.0 - 2.2) / 2),
        "2022": pytest.approx((-2.2 - 2.2) / 2),
        "2023": pytest.approx((-2.2 + 0.1) / 2),
        "2024": pytest.approx((0.1 + 1.0) / 2),
    }
    assert result.requested_transform == "pct_change" and result.transform == "diff"
    assert result.unit == "percentage points"
    assert "moving average over 2 years of diff" in result.formula
    assert any("diff (percentage-point changes, see above)" in note for note in result.notes)


def test_quarterly_yoy_smoothed_over_four_quarters():
    levels = [
        (date(2023, 1, 1), 100.0),
        (date(2023, 4, 1), 101.0),
        (date(2023, 7, 1), 102.0),
        (date(2023, 10, 1), 103.0),
        (date(2024, 1, 1), 102.0),  # yoy 2.0
        (date(2024, 4, 1), 104.03),  # yoy 3.0
        (date(2024, 7, 1), 106.08),  # yoy 4.0
        (date(2024, 10, 1), 108.15),  # yoy 5.0
    ]
    result = transform_series(levels, source_ppy=4, transform="yoy_pct_change", window=4)
    assert _values(result)["2024-Q4"] == pytest.approx((2.0 + 3.0 + 4.0 + 5.0) / 4)
    assert _values(result)["2024-Q3"] is None  # 2023-Q4 has no yoy
    assert "mean(y_{t-3}, y_{t-2}, y_{t-1}, y_t), y_t = 100 * (x_t / x_{t-4} - 1)" in (
        result.formula
    )


def test_annual_average_then_yoy_then_three_year_average():
    monthly = (
        [(date(2019, m, 1), 100.0) for m in range(1, 13)]
        + [(date(2020, m, 1), 101.0 + 2 * (m % 2)) for m in range(1, 13)]  # average 102
        + [(date(2021, m, 1), 105.0) for m in range(1, 13)]
        + [(date(2022, m, 1), 110.0) for m in range(1, 13)]
        + [(date(2023, m, 1), 112.0) for m in range(1, 12)]  # December not yet published
    )
    result = transform_series(
        monthly,
        source_ppy=12,
        transform="yoy_pct_change",
        frequency="annual",
        window=3,
        lang="fr",
    )
    # Yearly changes of the annual averages: 2020 2.0, 2021 100 * (105 / 102 - 1)
    # = 2.941176, 2022 100 * (110 / 105 - 1) = 4.761905; 2023 is incomplete.
    assert _values(result) == {
        "2019": None,
        "2020": None,
        "2021": None,
        "2022": pytest.approx((2.0 + 2.941176 + 4.761905) / 3, abs=1e-5),
        "2023": None,
    }
    formula = result.formula.replace("\xa0", " ")
    assert formula.startswith(
        "Calculé par MapleStats : moyenne mobile sur 3 ans de yoy_pct_change = "
        "mean(y_{t-2}, y_{t-1}, y_t), y_t = 100 * (x_t / x_{t-1} - 1)"
    )
    assert "; x = moyenne des valeurs (fréquence mensuelle)" in formula


def test_smoothing_a_daily_change_needs_a_frequency():
    daily = [(date(2026, 9, d), 2.5 + d) for d in range(1, 20)]
    with pytest.raises(InvalidInput, match="window=5 needs a monthly"):
        transform_series(daily, source_ppy=None, transform="diff", window=5)


def test_history_needed_to_smooth_a_change():
    # Three annual values of a monthly series: 1 year for the yoy lag, 2 for
    # the window, 11 months for a year not yet complete.
    assert source_periods_needed(3, "yoy_pct_change", 12, 1, window=3) == (3 + 1 + 2) * 12 + 11
    # 36 monthly yoy changes reach back 12 months for the lag and 35 for the window.
    assert extra_months("yoy_pct_change", 12, aggregating=False, window=36) == 12 + 35
    assert extra_months("yoy_pct_change", 1, aggregating=True, window=3) == (1 + 2) * 12 + 12
    assert extra_months("diff", 4, aggregating=False, window=4) == (1 + 3) * 3
    assert extra_months("yoy_pct_change", 12, aggregating=False) == 12  # no window: unchanged


@pytest.mark.parametrize("step", [7, 14])
def test_a_weekly_series_can_be_indexed_to_any_year(step):
    # Regression of 2026-12-24: only years whose first observation fell in the first four
    # days of January were accepted.
    first = date(2018, 1, 3)
    rows = [(date.fromordinal(first.toordinal() + step * n), 50.0) for n in range(2600 // step)]
    for base in ("2019", "2020", "2021", "2022", "2023"):
        result = transform_series(rows, source_ppy=None, transform="index", index_base=base)
        assert result.points[-1].value == pytest.approx(100.0)


def test_quarterly_points_without_a_frequency_code_make_a_year():
    # 17-10-0009 is "Occasional Daily" to StatCan: its last quarter starts 91 days before
    # the year ends.
    rows = [(date(y, m, 1), float(y)) for y in (2023, 2024, 2025) for m in (1, 4, 7, 10)]
    levels, incomplete = aggregate(rows, None, 1, "average")
    assert levels == [(date(y, 1, 1), float(y)) for y in (2023, 2024, 2025)]
    assert not incomplete
    result = transform_series(rows, source_ppy=None, transform="index", index_base="2023")
    assert result.points[-1].value == pytest.approx(2025 / 2023 * 100)


def test_a_base_with_only_its_last_weeks_is_still_refused():
    rows = [(date(2020, 11, 4 + 7 * n), 50.0) for n in range(4)] + [(date(2020, 12, 30), 50.0)]
    with pytest.raises(InvalidInput, match="no complete data"):
        transform_series(rows, source_ppy=None, transform="index", index_base="2020")


def test_indexes_exchange_rates_and_per_head_rates_do_not_add_up():
    # Units and titles as Valet and StatCan give them (13-10-0418 has only "Rate").
    for unit, title in (
        (None, "Monthly BCPI Total - v52673496"),
        ("Canadian dollars per US dollar", "USD/CAD"),
        ("Rates per 1,000 population", "Crude divorce rate"),
    ):
        assert not adds_up(is_rate_unit(unit, title), unit, title)
    assert not is_rate_unit("Rate", "Canada;Total fertility rate per female")
    assert adds_up(False, "Canadian dollars per capita", "Spending per person")
