from __future__ import annotations

from maplestats_mcp.modules.statcan.sdg import client, constants

_CANADA_BASE = constants.FRAMEWORK_BASE_URLS["canada"]
_GLOBAL_BASE = constants.FRAMEWORK_BASE_URLS["global"]


_INDEX_JSON = {
    "12-1-1": {
        "goal_number": "12",
        "target_number": "12.1",
        "indicator_name": "Proportion of new light duty vehicle registrations that are zero-emission",
        "reporting_status": "complete",
    },
    "8-3-1": {
        "goal_number": "8",
        "target_number": "8.3",
        "indicator_name": "Proportion of informal employment",
        "reporting_status": "complete",
    },
}

_META_JSON = {
    "goal_number": "12",
    "target_number": "12.1",
    "indicator_name": "Proportion of new light duty vehicle registrations that are zero-emission",
    "national_indicator_description": "Measures zero-emission vehicle registrations.",
    "computation_units": "Percentage",
    "reporting_status": "complete",
    "published": True,
    "source_url_1": "https://doi.org/10.25318/2010002101-eng",
    "source_organisation_1": "Statistics Canada",
    "source_url_text_1": "Table 20-10-0021-01",
    "source_periodicity_1": "Annual",
}


_DATA_JSON = {
    "Year": [2021, 2022],
    "Geography": [None, "Ontario"],
    "Value": [0.37, 0.63],
}


async def test_search_indicators_filters_by_name(httpx_mock):
    httpx_mock.add_response(url=f"{_CANADA_BASE}/en/meta/all.json", json=_INDEX_JSON)
    result = await client.search_indicators("canada", "informal")
    assert result.total_matched == 1
    assert result.indicators[0].code == "8-3-1"


async def test_search_indicators_global_uses_global_base_url(httpx_mock):
    httpx_mock.add_response(url=f"{_GLOBAL_BASE}/en/meta/all.json", json=_INDEX_JSON)
    result = await client.search_indicators("global")
    assert result.framework == "global"


async def test_get_indicator_metadata_parses_canadian_fields(httpx_mock):
    httpx_mock.add_response(url=f"{_CANADA_BASE}/en/meta/12-1-1.json", json=_META_JSON)
    result = await client.get_indicator_metadata("canada", "12-1-1")
    assert result.description == "Measures zero-emission vehicle registrations."
    assert result.published is True
    assert len(result.sources) == 1
    assert result.sources[0].organisation == "Statistics Canada"


async def test_get_indicator_data_reshapes_columns_to_observations(httpx_mock):
    httpx_mock.add_response(url=f"{_CANADA_BASE}/en/meta/12-1-1.json", json=_META_JSON)
    httpx_mock.add_response(url=f"{_CANADA_BASE}/en/data/12-1-1.json", json=_DATA_JSON)
    result = await client.get_indicator_data("canada", "12-1-1")
    # The data file names neither what is measured nor its unit.
    assert result.indicator_name == _META_JSON["indicator_name"]
    assert result.units == _META_JSON["computation_units"]
    assert result.returned_count == 2
    first, second = result.observations
    assert first.year == 2021
    assert first.value == 0.37
    assert first.disaggregations == {}
    assert second.disaggregations == {"Geography": "Ontario"}


async def test_get_indicator_data_without_its_metadata(httpx_mock):
    httpx_mock.add_response(url=f"{_CANADA_BASE}/en/meta/12-1-1.json", status_code=404)
    httpx_mock.add_response(url=f"{_CANADA_BASE}/en/data/12-1-1.json", json=_DATA_JSON)
    result = await client.get_indicator_data("canada", "12-1-1")
    assert result.observations and result.units is None
    assert "statcan_sdg_get_indicator_metadata" in (result.provenance.limits or "")


async def test_filtered_indicator_with_no_upstream_data(httpx_mock):
    httpx_mock.add_response(url=f"{_GLOBAL_BASE}/en/meta/1-1-1.json", json=_META_JSON)
    httpx_mock.add_response(url=f"{_GLOBAL_BASE}/en/data/1-1-1.json", json=[])
    result = await client.get_indicator_data("global", "1-1-1", filters={"Geography": "Canada"})
    assert result.total_matched == 0
    assert "no observations" in (result.provenance.limits or "")
    assert "could not be checked" in (result.provenance.limits or "")
