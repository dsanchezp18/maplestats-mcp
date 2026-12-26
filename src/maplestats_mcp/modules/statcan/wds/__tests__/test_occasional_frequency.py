"""Occasional tables: quarterly population is "Occasional Daily" (code 21) in WDS.

The values are v1's (Canada, 17-10-0009), read live on 2026-12-26.
"""

from __future__ import annotations

import json
import re
from datetime import date

import httpx
import pytest

from maplestats_mcp.modules.statcan.wds import client, constants, context, tools, transforms

POPULATION = [
    ("2024-01-01", 40670178.0),
    ("2024-04-01", 40912561.0),
    ("2024-07-01", 41162593.0),
    ("2024-10-01", 41373096.0),
    ("2025-01-01", 41435888.0),
    ("2025-04-01", 41495432.0),
    ("2025-07-01", 41608982.0),
    ("2025-10-01", 41723923.0),
    ("2026-01-01", 41716698.0),
    ("2026-04-01", 41718064.0),
    ("2026-07-01", 41798407.0),
    ("2026-10-01", 41859936.0),
]
COORDINATE = "1.0.0.0.0.0.0.0.0.0"
CUBE = {
    "productId": "17100009",
    "cubeTitleEn": "Population estimates, quarterly",
    "cubeTitleFr": "Estimations de la population, trimestrielles",
    "cubeStartDate": "1946-01-01",
    "cubeEndDate": "2026-10-01",
    "frequencyCode": 21,
    "dimension": [
        {
            "dimensionPositionId": 1,
            "dimensionNameEn": "Geography",
            "member": [{"memberId": 1, "memberNameEn": "Canada", "memberNameFr": "Canada"}],
        }
    ],
}
INFO = {
    "responseStatusCode": 0,
    "productId": 17100009,
    "coordinate": COORDINATE,
    "vectorId": 1,
    "frequencyCode": 21,
    "scalarFactorCode": 0,
    "decimals": 0,
    "memberUomCode": 249,
}
CODES = {
    "frequency": [
        {"frequencyCode": 9, "frequencyDescEn": "Quarterly", "frequencyDescFr": "Trimestrielle"},
        {
            "frequencyCode": 21,
            "frequencyDescEn": "Occasional Daily",
            "frequencyDescFr": "Occasionnelle quotidienne",
        },
    ],
}


def _fn(t):
    return getattr(t, "fn", t)


def _data(points):
    rows = [
        {
            "refPer": day,
            "value": value,
            "decimals": 0,
            "scalarFactorCode": 0,
            "symbolCode": 0,
            "statusCode": 0,
            "securityLevelCode": 0,
        }
        for day, value in points
    ]
    return httpx.Response(
        200, json=[{"status": "SUCCESS", "object": {**INFO, "vectorDataPoint": rows}}]
    )


@pytest.fixture
def wds(httpx_mock):
    """WDS answering each request with exactly the periods it asks for."""

    def latest(request):
        return _data(POPULATION[-json.loads(request.content)[0]["latestN"] :])

    def by_range(request):
        first = request.url.params["startRefPeriod"]
        last = request.url.params["endReferencePeriod"]
        return _data([(d, v) for d, v in POPULATION if first <= d <= last])

    base = constants.BASE_URL
    kw = {"is_reusable": True, "is_optional": True}
    for method in (
        "getDataFromVectorsAndLatestNPeriods",
        "getDataFromCubePidCoordAndLatestNPeriods",
    ):
        httpx_mock.add_callback(latest, url=f"{base}{method}", **kw)
    httpx_mock.add_callback(
        by_range,
        url=re.compile(".*getDataFromVectorByReferencePeriodRange.*"),
        **kw,
    )
    httpx_mock.add_response(
        url=f"{base}getSeriesInfoFromVector", json=[{"status": "SUCCESS", "object": INFO}], **kw
    )
    httpx_mock.add_response(
        url=f"{base}getCubeMetadata", json=[{"status": "SUCCESS", "object": CUBE}], **kw
    )


