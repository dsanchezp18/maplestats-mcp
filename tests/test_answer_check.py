"""check_answer: only problems come back, each with a fix.

The WDS and Valet reads are replaced by fakes holding values read live on
2026-11-03: Canada's unemployment rate (v2062815, 14-10-0287) 6.4 for 2026-08
and 6.5 for 2026-09, Alberta's member 10 in the same table, LFS employment
21,104.8 thousand, 11-10-0090 (Canada only, Canadian Income Survey), the PEI
2024 MBM rate flagged E in 11-10-0135, 12-10-0011 exports unadjusted, the CPI
(v41690973, 18-10-0004) for each month of 2024 and 2026-09, and quarterly GDP
(v62305783, 36-10-0104) 3,437,720 million for 2026-Q2, and Quebec's CPI (v41691783)
161.9, 162.6, 166.9 and 167.7 for 2025-08, 2025-09, 2026-08 and 2026-09. CMA is a
made-up table with places whose names start alike (Victoria and Victoriaville).
"""

from __future__ import annotations

import re
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from maplestats_mcp.modules.answer_check import client
from maplestats_mcp.modules.answer_check.schemas import CitedFigure
from maplestats_mcp.modules.statcan.wds import client as wds
from maplestats_mcp.modules.statcan.wds import context
from maplestats_mcp.modules.statcan.wds.schemas import (
    ObservationRow,
    SeriesContext,
    VectorDataSet,
    VectorSeries,
)
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamUnavailable


def _members(*names: tuple[int, str]) -> list[dict]:
    return [{"memberId": m, "memberNameEn": n, "memberNameFr": n} for m, n in names]


LFS = {
    "productId": "14100287",
    "cubeTitleEn": "Labour force characteristics by province, monthly, seasonally adjusted",
    "frequencyCode": 6,
    "surveyCode": ["3701"],
    "dimension": [
        {
            "dimensionPositionId": 1,
            "dimensionNameEn": "Geography",
            "member": _members((1, "Canada"), (7, "Ontario"), (10, "Alberta")),
        },
        {
            "dimensionPositionId": 2,
            "dimensionNameEn": "Labour force characteristics",
            "member": _members((3, "Employment"), (7, "Unemployment rate")),
        },
        {
            "dimensionPositionId": 6,
            "dimensionNameEn": "Data type",
            "member": _members((1, "Seasonally adjusted"), (2, "Trend-cycle")),
        },
    ],
    "footnote": [],
}
DISABILITY = {
    "productId": "11100090",
    "frequencyCode": 12,
    "surveyCode": ["5200"],
    "dimension": [
        {
            "dimensionPositionId": 1,
            "dimensionNameEn": "Geography",
            "member": _members((1, "Canada")),
        }
    ],
    "footnote": [],
}
TRADE = {
    "productId": "12100011",
    "frequencyCode": 6,
    "surveyCode": ["2201"],
    "dimension": [
        {
            "dimensionPositionId": 1,
            "dimensionNameEn": "Geography",
            "member": _members((1, "Canada")),
        },
        {
            "dimensionPositionId": 4,
            "dimensionNameEn": "Seasonal adjustment",
            "member": _members((1, "Unadjusted"), (2, "Seasonally adjusted")),
        },
    ],
    "footnote": [],
}
CPI = {
    "productId": "18100004",
    "frequencyCode": 6,
    "surveyCode": ["2301"],
    "dimension": [
        {
            "dimensionPositionId": 1,
            "dimensionNameEn": "Geography",
            "member": _members((2, "Canada"), (11, "Quebec")),
        },
        {
            "dimensionPositionId": 2,
            "dimensionNameEn": "Products and product groups",
            "member": _members((2, "All-items")),
        },
    ],
    "footnote": [],
}
GDP = {
    "productId": "36100104",
    "frequencyCode": 9,
    "surveyCode": ["1901"],
    "dimension": [
        {
            "dimensionPositionId": 1,
            "dimensionNameEn": "Geography",
            "member": _members((1, "Canada")),
        }
    ],
    "footnote": [],
}
CMA = {
    "productId": "14109999",
    "frequencyCode": 6,
    "surveyCode": ["3701"],
    "dimension": [
        {
            "dimensionPositionId": 1,
            "dimensionNameEn": "Geography",
            # Victoriaville and Londonderry listed first: the fix must still name
            # Victoria and London.
            "member": _members(
                (1, "Victoriaville, Quebec"),
                (2, "Victoria, British Columbia"),
                (3, "Londonderry, Nova Scotia"),
                (4, "London, Ontario"),
                (5, "Québec, Quebec"),
                (6, "Quebec"),
                (7, "British Columbia"),
            ),
        },
        {
            "dimensionPositionId": 2,
            "dimensionNameEn": "Labour force characteristics",
            "member": _members((1, "Unemployment rate")),
        },
    ],
    "footnote": [],
}
# A semi-annual index (frequencyCode 11): its own period is six months, so a percent
# change "over one period" is a six-month change.
SEMI = {
    "productId": "99100001",
    "frequencyCode": 11,
    "surveyCode": ["9999"],
    "dimension": [
        {
            "dimensionPositionId": 1,
            "dimensionNameEn": "Geography",
            "member": _members((1, "Canada")),
        }
    ],
    "footnote": [],
}
# A bi-monthly index (frequencyCode 7, one period every two months) and a weekly one
# (frequencyCode 2, whose change has no step in months).
BIMONTHLY = {**SEMI, "productId": "99100002", "frequencyCode": 7}
WEEKLY = {**SEMI, "productId": "99100003", "frequencyCode": 2}
CUBES = {
    99100002: BIMONTHLY,
    99100003: WEEKLY,
    99100001: SEMI,
    14109999: CMA,
    14100287: LFS,
    11100090: DISABILITY,
    12100011: TRADE,
    14100223: LFS,
    18100004: CPI,
    36100104: GDP,
}
CPI_2024 = (158.3, 158.8, 159.8, 160.6, 161.5, 161.4, 162.1, 161.8, 161.1, 161.8, 161.8, 161.2)

