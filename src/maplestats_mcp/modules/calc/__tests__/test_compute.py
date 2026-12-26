"""The arithmetic of the calc_ tools, without a network.

Values are the ones read live on 2026-11-07 and checked by hand: Alberta
employment 2,608.5 and Canada's 21,009.9 thousand (14-10-0287, 2025-09), the
CPI's 2015 and 2025 annual averages 126.5667 and 164.1833 (18-10-0004), and the
policy rate's 2024 moves (Valet V39079).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import pytest

from maplestats_mcp.modules.calc import compute
from maplestats_mcp.modules.calc.compute import Loaded
from maplestats_mcp.modules.calc.schemas import InputSeries
from maplestats_mcp.shared.errors import InvalidInput, NotFound


def _series(
    sid: str,
    points: list[tuple[date, float | None]],
    *,
    ppy: int | None = 12,
    unit: str | None = "Persons",
    scale: float = 1.0,
    rate: bool = False,
    geography: str | None = None,
    flags: dict[date, str] | None = None,
) -> Loaded:
    info = InputSeries(
        source="statcan",
        id=sid,
        geography=geography,
        citation=f"Statistics Canada. Vector {sid}.",
        url="https://www150.statcan.gc.ca/",
        unit=unit,
        scale_multiplier=scale,
        frequency="Monthly",
        periods_per_year=ppy,
    )
    return Loaded(info=info, points=points, rate=rate, flags=flags or {})


def _monthly(year: int, values: Sequence[float | None]) -> list[tuple[date, float | None]]:
    return [(date(year, m + 1, 1), v) for m, v in enumerate(values)]


# Ratio --------------------------------------------------------------------------


def test_ratio_aligns_by_period_and_uses_full_units():
    alberta = _series(
        "v2064512",
        [(date(2025, 8, 1), 2_600_000.0), (date(2025, 9, 1), 2_608_500.0)],
        unit="Persons in thousands",
        scale=1000,
    )
    # Canada is missing 2025-08: the August Alberta value must not pair with anything.
    canada = _series(
        "v2062811", [(date(2025, 9, 1), 21_009_900.0)], unit="Persons in thousands", scale=1000
    )
    points, ppy, formula, notes = compute.ratio(
        alberta,
        canada,
        multiplier=100,
        frequency=None,
        aggregation="average",
        first=None,
        last=None,
        latest_n=3,
        lang="en",
    )
    assert ppy == 12
    assert [p.period for p in points] == ["2025-09"]
    assert points[0].value == pytest.approx(12.415575514)
    assert "v2064512 × 1,000" in formula and "× 100" in formula
    assert any("scale factor" in n for n in notes)
    assert compute.ratio_unit(alberta, canada, 100, "en") == "percent"


def test_ratio_says_when_only_one_series_is_at_annual_rates():
    # Monthly sales of 10 over GDP of 1,200 a year are 10% of it, not 0.83%.
    sales = _series("v1", _monthly(2025, [10.0] * 12), unit="Dollars")
    gdp = _series(
        "v2",
        [(date(2025, m, 1), 1200.0) for m in (1, 4, 7, 10)],
        ppy=4,
        unit="Dollars at annual rates",
    )
    points, _, _, notes = compute.ratio(
        sales,
        gdp,
        multiplier=100,
        frequency="annual",
        aggregation="average",
        first=None,
        last=None,
        latest_n=1,
        lang="en",
    )
    assert points[0].value == pytest.approx(0.8333, abs=1e-3)
    assert any("multiply it by 12" in note for note in notes)


def test_ratio_combines_each_series_its_own_way():
    # Sales of 10 a month are 120 a year; over an average of 6.5 persons, not over their sum.
    sales = _series("v1", _monthly(2025, [10.0] * 12), unit="Dollars")
    people = _series("v2", _monthly(2025, [float(n) for n in range(1, 13)]))
    points, _, formula, notes = compute.ratio(
        sales,
        people,
        multiplier=1,
        frequency="annual",
        aggregation="sum",
        denominator_aggregation="average",
        first=None,
        last=None,
        latest_n=1,
        lang="en",
    )
    assert (points[0].numerator, points[0].denominator) == (120.0, 6.5)
    assert "v1 the sum of its values" in formula and "v2 the average of its values" in formula
    assert notes == []


def test_a_years_sum_over_a_series_at_annual_rates_needs_no_correction():
    sales = _series("v1", _monthly(2025, [10.0] * 12), unit="Dollars")
    gdp = _series(
        "v2",
        [(date(2025, m, 1), 1200.0) for m in (1, 4, 7, 10)],
        ppy=4,
        unit="Dollars at annual rates",
    )
    points, _, _, notes = compute.ratio(
        sales,
        gdp,
        multiplier=100,
        frequency="annual",
        aggregation="sum",
        denominator_aggregation="average",
        first=None,
        last=None,
        latest_n=1,
        lang="en",
    )
    assert points[0].value == pytest.approx(10.0)
    assert not any("annual rates" in note for note in notes)


def test_ratio_window_keeps_missing_points_as_null():
    a = _series("v1", _monthly(2024, [1.0, 2.0, 3.0]))
    b = _series("v2", _monthly(2024, [2.0, None, 0.0]))
    points, *_ = compute.ratio(
        a,
        b,
        multiplier=1,
        frequency=None,
        aggregation="average",
        first=date(2024, 1, 1),
        last=date(2024, 3, 31),
        latest_n=1,
        lang="en",
    )
    assert [p.value for p in points] == [0.5, None, None]


def test_ratio_refuses_mixed_frequencies_unless_named():
    monthly = _series("v1", _monthly(2024, [1.0] * 12), unit="Dollars")
    annual = _series("v2", [(date(2024, 1, 1), 24.0)], ppy=1, unit="Dollars")
    with pytest.raises(InvalidInput, match="do not share a frequency"):
        compute.ratio(
            monthly,
            annual,
            multiplier=1,
            frequency=None,
            aggregation="average",
            first=None,
            last=None,
            latest_n=1,
            lang="en",
        )
    points, ppy, formula, _ = compute.ratio(
        monthly,
        annual,
        multiplier=12,
        frequency="annual",
        aggregation="average",
        first=None,
        last=None,
        latest_n=1,
        lang="en",
    )
    assert ppy == 1
    assert points[0].period == "2024" and points[0].value == pytest.approx(0.5)
    assert "average" in formula


def test_ratio_refuses_a_frequency_finer_than_a_series():
    annual = _series("v2", [(date(2024, 1, 1), 24.0)], ppy=1)
    monthly = _series("v1", _monthly(2024, [1.0] * 12))
    with pytest.raises(InvalidInput, match="cannot be converted"):
        compute.check_frequencies([monthly, annual], "monthly", "en")


@pytest.mark.parametrize(
    ("a", "b", "match"),
    [
        ("2002=100", "Dollars", "an index"),
        ("Dollars", "Chained (2017) dollars", "current and"),
        ("2017 constant dollars", "2012 constant dollars", "current and"),
    ],
)
def test_ratio_refuses_units_that_do_not_divide(a, b, match):
    x = _series("v1", _monthly(2024, [1.0]), unit=a)
    y = _series("v2", _monthly(2024, [1.0]), unit=b)
    with pytest.raises(InvalidInput, match=match):
        compute.unit_clash(x, y, "en")


def test_ratio_unit_of_different_units_and_french_refusal():
    dollars = _series("v1", _monthly(2024, [1.0]), unit="Dollars")
    persons = _series("v2", _monthly(2024, [1.0]), unit="Persons")
    assert compute.ratio_unit(dollars, persons, 1, "en") == "Dollars per Persons"
    assert compute.ratio_unit(dollars, persons, 1, "fr") == "Dollars par Persons"
    index = _series("v3", _monthly(2024, [1.0]), unit="2002=100")
    with pytest.raises(InvalidInput, match="indice"):
        compute.unit_clash(index, dollars, "fr")


def test_ratio_with_nothing_in_common_is_not_found():
    a = _series("v1", _monthly(2023, [1.0]))
    b = _series("v2", _monthly(2024, [1.0]))
    with pytest.raises(NotFound):
        compute.ratio(
            a,
            b,
            multiplier=1,
            frequency=None,
            aggregation="average",
            first=None,
            last=None,
            latest_n=1,
            lang="en",
        )


# Ranking ------------------------------------------------------------------------------


def _rate(geo: str, values: Sequence[float | None]) -> Loaded:
    return _series(geo, _monthly(2025, values), unit="Percent", rate=True, geography=geo)


def test_rank_shares_ranks_on_ties_and_lists_missing_last():
    places = [
        _rate("Ontario", [7.9]),
        _rate("Alberta", [7.7]),
        _rate("New Brunswick", [7.9]),
        _rate("Newfoundland and Labrador", [10.5]),
        _rate("Yukon", [None]),
    ]
    period, entries, _, notes = compute.rank(
        places,
        period="2025-01",
        descending=True,
        frequency=None,
        aggregation="average",
        lang="en",
    )
    assert period == "2025-01"
    assert [(e.rank, e.label) for e in entries] == [
        (1, "Newfoundland and Labrador"),
        (2, "Ontario"),
        (2, "New Brunswick"),
        (4, "Alberta"),
        (None, "Yukon"),
    ]
    assert entries[0].series.values_used[0].value == 10.5
    assert any("Yukon" in n for n in notes)


def test_rank_default_period_is_latest_most_series_have():
    places = [
        _rate("A", [5.0, 6.0, 7.0]),
        _rate("B", [4.0, 3.0, None]),
        _rate("C", [1.0, 2.0, None]),
    ]
    period, entries, _, notes = compute.rank(
        places, period=None, descending=False, frequency=None, aggregation="average", lang="en"
    )
    assert period == "2025-02"
    assert [e.label for e in entries] == ["C", "B", "A"]
    assert len(notes) == 1
    assert notes[0] == (
        "Ranked 2025-02, which 3 of the 3 series with data have; 2025-03 is out for only 1 of "
        "them (pass period to rank it)."
    )


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_rank_does_not_fall_back_for_one_suppressed_place(lang):
    # Mining employment by province, 2026-12-26: 9 of 10 provinces had 2025, all 10 had 2023,
    # and 2023 was ranked. D has no data at all and does not count.
    places = [
        _rate("A", [5.0, 6.0, 7.0]),
        _rate("B", [4.0, 3.0, 2.0]),
        _rate("C", [1.0, None, None]),
        _rate("D", [None, None, None]),
    ]
    period, entries, _, notes = compute.rank(
        places, period=None, descending=True, frequency=None, aggregation="average", lang=lang
    )
    assert period == "2025-03"
    assert [(e.rank, e.label) for e in entries] == [(1, "A"), (2, "B"), (None, "C"), (None, "D")]
    assert len(notes) == 1 and "C, D" in notes[0]


def test_rank_of_two_series_waits_for_both():
    # One of two is not most: a ranking of one place says nothing.
    places = [_rate("A", [5.0, 6.0]), _rate("B", [4.0, None])]
    period, _, _, notes = compute.rank(
        places, period=None, descending=True, frequency=None, aggregation="average", lang="fr"
    )
    assert period == "2025-01"
    assert "2 des 2 séries" in notes[0] and "2025-02" in notes[0]


def test_rank_refuses_mixed_units_and_wrong_period_frequency():
    with pytest.raises(InvalidInput, match="not in one unit"):
        compute.check_units([_rate("A", [1.0]), _series("B", _monthly(2025, [1.0]))], "en")
    with pytest.raises(InvalidInput, match="annual"):
        compute.rank(
            [_rate("A", [1.0]), _rate("B", [2.0])],
            period="2025",
            descending=True,
            frequency=None,
            aggregation="average",
            lang="en",
        )


def test_rank_unit_is_in_full_units_when_the_published_unit_names_a_scale():
    # 14-10-0287 publishes "Persons in thousands"; the values are multiplied by 1,000
    # first, so 4,600,000 under "Persons in thousands" read as 4.6 billion.
    ontario = _series("v1", _monthly(2025, [4_600_000.0]), unit="Persons in thousands", scale=1000)
    quebec = _series("v2", _monthly(2025, [4_300_000.0]), unit="Persons in thousands", scale=1000)
    assert compute.check_units([ontario, quebec], "en") == "Persons"
    # The same series in French, and a series whose unit names no scale, are unchanged.
    fr = _series("v3", _monthly(2025, [1.0]), unit="Personnes en milliers", scale=1000)
    assert compute.check_units([fr], "fr") == "Personnes"
    dollars = _series("v4", _monthly(2025, [1.0]), unit="Dollars", scale=1000)
    assert compute.check_units([dollars], "en") == "Dollars"
    assert compute.check_units([_rate("A", [1.0])], "en") == "Percent"
    assert compute.check_units([_series("v5", [], unit=None)], "en") == "unit not published"


@pytest.mark.parametrize(
    ("unit", "multiplier", "expected"),
    [
        # After the unit, with or without a separator, in English and French.
        ("Persons in thousands", 1000, "Persons"),
        ("Persons, in thousands", 1000, "Persons"),
        ("Dollars, en milliers", 1000, "Dollars"),
        ("Personnes en milliers", 1000, "Personnes"),
        ("Dollars in millions", 1_000_000, "Dollars"),
        ("Dollars en milliards", 1_000_000_000, "Dollars"),
        ("Dollars in billions", 1_000_000_000, "Dollars"),
        ("Persons, in thousands, seasonally adjusted", 1000, "Persons, seasonally adjusted"),
        ("Jobs (thousands)", 1000, "Jobs"),
        ("Dollars (in millions)", 1_000_000, "Dollars"),
        ("Dollars (x 1,000)", 1000, "Dollars"),
        ("Dollars x 1,000,000", 1_000_000, "Dollars"),
        ("Dollars x 1 000", 1000, "Dollars"),
        # Before the unit.
        ("Thousands of dollars", 1000, "Dollars"),
        ("Millions of dollars", 1_000_000, "Dollars"),
        ("Milliers de dollars", 1000, "Dollars"),
        ("Thousands of cubic metres", 1000, "Cubic metres"),
        # The scale word and the multiplier disagree: the unit stays as published.
        ("Dollars in millions", 1000, "Dollars in millions"),
        ("Thousands of dollars", 1_000_000, "Thousands of dollars"),
        ("Dollars x 1,000,000", 1000, "Dollars x 1,000,000"),
        ("Dollars en milliers", 1_000_000, "Dollars en milliers"),
        # Not scale words: rates per 1,000, index units, percent.
        ("Rate per 1,000 population", 1000, "Rate per 1,000 population"),
        ("Taux pour mille habitants", 1000, "Taux pour mille habitants"),
        ("2002=100", 1000, "2002=100"),
        ("Percent", 1000, "Percent"),
        # A multiplier of 1 means the values were not scaled: nothing is stripped.
        ("Thousands of cubic metres", 1, "Thousands of cubic metres"),
        ("Persons in thousands", 1, "Persons in thousands"),
    ],
)
def test_full_unit_drops_a_scale_word_only_when_it_names_the_multiplier(unit, multiplier, expected):
    # "Persons, in thousands" used to become "Persons," and "Dollars in millions" lost its
    # scale at a multiplier of 1,000: the words said one scale and the values another.
    series = _series("v1", _monthly(2025, [1.0]), unit=unit, scale=multiplier)
    assert compute.full_unit(series) == expected


def test_rank_names_the_values_statcan_flags_and_keeps_them_ranked():
    # "Use with caution" (E) is still a value, ranked like any other, but the entry and
    # a note carry the flag, so the answer can say so.
    places = [
        _rate("Ontario", [7.9]),
        _rate("Alberta", [7.7]),
        _rate("Quebec", [5.7]),
    ]
    places[1].flags = {date(2025, 1, 1): "use with caution"}
    _, entries, _, notes = compute.rank(
        places, period="2025-01", descending=True, frequency=None, aggregation="average", lang="en"
    )
    assert [(e.rank, e.label) for e in entries] == [(1, "Ontario"), (2, "Alberta"), (3, "Quebec")]
    assert [e.series.values_used[0].status for e in entries] == [None, "use with caution", None]
    flag_notes = [n for n in notes if "use with caution" in n]
    assert len(flag_notes) == 1
    assert "Alberta" in flag_notes[0] and "Ontario" not in flag_notes[0]
    _, _, _, notes_fr = compute.rank(
        places, period="2025-01", descending=True, frequency=None, aggregation="average", lang="fr"
    )
    assert any("Alberta" in n and "Statistique Canada" in n for n in notes_fr)


def test_rank_flagged_value_published_as_null_stays_unranked():
    # "Too unreliable to be published" (F) has no value: unranked as before, flag shown.
    places = [_rate("Alberta", [7.7]), _rate("Yukon", [None])]
    places[1].flags = {date(2025, 1, 1): "too unreliable to be published"}
    _, entries, _, notes = compute.rank(
        places, period="2025-01", descending=True, frequency=None, aggregation="average", lang="en"
    )
    assert [(e.rank, e.label, e.value) for e in entries] == [
        (1, "Alberta", 7.7),
        (None, "Yukon", None),
    ]
    assert entries[1].series.values_used[0].status == "too unreliable to be published"
    assert any("Yukon" in n and "too unreliable" in n for n in notes)


def test_flag_at_reads_the_flag_of_the_period_a_value_belongs_to():
    monthly = _series("v1", _monthly(2025, [1.0, 2.0, 3.0]))
    monthly.flags = {date(2025, 2, 1): "use with caution"}
    assert compute.flag_at(monthly, date(2025, 2, 1), 12) == "use with caution"
    assert compute.flag_at(monthly, date(2025, 1, 1), 12) is None
    # An annual figure built from the months carries a flag one of its months has.
    assert compute.flag_at(monthly, date(2025, 1, 1), 1) == "use with caution"
    assert compute.flag_at(monthly, date(2026, 1, 1), 1) is None


def test_count_changes_carries_the_flags_of_the_values_it_compares():
    flagged = _series("v1", _monthly(2024, [1.0, 1.0, 2.0, 2.0]))
    flagged.flags = {date(2024, 3, 1): "use with caution"}
    _, events, _, notes = compute.count_changes(
        flagged, first=date(2024, 1, 1), last=date(2024, 12, 31), threshold=0, lang="en"
    )
    assert [(e.period, e.status) for e in events] == [("2024-03", "use with caution")]
    assert any("2024-03" in n and "use with caution" in n for n in notes)


def test_rank_annual_averages():
    places = [_rate("A", [1.0] * 12), _rate("B", [2.0] * 6 + [4.0] * 6)]
    period, entries, ppy, _ = compute.rank(
        places, period="2025", descending=True, frequency="annual", aggregation="average", lang="en"
    )
    assert (period, ppy) == ("2025", 1)
    assert [(e.label, e.value) for e in entries] == [("B", 3.0), ("A", 1.0)]


def test_rank_takes_a_month_for_a_bimonthly_series():
    # Bimonthly periods start in Jan, Mar, May, ...: April falls in the March one.
    bimonthly = [
        _series("A", [(date(2025, 1, 1), 1.0), (date(2025, 3, 1), 5.0)], ppy=6),
        _series("B", [(date(2025, 1, 1), 2.0), (date(2025, 3, 1), 3.0)], ppy=6),
    ]
    period, entries, ppy, _ = compute.rank(
        bimonthly,
        period="2025-04",
        descending=True,
        frequency=None,
        aggregation="average",
        lang="en",
    )
    assert (period, ppy) == ("2025-03", 6)
    assert [(e.series.id, e.value) for e in entries] == [("A", 5.0), ("B", 3.0)]
    # Only a month names a bimonthly period; any other form is still refused.
    for other in ("2025", "2025-Q1", "2025-03-15"):
        with pytest.raises(InvalidInput, match="bimonthly"):
            compute.rank(
                bimonthly,
                period=other,
                descending=True,
                frequency=None,
                aggregation="average",
                lang="en",
            )


# Compound annual growth ------------------------------------------------------------------


def test_cagr_of_annual_averages_matches_hand_computation():
    cpi = _series(
        "v41690973",
        _monthly(2015, [126.5666666667] * 12) + _monthly(2025, [164.1833333333] * 12),
        unit="2002=100",
    )
    first, last, a, b, years, ppy, notes = compute.cagr(
        cpi, start="2015", end="2025", frequency="annual", aggregation="average", lang="en"
    )
    assert (first, last, years, ppy) == (date(2015, 1, 1), date(2025, 1, 1), 10.0, 1)
    assert compute.growth_rate(a, b, years) == pytest.approx(2.6363, abs=1e-4)
    assert not notes
    assert "years apart" in compute.cagr_formula(cpi, "2015", "2025", years, ppy, "en")


def test_cagr_counts_quarters_and_days():
    quarterly = _series("v1", [(date(2020, 1, 1), 100.0), (date(2021, 7, 1), 121.0)], ppy=4)
    *_, years, _, _ = compute.cagr(
        quarterly, start="2020-Q1", end="2021-Q3", frequency=None, aggregation="average", lang="en"
    )
    assert years == 1.5
    daily = _series("FX", [(date(2020, 1, 2), 1.0), (date(2022, 1, 2), 1.21)], ppy=None)
    *_, years, _, notes = compute.cagr(
        daily,
        start="2020-01-02",
        end="2022-01-02",
        frequency=None,
        aggregation="average",
        lang="en",
    )
    assert years == pytest.approx(731 / 365.25)
    assert not notes


def test_cagr_takes_months_for_a_bimonthly_series():
    # Two years of six periods: 2023-03 (the March-April period) to 2025-03.
    bimonthly = _series("v1", [(date(2023, 3, 1), 100.0), (date(2025, 3, 1), 121.0)], ppy=6)
    first, last, _, _, years, ppy, _ = compute.cagr(
        bimonthly, start="2023-04", end="2025-03", frequency=None, aggregation="average", lang="en"
    )
    assert (first, last, years, ppy) == (date(2023, 3, 1), date(2025, 3, 1), 2.0, 6)
    # Only a month names a bimonthly period; a year or a quarter is still refused.
    for other in ("2025", "2025-Q1"):
        with pytest.raises(InvalidInput, match="bimonthly"):
            compute.cagr(
                bimonthly,
                start="2023-03",
                end=other,
                frequency=None,
                aggregation="average",
                lang="en",
            )


def test_cagr_refuses_rates_mismatched_periods_missing_and_non_positive():
    rate = _rate("A", [5.0])
    with pytest.raises(InvalidInput, match="compound growth of a rate"):
        compute.cagr(
            rate, start="2025-01", end="2025-01", frequency=None, aggregation="average", lang="en"
        )
    monthly = _series("v1", _monthly(2024, [1.0] * 12))
    with pytest.raises(InvalidInput, match="frequency='annual'"):
        compute.cagr(
            monthly, start="2024", end="2025", frequency=None, aggregation="average", lang="en"
        )
    with pytest.raises(NotFound):
        compute.cagr(
            monthly,
            start="2024-01",
            end="2026-01",
            frequency=None,
            aggregation="average",
            lang="en",
        )
    with pytest.raises(InvalidInput, match="after start"):
        compute.cagr(
            monthly,
            start="2024-05",
            end="2024-02",
            frequency=None,
            aggregation="average",
            lang="en",
        )
    negative = _series("v2", _monthly(2024, [-1.0, 2.0]))
    with pytest.raises(InvalidInput, match="positive"):
        compute.cagr(
            negative,
            start="2024-01",
            end="2024-02",
            frequency=None,
            aggregation="average",
            lang="en",
        )


def test_cagr_under_a_year_says_it_extrapolates():
    monthly = _series("v1", _monthly(2024, [100.0, 101.0]))
    *_, years, _, notes = compute.cagr(
        monthly, start="2024-01", end="2024-02", frequency=None, aggregation="average", lang="en"
    )
    assert years == pytest.approx(1 / 12)
    assert notes and "extrapolates" in notes[0]


# Count of changes -----------------------------------------------------------------------


def _policy_rate() -> Loaded:
    days = [
        (date(2023, 12, 29), 5.0),
        (date(2024, 1, 2), 5.0),
        (date(2024, 6, 5), 5.0),
        (date(2024, 6, 6), 4.75),
        (date(2024, 7, 24), None),
        (date(2024, 7, 25), 4.5),
        (date(2024, 9, 5), 4.25),
        (date(2024, 10, 24), 3.75),
        (date(2024, 12, 12), 3.25),
        (date(2025, 1, 30), 3.0),
    ]
    return _series("V39079", days, ppy=None, unit="Percent", rate=True)


def test_count_changes_compares_with_baseline_and_skips_missing():
    baseline, events, skipped, notes = compute.count_changes(
        _policy_rate(), first=date(2024, 1, 1), last=date(2024, 12, 31), threshold=0, lang="en"
    )
    assert baseline is not None and baseline.period == "2023-12-29"
    assert [e.period for e in events] == [
        "2024-06-06",
        "2024-07-25",
        "2024-09-05",
        "2024-10-24",
        "2024-12-12",
    ]
    assert [e.change for e in events] == [-0.25, -0.25, -0.25, -0.5, -0.5]
    assert skipped == 1 and any("skipped" in n for n in notes)


def test_count_changes_threshold_is_inclusive_and_first_day_move_counts():
    # The tool's docstring and formula say "at least", so a move of exactly the threshold
    # counts: a user asking for cuts of 25 basis points or more expects all five of 2024's
    # (three of 0.25 and two of 0.50), not only the two 0.50 ones the strict rule kept.
    # A move on the window's first day counts too: it differs from the baseline.
    _, events, _, _ = compute.count_changes(
        _policy_rate(), first=date(2024, 6, 6), last=date(2024, 12, 31), threshold=0.25, lang="en"
    )
    assert [e.period for e in events] == [
        "2024-06-06",
        "2024-07-25",
        "2024-09-05",
        "2024-10-24",
        "2024-12-12",
    ]
    _, events, _, _ = compute.count_changes(
        _policy_rate(), first=date(2024, 6, 6), last=date(2024, 12, 31), threshold=0.26, lang="en"
    )
    assert [e.period for e in events] == ["2024-10-24", "2024-12-12"]
    _, events, _, _ = compute.count_changes(
        _policy_rate(), first=date(2024, 6, 6), last=date(2024, 6, 6), threshold=0, lang="en"
    )
    assert [e.period for e in events] == ["2024-06-06"]


def test_count_changes_threshold_zero_never_counts_an_unchanged_value():
    # With the inclusive rule, |0| >= 0 would count every repeat of the same value.
    flat = _series("v1", _monthly(2024, [5.0, 5.0, 5.0, 5.0 + 1e-12]))
    _, events, _, _ = compute.count_changes(
        flat, first=date(2024, 1, 1), last=date(2024, 12, 31), threshold=0, lang="en"
    )
    assert events == []


def test_count_changes_without_baseline_says_so():
    monthly = _series("v1", _monthly(2024, [1.0, 1.0, 2.0]))
    baseline, events, _, notes = compute.count_changes(
        monthly, first=date(2024, 1, 1), last=date(2024, 12, 31), threshold=0, lang="fr"
    )
    assert baseline is None
    assert [e.period for e in events] == ["2024-03"]
    assert "Aucune valeur" in notes[0]


def test_window_parses_periods_and_rejects_bad_ones():
    assert compute.window("2024-Q2", "2024-Q3", "en") == (date(2024, 4, 1), date(2024, 9, 30))
    with pytest.raises(InvalidInput, match="not a period"):
        compute.window("June 2024", None, "en")
    with pytest.raises(InvalidInput, match="after end"):
        compute.window("2025", "2024", "en")