async def test_yoy_of_quarterly_population_by_coordinate(wds):
    result = await _fn(tools.wds_get_data_from_cube_coord)(
        17100009, "1", latest_n=4, transform="yoy_pct_change"
    )
    assert result.transformed is not None
    assert [(p.period, round(p.value or 0, 2)) for p in result.transformed.points] == [
        ("2026-Q1", 0.68),
        ("2026-Q2", 0.54),
        ("2026-Q3", 0.46),
        ("2026-Q4", 0.33),
    ]
    assert len(result.observations) == 4


async def test_yoy_of_the_latest_quarter_by_vector(wds):
    result = await _fn(tools.wds_get_data_from_vectors)([1], latest_n=1, transform="yoy_pct_change")
    computed = result.series[0].transformed
    assert computed is not None
    assert [(p.period, round(p.value or 0, 3)) for p in computed.points] == [("2026-Q4", 0.326)]


async def test_annual_end_of_period_reaches_back_enough(wds):
    result = await _fn(tools.wds_get_data_from_cube_coord)(
        17100009,
        "1",
        latest_n=2,
        transform="yoy_pct_change",
        frequency="annual",
        aggregation="end_of_period",
    )
    assert result.transformed is not None
    assert [(p.period, round(p.value or 0, 3)) for p in result.transformed.points] == [
        ("2025", 0.848),
        ("2026", 0.326),
    ]


async def test_range_starts_a_year_earlier(wds):
    result = await _fn(tools.wds_get_data_by_reference_period_range)(
        [1], "2026-01", "2026-10", transform="yoy_pct_change"
    )
    computed = result.series[0].transformed
    assert computed is not None
    assert [round(p.value or 0, 2) for p in computed.points] == [0.68, 0.54, 0.46, 0.33]
    assert computed.notes == []


async def test_a_lag_before_the_first_period_is_named(wds):
    result = await _fn(tools.wds_get_data_by_reference_period_range)(
        [1], "2024-07", "2025-01", transform="yoy_pct_change"
    )
    computed = result.series[0].transformed
    assert computed is not None
    assert [p.value is None for p in computed.points] == [True, True, False]
    (note,) = computed.notes
    assert note.startswith("No change for 2024-Q3, 2024-Q4 (left null)") and "2024-01-01" in note


async def test_the_series_is_called_quarterly(wds, monkeypatch):
    async def code_sets():
        return CODES, True

    monkeypatch.setattr(client, "_code_sets_raw", code_sets)
    result = await _fn(tools.wds_get_data_from_vectors)([1], latest_n=1)
    described = result.series[0].context
    assert described is not None and described.frequency == "Quarterly"
    assert any("'Occasional Daily' (code 21)" in n for n in described.notes)
    french = await _fn(tools.wds_get_data_from_vectors)([1], latest_n=1, lang="fr")
    assert french.series[0].context is not None
    assert french.series[0].context.frequency == "Trimestrielle"


def test_a_frequency_that_cannot_be_told_says_whose_label_it_is():
    client.use_lang("en")
    cube = {"cubeTitleEn": "Something else"}
    label, note = context.frequency_text(CODES, 21, cube, [], "en")
    assert label == "Occasional Daily" and note is not None and "not the spacing" in note
    # The dates give it when the title does not.
    days = [date.fromisoformat(d) for d, _ in POPULATION]
    assert context.frequency_text(CODES, 21, cube, days, "en")[0] == "Quarterly"
    assert context.frequency_text(CODES, 9, cube, [], "en") == ("Quarterly", None)


def test_title_gives_the_spacing_only_at_its_end():
    assert transforms.table_ppy(CUBE) == 4
    assert transforms.table_ppy({"frequencyCode": 12, "cubeTitleEn": "X, quarterly"}) == 1
    assert transforms.title_ppy("Annual admissions to shelters") is None
