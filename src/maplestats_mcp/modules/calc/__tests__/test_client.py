"""calc_ tools end to end, with the WDS and Valet reads replaced by fakes.

The fakes return what the real clients returned on 2026-11-07: 14-10-0287's
Alberta (v2064512) and Canada (v2062811) employment in thousands, its
provincial unemployment rates, and Valet V39079 (business daily, Percent).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any, Literal

import pytest

from maplestats_mcp.modules.boc import client as boc
from maplestats_mcp.modules.boc.schemas import Observation, ObservationsResult, SeriesInfoBrief
from maplestats_mcp.modules.calc import client
from maplestats_mcp.modules.calc.compute import Loaded
from maplestats_mcp.modules.calc.deflate import basis
from maplestats_mcp.modules.calc.schemas import InputSeries, SeriesRef
from maplestats_mcp.modules.statcan.wds import client as wds
from maplestats_mcp.modules.statcan.wds import context
from maplestats_mcp.modules.statcan.wds.schemas import (
    FailedVector,
    ObservationRow,
    SeriesContext,
    VectorDataSet,
    VectorSeries,
)
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound

GEOS = {
    2: "Newfoundland and Labrador",
    6: "Quebec",
    10: "Alberta",
}
# vector -> (coordinate, title, geography, unit, scalar code, {period: value})
SERIES: dict[int, tuple[str, str, str, str, int, dict[str, float]]] = {
    2064512: (
        "10.3.1.1.1.1",
        "Alberta;Employment",
        "Alberta",
        "Persons in thousands",
        3,
        {"2025-08-01": 2600.0, "2025-09-01": 2608.5},
    ),
    2062811: (
        "1.3.1.1.1.1",
        "Canada;Employment",
        "Canada",
        "Persons in thousands",
        3,
        {"2025-09-01": 21009.9},
    ),
    2063004: (
        "2.7.1.1.1.1",
        "NL;Unemployment rate",
        "Newfoundland and Labrador",
        "Percent",
        0,
        {"2025-09-01": 10.5},
    ),
    2064706: (
        "10.7.1.1.1.1",
        "Alberta;Unemployment rate",
        "Alberta",
        "Percent",
        0,
        {"2025-09-01": 7.7},
    ),
    2063950: (
        "6.7.1.1.1.1",
        "Quebec;Unemployment rate",
        "Quebec",
        "Percent",
        0,
        {"2025-09-01": 5.7},
    ),
    41690973: (
        "2.2",
        "Canada;All-items",
        "Canada",
        "2002=100",
        0,
        {"2015-01-01": 124.3, "2025-01-01": 161.3},
    ),
}
BY_COORD = {coord: vector for vector, (coord, *_rest) in SERIES.items()}
# (vector, day) -> StatCan's own status text, for the values a test marks "use with caution"
# (status code 7 in WDS); every other observation is status 0, "normal".
FLAGGED: dict[tuple[int, str], str] = {}
# (vector, day) -> the legend's text for a value StatCan suppresses for confidentiality: no
# value, security level code 1 ("x").
SUPPRESSED: dict[tuple[int, str], str] = {}


def _prov() -> Any:
    return make_provenance(source="statcan-wds", url="https://x/", cached=False, schema_name="t")


def _vector(vector_id: int, first: date | None = None, last: date | None = None) -> VectorSeries:
    coord, _, _, _, scalar, values = SERIES[vector_id]
    rows = [
        ObservationRow(
            ref_period=date.fromisoformat(day),
            value=None if (vector_id, day) in SUPPRESSED else value,
            decimals=1,
            scalar_factor_code=scalar,
            scale_multiplier=10**scalar,
            symbol_code=0,
            status_code=7 if (vector_id, day) in FLAGGED else 0,
            status=FLAGGED.get((vector_id, day)),
            security_level_code=1 if (vector_id, day) in SUPPRESSED else 0,
            security_level=SUPPRESSED.get((vector_id, day)),
            release_time=datetime(2026, 4, 10, 12, 30, tzinfo=UTC),
        )
        for day, value in values.items()
        if (first is None or date.fromisoformat(day) >= first)
        and (last is None or date.fromisoformat(day) <= last)
    ]
    return VectorSeries(
        product_id=14100287, coordinate=coord, vector_id=vector_id, observations=rows
    )


@pytest.fixture
def fake_sources(monkeypatch):
    calls: dict[str, list[Any]] = {"range": [], "latest": [], "boc": []}

    async def by_range(ids, start, end):
        calls["range"].append((ids, start, end))
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        known = [v for v in ids if v in SERIES]
        return VectorDataSet(
            series=[_vector(v, first, last) for v in known],
            failed=[FailedVector(vector_id=v, reason="no data") for v in ids if v not in SERIES],
            provenance=_prov(),
        )

    async def latest(ids, n):
        calls["latest"].append((ids, n))
        return VectorDataSet(series=[_vector(v) for v in ids], provenance=_prov())

    async def info_by_coord(pid, coordinate):
        if coordinate not in BY_COORD:
            raise NotFound(f"no series {coordinate}")
        return SimpleNamespace(vector_id=BY_COORD[coordinate])

    async def series_info(ids):
        return {v: {"frequencyCode": 6, "productId": "14100287"} for v in ids}

    async def describe(series):
        out = []
        for s in series:
            _, title, geo, unit, scalar, _ = SERIES[s.vector_id]
            ctx = SeriesContext(
                citation=f"Statistics Canada. Table 14-10-0287-01. Vector v{s.vector_id}.",
                table_id="14-10-0287-01",
                table_url="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410028701",
                series_title=title,
                unit=unit,
                scale="thousands" if scalar == 3 else "units",
                frequency="Monthly",
                geography=geo,
            )
            out.append(s.model_copy(update={"context": ctx}))
        return out, None

    async def cube(pid):
        members = (
            [{"memberId": 1, "memberNameEn": "Canada"}]
            + [{"memberId": m, "memberNameEn": n} for m, n in GEOS.items()]
            + [{"memberId": 11, "memberNameEn": "British Columbia"}]
        )
        geography = {"dimensionPositionId": 1, "dimensionNameEn": "Geography", "member": members}
        return {"dimension": [geography]}, False

    async def valet(names, *, start_date=None, end_date=None, recent=None, lang="en", **_):
        calls["boc"].append((names, start_date, end_date, recent))
        days = [
            (date(2023, 12, 29), 5.0),
            (date(2024, 6, 5), 5.0),
            (date(2024, 6, 6), 4.75),
            (date(2024, 12, 12), 3.25),
        ]
        rows = [
            Observation(ref_date=d, values={"V39079": v})
            for d, v in days
            if (start_date is None or d.isoformat() >= start_date)
            and (end_date is None or d.isoformat() <= end_date)
        ]
        return ObservationsResult(
            series={
                "V39079": SeriesInfoBrief(
                    name="V39079",
                    label="Target for the overnight rate (business daily)",
                    description="",
                    unit="Percent",
                    frequency="Business daily",
                )
            },
            observations=rows,
            provenance=make_provenance(
                source="boc", url="https://x/", cached=False, schema_name="t"
            ),
        )

    monkeypatch.setattr(wds, "get_data_from_vector_by_reference_period_range", by_range)
    monkeypatch.setattr(wds, "get_data_from_vectors_and_latest_n_periods", latest)
    monkeypatch.setattr(wds, "get_series_info_from_cube_pid_coord", info_by_coord)
    monkeypatch.setattr(wds, "cube_metadata_raw", cube)
    monkeypatch.setattr(context, "series_info_raw", series_info)
    monkeypatch.setattr(context, "describe", describe)
    monkeypatch.setattr(boc, "get_observations", valet)
    return calls


async def test_ratio_scales_cites_and_lists_values_used(fake_sources):
    result = await client.ratio(
        SeriesRef(product_id="14-10-0287", coordinate="10.3.1.1.1.1"),
        SeriesRef(vector_id=2062811),
        start="2025-08",
        end="2025-09",
        latest_n=1,
        frequency=None,
        aggregation="average",
        multiplier=100,
        lang="en",
    )
    assert [p.period for p in result.points] == ["2025-09"]
    assert result.points[0].numerator == 2_608_500
    assert result.points[0].value == pytest.approx(2608.5 / 21009.9 * 100)
    assert result.unit == "percent"
    assert result.numerator.citation.endswith("Vector v2064512.")
    assert result.numerator.release == "2026-04-10"
    assert [v.period for v in result.numerator.values_used] == ["2025-09"]
    assert result.provenance.source == "statcan-wds"
    assert fake_sources["range"][0][1:] == ("2025-08-01", "2025-09-30")


async def test_ratio_latest_reads_extra_periods(fake_sources):
    result = await client.ratio(
        SeriesRef(vector_id=2064512),
        SeriesRef(vector_id=2062811),
        start=None,
        end=None,
        latest_n=1,
        frequency=None,
        aggregation="average",
        multiplier=1,
        lang="en",
    )
    assert fake_sources["latest"] == [([2064512, 2062811], 13)]
    assert result.points[0].period == "2025-09"


async def test_rank_expands_a_starred_coordinate(fake_sources):
    result = await client.rank(
        None,
        product_id="14-10-0287",
        coordinate="*.7.1.1.1.1",
        exclude_member_ids=[1],
        period="2025-09",
        order="descending",
        frequency=None,
        aggregation="average",
        lang="en",
    )
    # British Columbia (11) has no series in the fake table: left out, not an error.
    assert [(e.rank, e.label, e.value) for e in result.entries] == [
        (1, "Newfoundland and Labrador", 10.5),
        (2, "Alberta", 7.7),
        (3, "Quebec", 5.7),
    ]
    assert result.unit == "Percent"
    assert result.entries[0].series.id == "v2063004"


async def test_one_quarter_of_a_table_with_an_occasional_code_is_read(fake_sources, monkeypatch):
    # 17-10-0009's frequency code (21) gives no spacing, and one quarter has none to read.
    async def series_info(ids):
        return {v: {"frequencyCode": 21, "productId": "17100009"} for v in ids}

    async def cube(pid):
        return {"cubeTitleEn": "Population estimates, quarterly"}, True

    monkeypatch.setattr(context, "series_info_raw", series_info)
    monkeypatch.setattr(wds, "cube_metadata_raw", cube)
    monkeypatch.setitem(
        SERIES, 15, ("10", "Alberta", "Alberta", "Persons", 0, {"2026-07-01": 5_060_000.0})
    )
    loaded, _ = await client.load_statcan(
        [15], first=date(2026, 7, 1), last=date(2026, 9, 30), latest_n=None, lang="en"
    )
    assert loaded[15].info.periods_per_year == 4


async def test_rank_gives_the_total_apart(fake_sources, monkeypatch):
    # Canada used to take a rank among the provinces unless the caller excluded it.
    canada = ("1.7.1.1.1.1", "Canada;Unemployment rate", "Canada", "Percent", 0)
    monkeypatch.setitem(SERIES, 2062815, (*canada, {"2025-09-01": 7.1}))
    monkeypatch.setitem(BY_COORD, "1.7.1.1.1.1", 2062815)
    for lang, note in (("en", "Canada contains the others"), ("fr", "Canada englobe les autres")):
        result = await client.rank(
            None,
            product_id="14-10-0287",
            coordinate="*.7.1.1.1.1",
            exclude_member_ids=None,
            period="2025-09",
            order="descending",
            frequency=None,
            aggregation="average",
            lang=lang,
        )
        assert [e.label for e in result.entries] == [
            "Newfoundland and Labrador",
            "Alberta",
            "Quebec",
        ]
        assert result.total is not None
        assert (result.total.rank, result.total.label, result.total.value) == (None, "Canada", 7.1)
        assert any(note in n for n in result.notes)


def test_the_total_of_a_dimension():
    def member(i: int, name: str, parent: int | None = None) -> dict[str, Any]:
        return {"memberId": i, "memberNameEn": name, "parentMemberId": parent}

    geography = {"dimensionNameEn": "Geography"}
    provinces = [member(2, "Ontario"), member(3, "Quebec")]
    total = client._total_member
    assert total(geography, [member(1, "Canada"), *provinces]) == 1
    assert total(geography, [*provinces, member(4, "Alberta")]) is None
    gender = [member(1, "Total - Gender"), member(2, "Men+", 1), member(3, "Women+", 1)]
    assert total({"dimensionNameEn": "Gender"}, gender) == 1
    # 37-10-0030's first dimension: a place by its geoLevel, whatever its name.
    study = {"dimensionNameEn": "Province of study", "dimensionPositionId": 1}
    assert total(study, [{**member(1, "Canada"), "geoLevel": 0}, *provinces]) == 1
    assert total(study, [member(1, "Canada"), *provinces]) is None
    # Two members leave nothing to rank without the total.
    assert total(geography, [member(1, "Canada"), member(2, "Ontario", 1)]) is None


async def test_rank_names_the_members_that_are_not_a_series_of_the_table(fake_sources):
    # British Columbia (11) has no series in the fake table. It used to be dropped with
    # nothing in the result, so "which province is lowest" could omit a place unseen.
    for lang, expected in (("en", "Not ranked"), ("fr", "Non classés")):
        result = await client.rank(
            None,
            product_id="14-10-0287",
            coordinate="*.7.1.1.1.1",
            exclude_member_ids=[1],
            period="2025-09",
            order="descending",
            frequency=None,
            aggregation="average",
            lang=lang,
        )
        dropped = [n for n in result.notes if "British Columbia" in n]
        assert len(dropped) == 1 and expected in dropped[0]
        assert "14-10-0287-01" in dropped[0]
        assert "Alberta" not in dropped[0]


async def test_rank_unit_is_in_full_units_when_the_unit_names_a_scale(fake_sources):
    # Canada's 21,009.9 thousand is ranked as 21,009,900: the unit must not still say
    # "Persons in thousands" beside it.
    result = await client.rank(
        [SeriesRef(vector_id=2064512), SeriesRef(vector_id=2062811)],
        product_id=None,
        coordinate=None,
        exclude_member_ids=None,
        period="2025-09",
        order="descending",
        frequency=None,
        aggregation="average",
        lang="en",
    )
    assert result.unit == "Persons"
    assert [(e.label, e.value) for e in result.entries] == [
        ("Canada", 21_009_900.0),
        ("Alberta", 2_608_500.0),
    ]


async def test_rank_carries_statcan_quality_flags(fake_sources, monkeypatch):
    monkeypatch.setitem(FLAGGED, (2064706, "2025-09-01"), "use with caution")
    for lang, expected in (("en", "Quality flag"), ("fr", "Indicateur de qualité")):
        result = await client.rank(
            None,
            product_id="14-10-0287",
            coordinate="*.7.1.1.1.1",
            exclude_member_ids=[1],
            period="2025-09",
            order="descending",
            frequency=None,
            aggregation="average",
            lang=lang,
        )
        # Still ranked like any other value, with the flag on the entry and in a note.
        alberta = next(e for e in result.entries if e.label == "Alberta")
        assert alberta.rank == 2
        assert alberta.series.values_used[0].status == "use with caution"
        assert all(
            e.series.values_used[0].status is None for e in result.entries if e is not alberta
        )
        flagged = [n for n in result.notes if "use with caution" in n]
        assert len(flagged) == 1 and expected in flagged[0] and "Alberta" in flagged[0]


async def test_rank_names_a_value_statcan_suppresses_and_leaves_it_unranked(
    fake_sources, monkeypatch
):
    # A suppressed value ("x") used to be only a null with a generic note: the entry now
    # carries the legend's own wording and a note names the place.
    wording = "suppressed to meet the confidentiality requirements of the Statistics Act"
    monkeypatch.setitem(SUPPRESSED, (2064706, "2025-09-01"), wording)
    result = await client.rank(
        None,
        product_id="14-10-0287",
        coordinate="*.7.1.1.1.1",
        exclude_member_ids=[1],
        period="2025-09",
        order="descending",
        frequency=None,
        aggregation="average",
        lang="en",
    )
    alberta = next(e for e in result.entries if e.label == "Alberta")
    assert (alberta.rank, alberta.value) == (None, None)
    assert alberta.series.values_used[0].status == wording
    assert [e.label for e in result.entries if e.rank] == ["Newfoundland and Labrador", "Quebec"]
    assert any("Alberta" in n and "suppressed" in n for n in result.notes)


def _suppressed_series() -> VectorSeries:
    row = ObservationRow(
        ref_period=date(2025, 9, 1),
        value=None,
        decimals=1,
        scalar_factor_code=0,
        scale_multiplier=1,
        symbol_code=0,
        status_code=0,
        security_level_code=1,
        security_level=None,
    )
    return VectorSeries(product_id=14100287, coordinate="1.1", vector_id=1, observations=[row])


def test_suppression_without_the_legends_text_has_words_in_both_languages():
    # getCodeSets can fail; the flag must still say what happened.
    series = _suppressed_series()
    assert client._statcan_loaded(series, None, "en").flags == {
        date(2025, 9, 1): "suppressed for confidentiality"
    }
    assert client._statcan_loaded(series, None, "fr").flags == {
        date(2025, 9, 1): "supprimé pour confidentialité"
    }


async def test_ratio_growth_and_count_changes_carry_statcan_quality_flags(
    fake_sources, monkeypatch
):
    monkeypatch.setitem(FLAGGED, (2064512, "2025-09-01"), "use with caution")
    monkeypatch.setitem(FLAGGED, (41690973, "2025-01-01"), "use with caution")
    ratio = await client.ratio(
        SeriesRef(vector_id=2064512),
        SeriesRef(vector_id=2062811),
        start="2025-09",
        end="2025-09",
        latest_n=1,
        frequency=None,
        aggregation="average",
        multiplier=100,
        lang="en",
    )
    assert ratio.numerator.values_used[0].status == "use with caution"
    assert ratio.denominator.values_used[0].status is None
    assert any("v2064512" in n and "use with caution" in n for n in ratio.notes)
    growth = await client.growth(
        SeriesRef(vector_id=41690973),
        start="2015-01",
        end="2025-01",
        frequency=None,
        aggregation="average",
        lang="en",
    )
    assert [v.status for v in growth.series.values_used] == [None, "use with caution"]
    assert any("2025-01" in n and "use with caution" in n for n in growth.notes)
    changes = await client.count_changes(
        SeriesRef(vector_id=2064512), start="2025-08", end="2025-09", threshold=0, lang="en"
    )
    assert [e.status for e in changes.events] == ["use with caution"]
    assert [v.status for v in changes.series.values_used] == ["use with caution"]
    assert any("2025-09" in n and "use with caution" in n for n in changes.notes)


async def test_cagr_end_to_end(fake_sources):
    result = await client.growth(
        SeriesRef(vector_id=41690973),
        start="2015-01",
        end="2025-01",
        frequency=None,
        aggregation="average",
        lang="fr",
    )
    assert result.years == 10
    assert result.cagr_percent == pytest.approx(((161.3 / 124.3) ** 0.1 - 1) * 100)
    assert result.formula.startswith("TCAC")
    assert [v.period for v in result.series.values_used] == ["2015-01", "2025-01"]


async def test_count_changes_reads_a_year_before_for_the_baseline(fake_sources):
    result = await client.count_changes(
        SeriesRef(boc_series="V39079"), start="2024", end="2024", threshold=0, lang="en"
    )
    assert fake_sources["boc"][0][1:3] == ("2023-01-01", "2024-12-31")
    assert result.changes == 2 and result.decreases == 2
    assert result.change_unit == "percentage points"
    assert result.baseline is not None and result.baseline.period == "2023-12-29"
    assert result.series.citation.startswith("Bank of Canada. Valet series V39079")
    assert result.series.periods_per_year is None
    assert result.provenance.source == "boc"
    with pytest.raises(InvalidInput, match="threshold"):
        await client.count_changes(
            SeriesRef(boc_series="V39079"), start="2024", end=None, threshold=-1, lang="en"
        )


async def test_count_changes_threshold_is_inclusive_and_in_the_full_unit(fake_sources):
    # "At least 0.25" counts the quarter-point cut of 2024-06-06 (the formula and the
    # docstring both say "at least"): it used to be dropped as not "larger than" 0.25.
    rate = await client.count_changes(
        SeriesRef(boc_series="V39079"), start="2024", end="2024", threshold=0.25, lang="en"
    )
    assert rate.changes == 2
    assert "at least 0.25 percentage points" in rate.formula
    # Employment is published in thousands but the changes are in persons, so a
    # threshold of 10 means 10 persons: 8,500 thousand-person steps are not "8.5".
    persons = await client.count_changes(
        SeriesRef(vector_id=2064512), start="2025-08", end="2025-09", threshold=10, lang="en"
    )
    assert persons.change_unit == "Persons"
    assert persons.changes == 1 and persons.events[0].change == 8_500.0
    assert "at least 10 Persons" in persons.formula
    assert any("Persons" in n and "threshold" in n for n in persons.notes)
    above = await client.count_changes(
        SeriesRef(vector_id=2064512), start="2025-08", end="2025-09", threshold=10_000, lang="en"
    )
    assert above.changes == 0
    fr = await client.count_changes(
        SeriesRef(vector_id=2064512), start="2025-08", end="2025-09", threshold=10, lang="fr"
    )
    assert "au moins 10" in fr.formula and any("seuil" in n for n in fr.notes)


async def test_mixed_sources_monthly_over_daily_is_refused(fake_sources):
    with pytest.raises(InvalidInput, match="do not share a frequency"):
        await client.ratio(
            SeriesRef(vector_id=2064512),
            SeriesRef(boc_series="V39079"),
            start="2024",
            end="2025",
            latest_n=1,
            frequency=None,
            aggregation="average",
            multiplier=1,
            lang="en",
        )


def test_valet_frequency_words():
    assert client._valet_ppy("Monthly", []) == 12
    assert client._valet_ppy("Business daily", []) is None
    assert client._valet_ppy("Trimestrielle", []) == 4
    assert client._valet_ppy(None, [date(2024, 1, 1), date(2025, 1, 1), date(2026, 1, 1)]) == 1


def test_mixed_sources_name_both_in_provenance():
    from maplestats_mcp.modules.calc.compute import Loaded
    from maplestats_mcp.modules.calc.schemas import InputSeries

    def loaded(source: Literal["statcan", "boc"]) -> Loaded:
        info = InputSeries(source=source, id="x", citation="c", url="https://u/", frequency="f")
        return Loaded(info=info, points=[])

    provenance = client._provenance([loaded("statcan"), loaded("boc")], "calc.T", "en")
    assert provenance.source == "statcan-wds,boc"
    assert "Bank of Canada" in (provenance.coverage or "")


async def test_summary_averages_every_value_and_gives_a_rates_change_in_points(fake_sources):
    result = await client.summary(
        [SeriesRef(boc_series="V39079")],
        start="2024",
        end="2024",
        latest_n=None,
        frequency=None,
        aggregation="average",
        lang="en",
    )
    (only,) = result.summaries
    assert only.mean == pytest.approx((5.0 + 4.75 + 3.25) / 3)
    assert (only.change, only.change_percent) == (-1.75, None)
    assert only.maximum.value == 5.0


async def test_summary_names_the_unfinished_year_it_leaves_out(fake_sources, monkeypatch):
    # In early January the year just ended lacks December and was dropped without a word.
    monkeypatch.setattr(
        client.compute, "periods", lambda *_: (1, {date(2025, 1, 1): 1.0, date(2026, 1, 1): None})
    )
    result = await client.summary(
        [SeriesRef(boc_series="V39079")], start=None, end=None, latest_n=3,
        frequency=None, aggregation="average", lang="en",
    )  # fmt: skip
    assert result.summaries[0].last.period == "2025"
    assert "2026" in result.notes[-1]


async def test_deflate_averages_the_index_over_each_period_and_warns_without_refusing(
    fake_sources, monkeypatch
):
    def months(year: int, level: float) -> dict[str, float]:
        # Twelve months averaging `level`, so one month's index gives a wrong figure.
        return {f"{year}-{m:02d}-01": level + (m - 6.5) for m in range(1, 13)}

    cpi = {**months(2020, 100.0), **months(2024, 125.0), "2025-01-01": 130.0}
    monkeypatch.setitem(SERIES, 41690973, ("2.2", "All-items", "Canada", "2002=100", 0, cpi))
    amounts = {"2020-01-01": 50.0, "2024-01-01": 50.0, "2025-01-01": 50.0}
    for vector, unit in ((1, "Dollars"), (2, "2020 constant dollars"), (3, "Persons")):
        monkeypatch.setitem(SERIES, vector, (str(vector), "Sales", "Canada", unit, 3, amounts))

    async def series_info(ids):
        return {v: {"frequencyCode": 6 if v == 41690973 else 12} for v in ids}

    monkeypatch.setattr(context, "series_info_raw", series_info)
    result = await client.deflate(
        [SeriesRef(vector_id=v) for v in (1, 2, 3)],
        base="2020", price_index=None, start="2020", end="2025", latest_n=None, lang="en",
    )  # fmt: skip
    for one in result.deflated:
        real = [p.real_value for p in one.points]
        assert real[:2] == [pytest.approx(50_000), pytest.approx(40_000)]
        assert real[2] is None  # 2025 has one month of CPI
    assert [d.basis for d in result.deflated] == ["current_dollars", "real", "not_money"]
    assert [w.split()[0] for w in result.warnings] == ["v2", "v3"]


def test_deflate_reads_the_basis_as_the_stata_client_does():
    # clients/stata/test/test_client.py's cases; a title with both bases is unknown here.
    both = "Spending in current and constant dollars"
    for unit, label, title, expected in (
        ("Dollars", "Canada;Sales", "Real sales, 2017 dollars", "real"),
        ("Dollars", "Canada;Current prices", "Tourism demand, constant prices", "current_dollars"),
        ("Dollars", "Saint-Constant, Quebec;Income", both, "unknown"),
        ("Canadian dollars per US dollar", "USD/CAD", "", "not_money"),
        ("US dollars", "Exports", "", "current_dollars"),
        ("Poids de cent livres", "Blé", "", "not_money"),
        ("Dollars", "Canada", "Output at 2017 prices", "real"),
        ("Dollars", "Canada;Wholesale sales Chained Fisher volume index (2012)", "", "real"),
        ("Dollars", "Canada;Fisher Chained Price Index (2012);Wholesale trade", "", "index"),
    ):
        info = InputSeries(
            source="statcan", id="v1", label=label, unit=unit, citation="c", url="u", frequency="f"
        )
        assert basis(Loaded(info=info, points=[], table_title=title)) == expected