# vector -> (product id, coordinate, scalar code, unit, [(period, value, status, security)])
SERIES = {
    2062815: (
        14100287,
        "1.7.0.0.0.1",
        0,
        "Percent",
        [(date(2026, 8, 1), 6.4, 0, 0), (date(2026, 9, 1), 6.5, 0, 0)],
    ),
    2062811: (14100287, "1.3.0.0.0.1", 3, "Persons", [(date(2026, 9, 1), 21104.8, 0, 0)]),
    1: (11100090, "1", 0, "Percent", [(date(2024, 1, 1), 13.0, 0, 0)]),
    2: (11100090, "1", 0, "Percent", [(date(2024, 1, 1), 4.7, 7, 0)]),
    3: (11100090, "1", 0, "Percent", [(date(2024, 1, 1), None, 8, 0)]),
    87008868: (12100011, "1.0.0.1", 6, "Dollars", [(date(2026, 8, 1), 73826.3, 0, 0)]),
    9: (14100223, "1", 0, "Persons", [(date(2026, 8, 1), 18368488.0, 0, 0)]),
    41690973: (
        18100004,
        "2.2",
        0,
        "2002=100",
        [(date(2024, m + 1, 1), v, 0, 0) for m, v in enumerate(CPI_2024)]
        + [(date(2026, 9, 1), 170.0, 0, 0)],
    ),
    # A monthly series with one month flagged E (status 7) in 2024.
    12: (
        14100287,
        "1.7.0.0.0.1",
        0,
        "Percent",
        [(date(2024, m, 1), 6.0, 7 if m == 3 else 0, 0) for m in range(1, 13)],
    ),
    62305783: (36100104, "1", 6, "Dollars", [(date(2026, 4, 1), 3437720.0, 0, 0)]),
    41691783: (
        18100004,
        "11.2",
        0,
        "2002=100",
        [
            (date(2025, 8, 1), 161.9, 0, 0),
            (date(2025, 9, 1), 162.6, 0, 0),
            (date(2026, 8, 1), 166.9, 0, 0),
            (date(2026, 9, 1), 167.7, 0, 0),
        ],
    ),
    # Semi-annual: 107.1 / 105.0 = +2.0% in six months, 107.1 / 102.0 = +5.0% in twelve.
    77: (
        99100001,
        "1",
        0,
        "2002=100",
        [
            (date(2024, 7, 1), 100.0, 0, 0),
            (date(2025, 1, 1), 102.0, 0, 0),
            (date(2025, 7, 1), 105.0, 0, 0),
            (date(2026, 1, 1), 107.1, 0, 0),
        ],
    ),
    # Bi-monthly: 104.0 / 102.0 = +2.0% in two months, 104.0 / 100.0 = +4.0% in twelve.
    78: (
        99100002,
        "1",
        0,
        "2002=100",
        [
            (date(2025, 1, 1), 100.0, 0, 0),
            (date(2025, 11, 1), 102.0, 0, 0),
            (date(2026, 1, 1), 104.0, 0, 0),
        ],
    ),
    79: (99100003, "1", 0, "2002=100", [(date(2026, 1, 5), 100.0, 0, 0)]),
    # One series per CMA member: Victoriaville 101 ... British Columbia 107.
    **{
        100 + m: (14109999, f"{m}.1", 0, "Percent", [(date(2026, 9, 1), 5.0, 0, 0)])
        for m in range(1, 8)
    },
}


def _prov():
    return make_provenance(source="statcan-wds", url="https://x", cached=False, schema_name="t")


def _rows(vector: int, start: date | None = None, end: date | None = None):
    _, _, scalar, _, points = SERIES[vector]
    return [
        ObservationRow(
            ref_period=day,
            value=value,
            decimals=1,
            scalar_factor_code=scalar,
            scale_multiplier=10**scalar,
            symbol_code=0,
            status_code=status,
            security_level_code=security,
        )
        for day, value, status, security in points
        if (start is None or day >= start) and (end is None or day <= end)
    ]


def _set(series: list[VectorSeries]) -> VectorDataSet:
    return VectorDataSet(series=series, provenance=_prov())


@pytest.fixture(autouse=True)
def _fake_sources(monkeypatch):
    async def infos(ids):
        return {
            v: {"productId": SERIES[v][0], "coordinate": SERIES[v][1], "terminated": 0}
            for v in ids
            if v in SERIES
        }

    async def cube(pid):
        return CUBES[pid], True

    async def latest(ids, n):
        return _set(
            [
                VectorSeries(
                    product_id=SERIES[v][0],
                    coordinate=SERIES[v][1],
                    vector_id=v,
                    observations=_rows(v)[-n:],
                )
                for v in ids
            ]
        )

    async def window(ids, start, end):
        lo, hi = date.fromisoformat(start), date.fromisoformat(end)
        return _set(
            [
                VectorSeries(
                    product_id=SERIES[v][0],
                    coordinate=SERIES[v][1],
                    vector_id=v,
                    observations=_rows(v, lo, hi),
                )
                for v in ids
            ]
        )

    async def describe(ids, empty, flags=None):
        return {
            v: SeriesContext(
                table_id="x",
                table_url="x",
                unit=SERIES[v][3],
                scale={0: "units", 3: "thousands", 6: "millions"}[SERIES[v][2]],
            )
            for v in ids
        }, None

    async def codes():
        return {
            "survey": [
                {"surveyCode": "5200", "surveyEn": "Canadian Income Survey", "surveyFr": "ECR"}
            ]
        }, True

    async def by_coord(pid, coordinate):
        found = next(v for v, s in SERIES.items() if str(s[0]) in str(pid).replace("-", ""))
        return SimpleNamespace(vector_id=found)

    monkeypatch.setattr(context, "series_info_raw", infos)
    monkeypatch.setattr(context, "describe_vectors", describe)
    monkeypatch.setattr(wds, "cube_metadata_raw", cube)
    monkeypatch.setattr(wds, "get_data_from_vectors_and_latest_n_periods", latest)
    monkeypatch.setattr(wds, "get_data_from_vector_by_reference_period_range", window)
    monkeypatch.setattr(wds, "_code_sets_raw", codes)
    monkeypatch.setattr(wds, "get_series_info_from_cube_pid_coord", by_coord)


async def _check(question: str, *figures: dict, summed: bool = False, lang: str = "en"):
    result = await client.check_answer(question, [CitedFigure(**f) for f in figures], summed, lang)
    return [(p.figure, p.check) for p in result.problems], result


async def test_a_correct_answer_returns_nothing():
    problems, result = await _check(
        "What is Canada's unemployment rate?",
        {"value": 6.5, "unit": "percent", "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == []
    assert result.checked == 1


async def test_rounding_to_the_cited_precision_is_not_an_error():
    problems, _ = await _check(
        "What is Canada's unemployment rate?",
        {"value": 7, "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == []


async def test_wrong_value_and_stale_period():
    problems, result = await _check(
        "What is Canada's unemployment rate?",
        {"value": 6.9, "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == [(0, "value")]
    assert "is 6.5, not 6.9" in result.problems[0].problem
    problems, result = await _check(
        "What is Canada's unemployment rate?",
        {"value": 6.4, "period": "2026-08", "vector_id": 2062815},
    )
    assert problems == [(0, "newer_period")]
    assert result.problems[0].problem == "A newer period is published: 2026-09 (6.5)."


async def test_a_question_naming_the_year_is_not_stale():
    problems, _ = await _check(
        "What was Canada's unemployment rate in August 2026?",
        {"value": 6.4, "period": "2026-08", "vector_id": 2062815},
    )
    assert problems == []


async def test_missed_scale_factor_and_declared_scale():
    problems, result = await _check(
        "How many people are employed in Canada?",
        {"value": 21104.8, "unit": "people", "period": "2026-09", "vector_id": 2062811},
    )
    assert problems == [(0, "scale")]
    assert "21,104,800" in result.problems[0].fix
    problems, _ = await _check(
        "How many people are employed in Canada?",
        {"value": 21.1, "unit": "million people", "period": "2026-09", "vector_id": 2062811},
    )
    assert problems == []


async def test_geography_mismatch_offers_the_right_member():
    problems, result = await _check(
        "What is the unemployment rate in Alberta?",
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == [(0, "geography")]
    assert "coordinate 10.7.0.0.0.1 (Alberta)" in result.problems[0].fix


async def test_a_first_dimension_with_geo_levels_is_the_geography(monkeypatch):
    # 37-10-0030 names its first dimension "Province of study" (read live 2026-12-26).
    places = LFS["dimension"][0]
    study = {
        **places,
        "dimensionNameEn": "Province of study",
        "member": [
            {**m, "geoLevel": 0 if m["memberNameEn"] == "Canada" else 2} for m in places["member"]
        ],
    }
    monkeypatch.setitem(CUBES, 14100287, {**LFS, "dimension": [study, *LFS["dimension"][1:]]})
    problems, _ = await _check(
        "What is the unemployment rate in Alberta?",
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == [(0, "geography")]


async def test_not_published_gives_the_access_ladder():
    problems, result = await _check(
        "What is the poverty rate for persons with disabilities in Alberta?",
        {"value": 13.0, "period": "2024", "product_id": "11-10-0090", "coordinate": "1"},
    )
    assert problems == [(0, "not_published")]
    fix = result.problems[0].fix
    assert "72M0003X" in fix and "no disability variable" in fix
    for words in ("custom tabulation", "RTRA", "RDC", "MapleStats cannot run them"):
        assert words in fix
    assert "statcan_surveys_search_rdc_holdings" in fix
    # 11-10-0090 lacks Alberta for every question, but only disability poverty
    # is known to be published nowhere else: low income is looked for in other tables.
    problems, other = await _check(
        "What is the low income rate in Alberta?",
        {"value": 13.0, "period": "2024", "product_id": "11-10-0090", "coordinate": "1"},
    )
    assert problems == [(0, "geography")]
    assert "has no Alberta member" in other.problems[0].problem
    assert "wds_search_cubes" in other.problems[0].fix
    assert "custom tabulation" not in other.problems[0].fix
    _, french = await _check(
        "Taux de pauvreté des personnes handicapées en Alberta ?",
        {"value": 13.0, "period": "2024", "product_id": "11-10-0090", "coordinate": "1"},
        lang="fr",
    )
    assert "totalisation personnalisée" in french.problems[0].fix


async def test_known_unpublished_without_a_pumf_gap_points_to_the_codebook(monkeypatch):
    monkeypatch.setattr(client, "_KNOWN_UNPUBLISHED", {11100090: re.compile("low income")})
    problems, result = await _check(
        "What is the low income rate in Alberta?",
        {"value": 13.0, "period": "2024", "product_id": "11-10-0090", "coordinate": "1"},
    )
    assert problems == [(0, "not_published")]
    assert "statcan_pumf_get_codebook" in result.problems[0].fix


async def test_a_place_another_table_has_is_not_called_unpublished():
    # 14-10-0287 has no Toronto: 14-10-0459/0460 do (rule lfs-subprovincial-moving-averages).
    problems, result = await _check(
        "Unemployment rate in Toronto?",
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == [(0, "geography")]
    problem = result.problems[0]
    assert "Table 14-10-0287 has no Toronto member." in problem.problem
    query = "wds_search_cubes 'Labour force characteristics census metropolitan area'"
    assert query in problem.fix
    assert "14-10-0459" in problem.fix and "lfs-subprovincial-moving-averages" in problem.fix
    for words in ("custom tabulation", "RTRA", "not published and label"):
        assert words not in problem.fix


async def test_canadian_in_the_question_does_not_add_canada():
    problems, result = await _check(
        "What are the average weekly earnings of Canadian workers in Alberta?",
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == [(0, "geography")]
    assert "(Alberta)" in result.problems[0].fix
    problems, _ = await _check(
        "What is the unemployment rate for Canadians?",
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == []


async def test_each_figure_is_judged_against_its_own_place():
    question = "Unemployment rate in Ontario and employment in Toronto?"
    problems, result = await _check(
        question,
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815, "geography": "Canada"},
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815, "geography": "Toronto"},
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == [(1, "geography"), (2, "geography")]
    labelled, unlabelled = result.problems
    assert "labelled Toronto" in labelled.problem and "no Toronto member" in labelled.problem
    assert "Toronto" in unlabelled.problem and "Ontario" in unlabelled.problem
    assert "coordinate 7.7.0.0.0.1 (Ontario)" in unlabelled.fix
    assert "wds_search_cubes" in unlabelled.fix


async def test_quality_flags():
    problems, _ = await _check(
        "Poverty rate in 2024", {"value": 4.7, "period": "2024", "vector_id": 2}
    )
    assert problems == [(0, "quality_flag")]
    problems, result = await _check(
        "Poverty rate in 2024", {"value": 4.0, "period": "2024", "vector_id": 3}
    )
    assert problems == [(0, "quality_flag")]
    assert "too unreliable" in result.problems[0].problem


async def test_unadjusted_monthly_series():
    problems, result = await _check(
        "Canada's merchandise exports last month?",
        {"value": 73.8, "unit": "billion dollars", "period": "2026-08", "vector_id": 87008868},
    )
    assert problems == [(0, "seasonal_adjustment")]
    assert "1.0.0.2" in result.problems[0].fix
    problems, _ = await _check(
        "Exports, unadjusted, last month?",
        {"value": 73.8, "unit": "billion dollars", "period": "2026-08", "vector_id": 87008868},
    )
    assert problems == []


async def test_surveys_a_rule_says_not_to_compare():
    problems, result = await _check(
        "LFS vs SEPH employment",
        {"value": 21.1, "unit": "million", "period": "2026-09", "vector_id": 2062811},
        {"value": 18368488, "period": "2026-08", "vector_id": 9},
    )
    assert (None, "fitness_rule") in problems
    rule = next(p for p in result.problems if p.check == "fitness_rule")
    assert "lfs-vs-seph" in rule.fix and len(rule.problem) < 120


async def test_figure_without_source_and_bad_input():
    # Another source (CMHC rent) is not a problem to fix: a note says it was not checked.
    problems, result = await _check("Rent in Toronto?", {"value": 2500, "unit": "dollars"})
    assert problems == []
    assert result.checked == 0
    assert result.notes == [
        "Figure 0 not checked: check_answer covers StatCan and Bank of Canada figures."
    ]
    problems, _ = await _check("x", {"value": "abc", "vector_id": 2062815})
    assert problems == [(0, "value")]
    with pytest.raises(InvalidInput):
        await client.check_answer("x", [], False, "en")
    with pytest.raises(InvalidInput):
        await client.check_answer(" ", [CitedFigure(vector_id=1)], False, "en")


async def test_bank_of_canada_series(monkeypatch):
    async def observations(names, start_date=None, end_date=None, recent=None, lang="en"):
        rows = [
            SimpleNamespace(ref_date=date(2026, 10, 1), values={"FXUSDCAD": 1.4243}),
            SimpleNamespace(ref_date=date(2026, 11, 2), values={"FXUSDCAD": 1.3978}),
        ]
        if recent:
            rows = rows[-recent:]
        if start_date:
            rows = [r for r in rows if start_date <= r.ref_date.isoformat() <= str(end_date)]
        return SimpleNamespace(observations=rows)

    monkeypatch.setattr(client.boc, "get_observations", observations)
    problems, _ = await _check(
        "USD/CAD today?", {"value": 1.3978, "period": "2026-11-02", "boc_series": "FXUSDCAD"}
    )
    assert problems == []
    problems, _ = await _check(
        "USD/CAD today?", {"value": 1.30, "period": "2026-10-01", "boc_series": "FXUSDCAD"}
    )
    assert problems == [(0, "value"), (0, "newer_period")]
    # Without a period the value is compared with the latest observation.
    problems, _ = await _check("USD/CAD today?", {"value": 9.75, "boc_series": "FXUSDCAD"})
    assert problems == [(0, "value")]
    problems, _ = await _check("USD/CAD today?", {"value": 1.3978, "boc_series": "FXUSDCAD"})
    assert problems == []
    problems, _ = await _check(
        "USD/CAD today?", {"value": 1.3978, "period": "late 2026", "boc_series": "FXUSDCAD"}
    )
    assert problems == [(0, "period")]


async def test_bank_of_canada_outage_is_noted(monkeypatch):
    calls = []

    async def observations(names, start_date=None, end_date=None, recent=None, lang="en"):
        calls.append(start_date)
        if start_date:
            raise UpstreamUnavailable("Valet is down.")
        return SimpleNamespace(
            observations=[SimpleNamespace(ref_date=date(2026, 11, 2), values={"FXUSDCAD": 1.4})]
        )

    monkeypatch.setattr(client.boc, "get_observations", observations)
    problems, result = await _check(
        "USD/CAD?", {"value": 9.0, "period": "2026-10-01", "boc_series": "FXUSDCAD"}
    )
    assert problems == []
    assert any("not re-read" in note for note in result.notes)
    assert result.checked == 0


async def test_a_not_re_read_note_names_its_source_in_the_language_asked(monkeypatch):
    """The French note carried the English source names ("Statistics Canada WDS")."""

    async def down(ids, start, end):
        raise UpstreamUnavailable("WDS is down.")

    monkeypatch.setattr(wds, "get_data_from_vector_by_reference_period_range", down)
    _, wds_result = await _check(
        "Quel est le taux de chômage du Canada ?",
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
        lang="fr",
    )
    (note,) = wds_result.notes
    assert "non relu" in note and "Statistique Canada" in note
    assert "Statistics Canada" not in note

    async def observations(names, start_date=None, end_date=None, recent=None, lang="en"):
        if start_date:
            raise UpstreamUnavailable("Valet is down.")
        return SimpleNamespace(
            observations=[SimpleNamespace(ref_date=date(2026, 11, 2), values={"FXUSDCAD": 1.4})]
        )

    monkeypatch.setattr(client.boc, "get_observations", observations)
    _, boc_result = await _check(
        "USD/CAD ?",
        {"value": 9.0, "period": "2026-10-01", "boc_series": "FXUSDCAD"},
        lang="fr",
    )
    (note,) = boc_result.notes
    assert "Banque du Canada" in note and "Bank of Canada" not in note
    # English keeps the English names.
    _, english = await _check(
        "USD/CAD?", {"value": 9.0, "period": "2026-10-01", "boc_series": "FXUSDCAD"}
    )
    assert "Bank of Canada Valet did not answer" in english.notes[0]


async def test_whole_numbers_are_precise_to_the_unit():
    # 170 means 169.5 to 170.5: trailing zeros of a whole number are not rounding.
    def wrong(value, published, unit=None):
        figure = CitedFigure(value=value, unit=unit)
        return client._value_problems(0, figure, published, 1, None, "2024", None, "en")

    assert wrong(170, 174.9) and wrong(1000, 1400) and wrong(20000, 24000)
    assert not wrong(170, 169.8) and not wrong(170, 170.0)
    assert wrong("170.0", 169.8) and not wrong("170.0", 170.04)
    assert not wrong("6.50", 6.5) and wrong("6.50", 6.54)
    # A scale word does not widen the match beyond 5% of the value.
    assert wrong(2, 2.4e6, "million") and not wrong(2, 2.05e6, "million")
    assert not wrong(2.06, 2_056_453e6, "trillion dollars")
    problems, _ = await _check(
        "How many people are employed in Canada?",
        {"value": 20000, "unit": "thousands of persons", "period": "2026-09", "vector_id": 2062811},
    )
    assert problems == [(0, "value")]
    problems, _ = await _check(
        "How many people are employed in Canada?",
        {"value": "21,104.8", "unit": "thousands", "period": "2026-09", "vector_id": 2062811},
    )
    assert problems == []


def test_number_text_and_scale_words_by_language():
    assert client._number("2,06", "fr") == (2.06, 0.01)
    assert client._number("2,056", "en") == (2056.0, 1.0)
    assert client._number("1 234,5", "fr") == (1234.5, 0.1)
    assert client._number(6.5, "en") == (6.5, 0.1)
    with pytest.raises(ValueError):
        client._number("n/a", "en")
    assert client._scale_word("billion dollars", "en") == 1e9
    assert client._scale_word("billions de dollars", "fr") == 1e12
    assert client._scale_word("milliards de dollars", "fr") == 1e9
    assert client._scale_word("milliers de milliards", "fr") == 1e12
    assert client._scale_word("billions de milliards", "fr") == 1e21
    assert client._scale_word("M$", "fr") == 1e6
    assert client._scale_word("$M", "en") == 1e6
    assert client._scale_word("m", "en") is None
    assert client._scale_word("km", "en") is None


async def test_french_billion_is_ten_to_the_twelfth():
    problems, _ = await _check(
        "PIB du Canada au deuxième trimestre 2026 ?",
        {
            "value": "3,44",
            "unit": "billions de dollars",
            "period": "2026-Q2",
            "vector_id": 62305783,
        },
        lang="fr",
    )
    assert problems == []
    problems, _ = await _check(
        "Canada's GDP in 2026-Q2?",
        {"value": 3.44, "unit": "trillion dollars", "period": "2026-Q2", "vector_id": 62305783},
    )
    assert problems == []


async def test_a_year_cited_for_a_monthly_series_is_the_year():
    problems, result = await _check(
        "CPI in 2024?", {"value": 999, "period": "2024", "vector_id": 41690973}
    )
    assert problems == [(0, "value")]
    assert result.problems[0].problem == (
        "The 2024 average of the 12 published values (158.3 to 162.1) is 160.9, not 999."
    )
    assert "average of 12 values" in result.problems[0].fix
    problems, _ = await _check(
        "CPI in 2024?", {"value": 160.9, "period": "2024", "vector_id": 41690973}
    )
    assert problems == []
    problems, result = await _check(
        "CPI in 2024?", {"value": 161.2, "period": "2024", "vector_id": 41690973}
    )
    assert problems == [(0, "period")]
    assert result.problems[0].problem == (
        "161.2 is the value for 2024-12; the 2024 average is 160.9."
    )
    # The newer-period check works at the cited granularity: 2026 is newer than 2024.
    problems, result = await _check(
        "What is Canada's CPI?", {"value": 160.9, "period": "2024", "vector_id": 41690973}
    )
    assert problems == [(0, "newer_period")]
    assert "2026-09 (170)" in result.problems[0].problem


async def test_the_sum_of_twelve_rates_is_not_the_years_rate():
    # Twelve months at 6.0 (vector 12): 72 is their sum, not a rate.
    problems, _ = await _check(
        "Unemployment rate in 2024?",
        {"value": 72, "unit": "percent", "period": "2024", "vector_id": 12},
    )
    assert (0, "value") in problems


@pytest.mark.parametrize(
    ("unit", "series_unit", "title", "mode"),
    [
        ("percent change", "Rate", "Canada;Rate per 100,000 population", "unit"),
        ("taux", "Rate per 1,000 population", None, None),
        ("percent", "Rate", "Canada;Unemployment rate", None),
    ],
)
def test_a_rate_per_population_has_a_percent_change(unit, series_unit, title, mode):
    figure = CitedFigure(value=-2.0, unit=unit)
    assert client._percent_mode(figure, series_unit, "How did it change?", title) == mode


def _months(year: int, values: list[float]) -> list[ObservationRow]:
    return [
        ObservationRow(
            ref_period=date(year, month, 1),
            value=value,
            decimals=1,
            scalar_factor_code=0,
            symbol_code=0,
            status_code=0,
            security_level_code=0,
        )
        for month, value in enumerate(values, start=1)
    ]


def _coarse(cited, rows, label, frequency=6, lang="en", **kwargs):
    return client._coarse_value(
        0, CitedFigure(value=cited), rows, label, frequency, None, lang, **kwargs
    )


@pytest.fixture
def april_2026(monkeypatch):
    """Today is 2026-04-20: a series published to 2026-03 is still running."""
    monkeypatch.setattr(client, "_today", lambda: date(2026, 4, 20))


@pytest.mark.parametrize("cited", [162.0, 486])
def test_a_year_not_fully_published_is_not_compared_as_the_year(cited, april_2026):
    # Only January to March 2026, the latest months of the series: 162.0 is their
    # average and 486 their total, but neither is the 2026 figure.
    rows = _months(2026, [161.0, 162.0, 163.0])
    latest = date(2026, 3, 1)
    problems = _coarse(cited, rows, "2026", latest_day=latest)
    assert [p.check for p in problems] == ["period"]
    assert problems[0].problem == (
        "The published data cover only 3 of the 12 months of 2026 (to 2026-03): their "
        "average or total is a year-to-date figure, not the 2026 value."
    )
    assert "latest complete year" in problems[0].fix
    french = _coarse(cited, rows, "2026", lang="fr", latest_day=latest)
    assert "3 des 12 mois de 2026" in french[0].problem
    assert "la dernière année complète" in french[0].fix
    # A quarter of a monthly series needs its three months.
    quarter = _coarse(161.5, rows[:2], "2026-Q1", latest_day=date(2026, 2, 1))
    assert "2 of the 3 months of 2026-Q1" in quarter[0].problem
    assert "quarter-to-date" in quarter[0].problem
    # A complete year is compared as before.
    year = _months(2025, [float(v) for v in range(150, 162)])
    assert _coarse(155.5, year, "2025", latest_day=latest) == []
    # Daily data have no fixed count of periods: not checked for completeness.
    assert _coarse(162.0, rows, "2026", frequency=1, latest_day=latest) == []


def test_one_months_value_cited_for_a_partial_year_is_named_as_that_month(april_2026):
    rows = _months(2026, [161.0, 162.0, 163.0])
    problems = _coarse(163.0, rows, "2026", latest_day=date(2026, 3, 1))
    assert [p.check for p in problems] == ["period", "period"]
    assert "year-to-date" in problems[0].problem
    assert problems[1].problem == "163 is the value for 2026-03, not for 2026."
    assert problems[1].fix == "Cite it as 2026-03."
    french = _coarse(163.0, rows, "2026", lang="fr", latest_day=date(2026, 3, 1))
    assert french[1].problem == "163 est la valeur de 2026-03, pas de 2026."


def test_a_series_that_stopped_long_ago_is_not_year_to_date():
    # Monthly, ends 2015-06, cited for 2015: its last year is not running.
    rows = _months(2015, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    problems = _coarse(3.5, rows, "2015", latest_day=date(2015, 6, 1))
    assert "6 of the 12 months of 2015 (2015-01 to 2015-06)" in problems[0].problem
    assert "year-to-date" not in problems[0].problem


async def test_not_available_months_are_not_published(monkeypatch):
    # 2025: January to August published, September to December ".." (status 1). The
    # January-August average is not the 2025 figure.
    points = [(date(2025, m, 1), 100.0 + m, 0, 0) for m in range(1, 9)]
    points += [(date(2025, m, 1), None, 1, 0) for m in range(9, 13)]
    monkeypatch.setitem(SERIES, 13, (18100004, "2.2", 0, "2002=100", points))
    problems, result = await _check(
        "CPI in 2025?", {"value": 104.5, "period": "2025", "vector_id": 13}
    )
    assert problems == [(0, "period")]
    assert "8 of the 12 months of 2025" in result.problems[0].problem


async def test_one_month_of_a_monthly_bank_of_canada_series_is_a_partial_year(monkeypatch):
    days = [date(2026, 1, 1)]
    rates = [2.5]

    async def observations(names, start_date=None, end_date=None, recent=None, lang="en"):
        rows = [
            SimpleNamespace(ref_date=d, values={"MSERIES": v})
            for d, v in zip(days, rates, strict=True)
        ]
        if start_date:
            rows = [r for r in rows if start_date <= r.ref_date.isoformat() <= str(end_date)]
        # Valet's metadata.frequency, returned with the observations.
        series = {"MSERIES": SimpleNamespace(frequency="Monthly")}
        return SimpleNamespace(observations=rows[-recent:] if recent else rows, series=series)

    monkeypatch.setattr(client.boc, "get_observations", observations)
    question = "What was the 2026 average?"
    problems, result = await _check(
        question, {"value": 2.5, "period": "2026", "boc_series": "MSERIES"}
    )
    assert problems == [(0, "period")]
    assert "1 of the 12 months of 2026" in result.problems[0].problem
    # January and April only: counted in months (the metadata), not read as quarterly.
    days.append(date(2026, 4, 1))
    rates.append(2.7)
    problems, result = await _check(
        question, {"value": 2.6, "period": "2026", "boc_series": "MSERIES"}
    )
    assert "2 of the 12 months of 2026" in result.problems[0].problem


def test_a_wrong_value_for_a_partial_year_is_reported_too(april_2026):
    rows = _months(2026, [160.0, 160.0, 160.0])
    problems = _coarse(999, rows, "2026", latest_day=date(2026, 3, 1))
    assert [p.check for p in problems] == ["period", "value"]
    assert "year-to-date" in problems[0].problem and "999" in problems[1].problem


def test_a_complete_year_with_a_suppressed_month_is_not_year_to_date():
    # Twelve rows, May without a value (suppressed): the year is published; the flag
    # check reports May, not a year-to-date problem.
    year = _months(2025, [float(v) for v in range(150, 162)])
    published = [r.ref_period for r in year]
    with_values = [r for r in year if r.ref_period != date(2025, 5, 1)]
    # (1866 - 154) / 11 = 155.6, the average of the eleven published values.
    assert _coarse(155.6, with_values, "2025", published=published) == []


def test_a_series_that_starts_or_stops_inside_the_year_is_not_year_to_date():
    # Starts in October 2026 and is still published: not "to date" from January.
    started = [
        r for r in _months(2026, [float(v) for v in range(1, 13)]) if r.ref_period.month >= 10
    ]
    problems = _coarse(11.0, started, "2026", latest_day=date(2026, 12, 1))
    assert problems[0].problem == (
        "The published data cover only 3 of the 12 months of 2026 (2026-10 to 2026-12): "
        "their average or total is not the 2026 value."
    )
    assert "fully published" in problems[0].fix and "complete year" not in problems[0].fix
    # Terminated in March 2020: its last year is not running.
    stopped = _months(2020, [5.0, 6.0, 7.0])
    problems = _coarse(6.0, stopped, "2020", latest_day=date(2026, 9, 1))
    assert "2020-01 to 2020-03" in problems[0].problem
    assert "year-to-date" not in problems[0].problem
    french = _coarse(6.0, stopped, "2020", lang="fr", latest_day=date(2026, 9, 1))
    assert "(2020-01 à 2020-03)" in french[0].problem
    assert "entièrement publiée" in french[0].fix


async def test_a_quarterly_bank_of_canada_year_is_not_counted_in_months(monkeypatch):
    days = [date(2024, 1, 1), date(2024, 4, 1), date(2024, 7, 1), date(2024, 10, 1)]
    rates = [2.0, 3.0, 4.0, 5.0]

    async def observations(names, start_date=None, end_date=None, recent=None, lang="en"):
        rows = [
            SimpleNamespace(ref_date=d, values={"QSERIES": v})
            for d, v in zip(days, rates, strict=True)
        ]
        if start_date:
            rows = [r for r in rows if start_date <= r.ref_date.isoformat() <= str(end_date)]
        return SimpleNamespace(observations=rows[-recent:] if recent else rows)

    monkeypatch.setattr(client.boc, "get_observations", observations)
    question = "What was the 2024 average?"
    problems, _ = await _check(question, {"value": 3.5, "period": "2024", "boc_series": "QSERIES"})
    assert problems == []
    # Three quarters only would be a partial year, counted in quarters.
    days.pop()
    rates.pop()
    problems, result = await _check(
        question, {"value": 3.0, "period": "2024", "boc_series": "QSERIES"}
    )
    assert problems == [(0, "period")]
    assert "3 of the 4 quarters of 2024" in result.problems[0].problem


async def test_flags_are_read_for_every_month_of_a_cited_year():
    problems, result = await _check(
        "Unemployment rate in 2024", {"value": 6.0, "period": "2024", "vector_id": 12}
    )
    assert problems == [(0, "quality_flag")]
    assert "2024-03" in result.problems[0].problem


async def test_one_bad_vector_does_not_lose_the_others(monkeypatch):
    real = context.series_info_raw

    async def infos(ids):
        # WDS answers HTTP 500 for the whole batch when one id does not exist.
        if 999999999999 in ids:
            raise UpstreamUnavailable("getSeriesInfoFromVector failed with HTTP 500.")
        return await real(ids)

    monkeypatch.setattr(context, "series_info_raw", infos)
    problems, result = await _check(
        "What is Canada's unemployment rate?",
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
        {"value": 1, "period": "2026-09", "vector_id": 999999999999},
    )
    assert problems == [(1, "series")]
    assert result.checked == 1
    with pytest.raises(UpstreamUnavailable):
        await _check("x", {"value": 1, "vector_id": 999999999999})


QUEBEC_CPI = "What was the annual CPI inflation rate in Quebec in September 2026?"


def _cpi(value, unit: str | None = "percent", period="2026-09", vector_id=41691783) -> dict:
    return {
        "value": value,
        "unit": unit,
        "period": period,
        "geography": "Quebec",
        "vector_id": vector_id,
    }


async def test_a_percent_is_checked_against_the_change_of_an_index():
    # 167.7 / 162.6 = +3.1%: until 2026-11-03 the tool said "Use 167.7".
    problems, result = await _check(QUEBEC_CPI, _cpi(3.1))
    assert problems == [] and result.checked == 1
    # The one-month change (167.7 / 166.9 = +0.5%) matches too.
    problems, _ = await _check(QUEBEC_CPI, _cpi(0.5, "%"))
    assert problems == []
    problems, _ = await _check(
        "Taux d'inflation annuel au Québec en septembre 2026 ?",
        _cpi("3,1", "variation en pourcentage sur 12 mois"),
        lang="fr",
    )
    assert problems == []
    # No unit, but the question asks for a rate of inflation.
    problems, _ = await _check(QUEBEC_CPI, _cpi(3.1, None))
    assert problems == []


async def test_a_wrong_percent_quotes_the_change_never_the_level():
    problems, result = await _check(QUEBEC_CPI, _cpi(9.9))
    assert problems == [(0, "value")]
    problem = result.problems[0]
    assert problem.problem == (
        "The series is an index (2002=100), not a percent: its change to 2026-09 is 3.1% "
        "from 2025-09 (12 months) and 0.5% from 2026-08, not 9.9%."
    )
    assert problem.fix.startswith("Use 3.1% (or 0.5%)")
    assert "167.7" not in problem.problem + problem.fix
    _, french = await _check(QUEBEC_CPI, _cpi("9,9", "pourcentage"), lang="fr")
    shown = french.problems[0].model_copy()
    shown.problem, shown.fix = (t.replace("\xa0", " ") for t in (shown.problem, shown.fix))
    assert "3,1 % depuis 2025-09 (sur 12 mois)" in shown.problem
    assert shown.fix.startswith("Utilisez 3,1 % (ou 0,5 %)")
    # A level cited as a level is still read as a level.
    problems, _ = await _check(QUEBEC_CPI, _cpi(167.7, "index"))
    assert problems == []


async def test_a_percent_without_the_earlier_period_is_a_note():
    # 41690973 starts in 2024-01: neither 2023-01 nor 2023-12 is there.
    problems, result = await _check(
        "Canada's 12-month CPI change in January 2024?",
        _cpi(2.9, period="2024-01", vector_id=41690973) | {"geography": None},
    )
    assert problems == []
    assert any("2023-01" in note and "cannot be computed" in note for note in result.notes)


# A percent change "over one period" is over the series' own period: six months for a
# semi-annual series. The horizon used to come from how the period was written
# ("2026-01" read as a month), so the six-month change was never offered.
SEMI_QUESTION = "What was the six-month change in the semi-annual price index in January 2026?"


def _semi(value, period: str | None = "2026-01-01", unit="percent") -> dict:
    return {"value": value, "unit": unit, "period": period, "vector_id": 77}


async def test_a_semi_annual_percent_is_checked_over_its_own_period():
    # No period cited: the latest, 2026-01, against six months and twelve months back.
    problems, result = await _check(SEMI_QUESTION, _semi(2.0, None))
    assert problems == [] and result.checked == 1
    assert not any("cannot be computed" in note for note in result.notes)
    problems, _ = await _check(SEMI_QUESTION, _semi(5.0, None))
    assert problems == []


async def test_a_wrong_semi_annual_percent_quotes_both_horizons():
    problems, result = await _check(SEMI_QUESTION, _semi(9.9, None))
    assert problems == [(0, "value")]
    assert "2.0% from 2025-S2" in result.problems[0].problem
    assert "5.0% from 2025-S1 (12 months)" in result.problems[0].problem


async def test_a_day_cited_for_a_semi_annual_percent_is_checked_not_skipped():
    # 2026-01-01 is a day, so the series' own frequency gives the period: the check
    # used to stop with a note, because semi-annual was missing from its table.
    problems, result = await _check(SEMI_QUESTION, _semi(2.0))
    assert problems == []
    assert not any("not checked" in note for note in result.notes)
    problems, _ = await _check(SEMI_QUESTION, _semi(9.9))
    assert problems == [(0, "value")]


async def test_a_month_cited_for_a_semi_annual_percent_is_still_its_own_period():
    problems, _ = await _check(SEMI_QUESTION, _semi(2.0, "2026-01"))
    assert problems == []


BIMONTHLY_QUESTION = "What was the two-month change in the bi-monthly price index in January 2026?"


def _bimonthly(value, period: str | None = "2026-01") -> dict:
    return {"value": value, "unit": "percent", "period": period, "vector_id": 78}


async def test_a_bi_monthly_percent_is_checked_over_its_own_period():
    # A month cited for a bi-monthly series: one period back is two months, not one.
    problems, result = await _check(BIMONTHLY_QUESTION, _bimonthly(2.0))
    assert problems == [] and result.checked == 1
    assert not any("not checked" in note for note in result.notes)
    problems, result = await _check(BIMONTHLY_QUESTION, _bimonthly(9.9))
    assert problems == [(0, "value")]
    assert "2.0% from 2025-11" in result.problems[0].problem
    assert "4.0% from 2025-01 (12 months)" in result.problems[0].problem
    # No period cited: the latest, 2026-01, is read the same way.
    problems, _ = await _check(BIMONTHLY_QUESTION, _bimonthly(2.0, None))
    assert problems == []


async def test_a_percent_of_a_weekly_series_says_which_periods_are_supported():
    figure = {"value": 2.0, "unit": "percent", "period": "2026-01-05", "vector_id": 79}
    problems, result = await _check("Weekly change?", figure)
    assert problems == []
    (note,) = result.notes
    assert "monthly, bi-monthly, quarterly, semi-annual or annual periods only" in note
    _, french = await _check("Variation hebdomadaire ?", figure, lang="fr")
    assert "bimestrielles" in french.notes[0] and "semestrielles" in french.notes[0]


async def test_a_percent_series_is_compared_as_it_is():
    problems, result = await _check(
        "What is Canada's unemployment rate?",
        {"value": 6.9, "unit": "percent", "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == [(0, "value")]
    assert "is 6.5, not 6.9" in result.problems[0].problem


async def test_places_match_whole_names():
    problems, result = await _check(
        "Unemployment rate in Victoria?", {"value": 5.0, "period": "2026-09", "vector_id": 101}
    )
    assert problems == [(0, "geography")]
    assert "coordinate 2.1 (Victoria, British Columbia)" in result.problems[0].fix
    problems, _ = await _check(
        "Unemployment rate in Victoria?", {"value": 5.0, "period": "2026-09", "vector_id": 102}
    )
    assert problems == []
    problems, result = await _check(
        "Unemployment rate in London?", {"value": 5.0, "period": "2026-09", "vector_id": 103}
    )
    assert problems == [(0, "geography")]
    assert "coordinate 4.1 (London, Ontario)" in result.problems[0].fix
    problems, _ = await _check(
        "Unemployment rate in London?", {"value": 5.0, "period": "2026-09", "vector_id": 104}
    )
    assert problems == []


async def test_a_province_is_not_its_namesake_city():
    problems, result = await _check(
        "Unemployment rate in Quebec?", {"value": 5.0, "period": "2026-09", "vector_id": 105}
    )
    assert problems == [(0, "geography")]
    assert "coordinate 6.1 (Quebec)" in result.problems[0].fix
    problems, result = await _check(
        "Unemployment rate in Quebec City?", {"value": 5.0, "period": "2026-09", "vector_id": 106}
    )
    assert problems == [(0, "geography")]
    assert "coordinate 5.1 (Québec, Quebec)" in result.problems[0].fix


async def test_a_city_and_its_province_asks_for_the_city():
    assert client._asked_places("Unemployment rate in Victoria, BC?") == [("Victoria", "city")]
    assert client._asked_places("Unemployment in Quebec City, Quebec?") == [("Quebec City", "city")]
    question = "What is the unemployment rate in Victoria, BC?"
    problems, result = await _check(question, {"value": 5.0, "period": "2026-09", "vector_id": 107})
    assert problems == [(0, "geography")]
    assert "coordinate 2.1 (Victoria, British Columbia)" in result.problems[0].fix
    problems, _ = await _check(question, {"value": 5.0, "period": "2026-09", "vector_id": 102})
    assert problems == []
    # A label with the province is the city as well.
    problems, _ = await _check(
        "Unemployment rate?",
        {"value": 5.0, "period": "2026-09", "vector_id": 107, "geography": "Victoria, BC"},
    )
    assert problems == [(0, "geography")]


@pytest.mark.parametrize(
    ("question", "asked"),
    [
        # The French dotted province codes (places.DOTTED_CODES) only say which city is meant,
        # as "BC" does: until 2026-11-28 a province-wide figure passed for these.
        ("Population de Victoria, C.-B.", [("Victoria", "city")]),
        ("Unemployment rate in London (Ontario)", [("London (Ontario)", "city")]),
        # "N.-E." is nord-est, not Nova Scotia.
        ("Population du secteur N.-E. de Halifax", [("Halifax", "city")]),
    ],
)
def test_a_city_with_a_dotted_french_province_asks_for_the_city(question, asked):
    assert client._asked_places(question) == asked


def test_newer_period_compares_dates_not_labels():
    # As text, "2026-Q3" sorted after "2026-07" and was flagged as newer.
    assert client._newer(0, "2026-07", ("2026-Q3", 1.0), "x", "en") is None
    assert client._newer(0, "2026-06", ("2026-Q3", 1.0), "x", "en") is not None
    assert client._newer(0, "2026-09", ("2026-10", 1.0), "x", "en") is not None
    assert client._newer(0, "2026-10", ("2026-10", 1.0), "x", "en") is None


async def test_a_wds_outage_for_a_cited_period_is_unchecked_not_unpublished(monkeypatch):
    async def down(ids, start, end):
        raise UpstreamUnavailable("WDS is down.")

    monkeypatch.setattr(wds, "get_data_from_vector_by_reference_period_range", down)
    problems, result = await _check(
        "What is Canada's unemployment rate?",
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == []
    assert any("not re-read" in note for note in result.notes)

    async def missing(ids, start, end):
        raise NotFound("No data for that period.")

    monkeypatch.setattr(wds, "get_data_from_vector_by_reference_period_range", missing)
    problems, _ = await _check(
        "What is Canada's unemployment rate?",
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
    )
    assert problems == [(0, "period")]


async def test_a_wds_outage_for_the_earlier_period_of_a_percent_is_noted(monkeypatch):
    window = wds.get_data_from_vector_by_reference_period_range

    async def history_down(ids, start, end):
        if start < "2026-09-01":
            raise UpstreamUnavailable("WDS is down.")
        return await window(ids, start, end)

    monkeypatch.setattr(wds, "get_data_from_vector_by_reference_period_range", history_down)
    problems, result = await _check(QUEBEC_CPI, _cpi(9.9))
    assert problems == []
    assert any("not re-read" in note for note in result.notes)
    assert not any("cannot be computed" in note for note in result.notes)


async def test_a_wds_outage_resolving_a_coordinate_is_not_an_unknown_series(monkeypatch):
    async def down(pid, coordinate):
        raise UpstreamUnavailable("WDS is down.")

    monkeypatch.setattr(wds, "get_series_info_from_cube_pid_coord", down)
    problems, result = await _check(
        "What is Canada's unemployment rate?",
        {"value": 6.5, "period": "2026-09", "product_id": "14-10-0287", "coordinate": "1.7"},
    )
    assert problems == []
    assert any("not re-read" in note for note in result.notes)


async def test_missing_table_metadata_says_which_checks_were_skipped(monkeypatch):
    async def down(pid):
        raise UpstreamUnavailable("WDS is down.")

    monkeypatch.setattr(wds, "cube_metadata_raw", down)
    problems, result = await _check(
        "What is Alberta's unemployment rate?",
        {"value": 6.5, "period": "2026-09", "vector_id": 2062815},
    )
    assert (0, "geography") not in problems
    assert any("geography, seasonal adjustment and unit" in note for note in result.notes)


async def test_a_year_of_a_daily_rate_matches_its_average(monkeypatch):
    days = [date(2025, 1, 2), date(2025, 1, 3), date(2025, 12, 30), date(2025, 12, 31)]
    rates = [1.40, 1.38, 1.36, 1.34]

    async def observations(names, start_date=None, end_date=None, recent=None, lang="en"):
        rows = [
            SimpleNamespace(ref_date=d, values={"FXUSDCAD": v})
            for d, v in zip(days, rates, strict=True)
        ]
        if start_date:
            rows = [r for r in rows if start_date <= r.ref_date.isoformat() <= str(end_date)]
        return SimpleNamespace(observations=rows[-recent:] if recent else rows)

    monkeypatch.setattr(client.boc, "get_observations", observations)
    question = "What was the average USD/CAD rate in 2025?"
    problems, _ = await _check(
        question, {"value": 1.37, "period": "2025", "boc_series": "FXUSDCAD"}
    )
    assert problems == []
    # One day's value cited for the year is named as that day.
    problems, result = await _check(
        question, {"value": 1.34, "period": "2025", "boc_series": "FXUSDCAD"}
    )
    assert problems == [(0, "period")]
    assert "2025-12-31" in result.problems[0].problem
    problems, _ = await _check(
        question, {"value": 1.50, "period": "2025", "boc_series": "FXUSDCAD"}
    )
    assert problems == [(0, "value")]


def test_a_value_in_thousands_from_the_newer_period_names_both_mistakes():
    """Live 2026-11-15: Alberta employment cited as 2660 persons for 2026-09 is the
    2026-10 value (2,659.9 thousand); it was reported only as a wrong value."""
    figure = CitedFigure(value=2660, unit="persons")
    problems = client._value_problems(
        0, figure, 2684.2, 1000.0, "thousands", "2026-09", ("2026-10", 2659.9), "en"
    )
    assert [p.check for p in problems] == ["period"]
    assert "2026-10" in problems[0].problem and "2,659,900" in problems[0].problem
    # In thousands for the right period it is still a scale problem.
    figure = CitedFigure(value=2684.2, unit="persons")
    problems = client._value_problems(
        0, figure, 2684.2, 1000.0, "thousands", "2026-09", ("2026-10", 2659.9), "en"
    )
    assert [p.check for p in problems] == ["scale"]


async def test_a_label_in_french_or_shortened_is_the_same_place(monkeypatch):
    # Until 2026-12-25 "Colombie-Britannique" on a British Columbia figure was a mistake.
    member = {"memberId": 7, "memberNameEn": "British Columbia"}
    member["memberNameFr"] = "Colombie-Britannique"
    canada = {"memberId": 1, "memberNameEn": "Canada", "memberNameFr": "Canada"}
    dim = {
        "dimensionPositionId": 1,
        "dimensionNameEn": "Geography",
        "member": [canada, member],
    }
    cube = {**LFS, "dimension": [dim]}
    for label in ("Colombie-Britannique", "British Columbia", "B.C.", "BC", "C.-B."):
        ctx: Any = SimpleNamespace(
            cube=cube,
            product_id=14100287,
            coordinate="7.0.0.0.0.0.0.0.0.0",
            figure=SimpleNamespace(geography=label),
        )
        monkeypatch.setattr(client, "_geography", lambda _: (dim, member))
        assert await client._check_geography(ctx, "Taux de chômage", "en") == [], label
