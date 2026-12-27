"""WDS behaviour reproduced from live responses captured 2026-10-02.

Every payload below is the shape the real service sent (status codes, JSON
bodies, header-free 404s), so these tests fail on the bugs the live review
found, not just on assumptions the code shares with its mocks.
"""

from __future__ import annotations

import json

import pytest

from maplestats_mcp.modules.statcan.wds import client, constants
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
)

BASE = constants.BASE_URL

# getSeriesInfoFromCubePidCoord for 18100004 / 2.2 (live).
SERIES_INFO_OK = [
    {
        "status": "SUCCESS",
        "object": {
            "responseStatusCode": 0,
            "productId": 18100004,
            "coordinate": "2.2.0.0.0.0.0.0.0.0",
            "vectorId": 41690973,
            "frequencyCode": 6,
            "scalarFactorCode": 0,
            "decimals": 1,
            "terminated": 0,
            "SeriesTitleEn": "Canada;All-items",
            "SeriesTitleFr": "Canada;Ensemble",
            "memberUomCode": 17,
        },
    }
]

# getChangedSeriesDataFromVector for a vector that did not change (live: HTTP 404).
NO_CHANGE_404 = {"message": "No changed data found for vector(s). Error code = 3"}


@pytest.fixture(autouse=True)
def _no_rebuild(request, monkeypatch):
    """The link tests mock the link alone; the WDS rebuild has its own tests
    (test_table_rebuild.py)."""
    if "download_link" in request.node.name:

        async def none(*args):
            return None, []

        monkeypatch.setattr(client, "_rebuild", none)


def _cube(pid: int, cansim: str, en: str, fr: str = "") -> dict:
    return {
        "productId": pid,
        "cansimId": cansim,
        "cubeTitleEn": en,
        "cubeTitleFr": fr or en,
        "cubeStartDate": "1914-01-01T05:00:00Z",
        "cubeEndDate": "2026-08-01T04:00:00Z",
        "releaseTime": "2026-09-14T12:30:00Z",
        "archived": "2",
        "subjectCode": ["18"],
        "surveyCode": None,
        "frequencyCode": 6,
    }


CUBES = [
    _cube(
        18100004,
        "326-0020",
        "Consumer Price Index, monthly, not seasonally adjusted",
        "Indice des prix à la consommation mensuel, non désaisonnalisé",
    ),
    _cube(
        18100259,
        "326-8023",
        "Historical (real-time) releases of Consumer Price Index (CPI) statistics, "
        "measures of core inflation",
    ),
    _cube(36100431, "", "Vintages of releases of gross domestic product, expenditure-based"),
    _cube(
        14100287,
        "282-0087",
        "Labour force characteristics, monthly, seasonally adjusted",
        "Caractéristiques de la population active, mensuel, désaisonnalisé",
    ),
]


def _mock_cubes(httpx_mock) -> None:
    httpx_mock.add_response(url=f"{BASE}getAllCubesListLite", json=CUBES)


# H1 ---------------------------------------------------------------------


async def test_changed_data_by_coordinate_goes_through_the_vector_endpoint(httpx_mock):
    """Live: {"productId": 18100004, "coordinate": "2.2"} sent to
    getChangedSeriesDataFromCubePidCoord returned vector 74740 of table 23100066.
    The coordinate is now resolved to its vector, so another table's series
    cannot come back; an unchanged series is NotFound."""
    httpx_mock.add_response(url=f"{BASE}getSeriesInfoFromCubePidCoord", json=SERIES_INFO_OK)
    httpx_mock.add_response(
        url=f"{BASE}getChangedSeriesDataFromVector", status_code=404, json=NO_CHANGE_404
    )
    with pytest.raises(NotFound, match="No changed data found"):
        await client.get_changed_series_data_from_cube_pid_coord(18100004, "2.2")
    called = [r.url.path.rsplit("/", 1)[-1] for r in httpx_mock.get_requests()]
    assert called == ["getSeriesInfoFromCubePidCoord", "getChangedSeriesDataFromVector"]
    sent = json.loads(httpx_mock.get_requests()[1].content)
    assert sent == [{"vectorId": 41690973}]


# M1 ---------------------------------------------------------------------


async def test_changed_data_for_unchanged_vector_is_not_found(httpx_mock):
    httpx_mock.add_response(
        url=f"{BASE}getChangedSeriesDataFromVector", status_code=404, json=NO_CHANGE_404
    )
    with pytest.raises(NotFound):
        await client.get_changed_series_data_from_vector(41690973)


# M2 ---------------------------------------------------------------------


async def test_bare_dates_are_widened_to_the_full_day(httpx_mock):
    httpx_mock.add_response(
        url=f"{BASE}getBulkVectorDataByRange",
        method="POST",
        json=[{"status": "SUCCESS", "object": _vector_object()}],
    )
    await client.get_bulk_vector_data_by_range([41690973], "2024-01-01", "2024-02-01")
    sent = json.loads(httpx_mock.get_requests()[0].content)
    assert sent["startDataPointReleaseDate"] == "2024-01-01T00:00"
    assert sent["endDataPointReleaseDate"] == "2024-02-01T23:59"


async def test_reference_months_are_widened_to_first_and_last_day(httpx_mock):
    httpx_mock.add_response(
        url=(
            f"{BASE}getDataFromVectorByReferencePeriodRange?vectorIds=41690973"
            "&startRefPeriod=2024-01-01&endReferencePeriod=2024-03-31"
        ),
        json=[{"status": "SUCCESS", "object": _vector_object()}],
    )
    result = await client.get_data_from_vector_by_reference_period_range(
        [41690973], "2024-01", "2024-03"
    )
    assert result.series[0].vector_id == 41690973


# M3 ---------------------------------------------------------------------


@pytest.mark.parametrize("given", [18100004, "18100004", 1810000401, "18-10-0004", "18-10-0004-01"])
def test_every_way_of_writing_a_table_number_gives_eight_digits(given):
    assert client.normalize_product_id(given) == 18100004


@pytest.mark.parametrize("bad", [123, "18-10", "abcdefgh", 999999999, ""])
def test_a_non_table_number_is_rejected(bad):
    with pytest.raises(InvalidInput, match="productId"):
        client.normalize_product_id(bad)


async def test_unknown_table_is_not_found_not_an_upstream_error(httpx_mock):
    httpx_mock.add_response(
        url=f"{BASE}getCubeMetadata",
        method="POST",
        json=[
            {
                "status": "FAILED",
                "object": "The cube product ID 99999999 does not exist. "
                "Error code = CUBE_NOT_AVAILABLE",
            }
        ],
    )
    with pytest.raises(NotFound, match="does not exist"):
        await client.get_cube_metadata(99999999)


async def test_download_link_for_a_known_table(httpx_mock):
    _mock_cubes(httpx_mock)
    httpx_mock.add_response(
        url=f"{BASE}getFullTableDownloadCSV/18100004/en",
        json={
            "status": "SUCCESS",
            "object": "https://www150.statcan.gc.ca/n1/tbl/csv/18100004-eng.zip",
        },
    )
    httpx_mock.add_response(
        url="https://www150.statcan.gc.ca/n1/tbl/csv/18100004-eng.zip",
        status_code=206,
        content=b"PK\x03\x04",
    )
    link = await client.get_full_table_download_csv("18-10-0004-01")
    assert link.product_id == 18100004
    assert link.download_url.endswith("18100004-eng.zip")
    # Live 2026-11-18 and 2026-11-20 from cloud hosts: the zip still downloads, but
    # some networks get the captcha, so the note says what the scripts do there.
    assert link.file_check == "downloadable"
    assert "serves download_url to scripts from most networks" in link.notes[0]
    assert "rebuild the same rows through WDS" in link.notes[0]
    assert "served the file" in link.notes[1]


async def test_download_link_check_that_fails_leaves_the_link_unchecked(httpx_mock):
    _mock_cubes(httpx_mock)
    httpx_mock.add_response(
        url=f"{BASE}getFullTableDownloadCSV/18100004/en",
        json={
            "status": "SUCCESS",
            "object": "https://www150.statcan.gc.ca/n1/tbl/csv/18100004-eng.zip",
        },
    )
    httpx_mock.add_response(
        url="https://www150.statcan.gc.ca/n1/tbl/csv/18100004-eng.zip",
        status_code=404,
        is_reusable=True,
    )
    link = await client.get_full_table_download_csv("18-10-0004-01")
    # The StatCan note, then (rebuild mocked away) why there is no WDS script.
    assert link.file_check == "not_checked" and len(link.notes) == 2


async def test_download_link_for_a_bulk_only_real_time_table(httpx_mock):
    """Live 2026-11-14: 16100118 is in neither the inventory nor getCubeMetadata, yet
    getFullTableDownloadCSV answers with a real zip (122 MB), so no inventory check."""
    httpx_mock.add_response(
        url=f"{BASE}getFullTableDownloadCSV/16100118/en",
        json={
            "status": "SUCCESS",
            "object": "https://www150.statcan.gc.ca/n1/tbl/csv/16100118-eng.zip",
        },
    )
    httpx_mock.add_response(
        url="https://www150.statcan.gc.ca/n1/tbl/csv/16100118-eng.zip",
        status_code=206,
        content=b"PK\x03\x04",
    )
    link = await client.get_full_table_download_csv(16100118)
    assert link.download_url.endswith("16100118-eng.zip")
    assert len(httpx_mock.get_requests()) == 2  # the link request and its check


async def test_code_sets_failed_envelope_raises_upstream_error_not_key_error(httpx_mock):
    httpx_mock.add_response(
        url=f"{BASE}getCodeSets", json={"status": "FAILED", "object": "Service busy"}
    )
    with pytest.raises(UpstreamError, match="getCodeSets"):
        await client.get_code_sets()


# M4 ---------------------------------------------------------------------


def _vector_object(vector_id: int = 41690973) -> dict:
    return {
        "responseStatusCode": 0,
        "productId": 18100004,
        "coordinate": "2.2.0.0.0.0.0.0.0.0",
        "vectorId": vector_id,
        "vectorDataPoint": [
            {
                "refPer": "2026-08-01",
                "refPer2": "",
                "refPerRaw": "2026-08-01",
                "refPerRaw2": "",
                "value": 169.8,
                "decimals": 1,
                "scalarFactorCode": 0,
                "symbolCode": 0,
                "statusCode": 0,
                "securityLevelCode": 0,
                "releaseTime": "2026-09-14T08:30",
                "frequencyCode": 6,
            }
        ],
    }


# getDataFromVectorsAndLatestNPeriods for [41690973, 999999999] (live).
BATCH_PARTIAL = [
    {"status": "SUCCESS", "object": _vector_object()},
    {
        "status": "FAILED",
        "object": {
            "responseStatusCode": 3,
            "productId": 0,
            "coordinate": ".........",
            "vectorId": 999999999,
            "vectorDataPoint": [],
        },
    },
]


async def test_one_bad_vector_does_not_fail_the_batch(httpx_mock):
    httpx_mock.add_response(url=f"{BASE}getDataFromVectorsAndLatestNPeriods", json=BATCH_PARTIAL)
    result = await client.get_data_from_vectors_and_latest_n_periods([41690973, 999999999], 1)
    assert [s.vector_id for s in result.series] == [41690973]
    assert [f.vector_id for f in result.failed] == [999999999]
    assert result.series[0].observations[0].scale_multiplier == 1
    assert result.provenance.limits is not None and "1 vector" in result.provenance.limits


async def test_failed_vector_keeps_its_id_when_the_cached_batch_is_asked_in_reverse(httpx_mock):
    """The cache key sorts the ids, so a reversed call reads the first call's envelopes."""
    httpx_mock.add_response(url=f"{BASE}getDataFromVectorsAndLatestNPeriods", json=BATCH_PARTIAL)
    first = await client.get_data_from_vectors_and_latest_n_periods([41690973, 999999999], 1)
    reversed_call = await client.get_data_from_vectors_and_latest_n_periods(
        [999999999, 41690973], 1
    )  # served from the cache: no second response is mocked
    assert reversed_call.provenance.cached is True
    assert [f.vector_id for f in first.failed] == [999999999]
    assert [f.vector_id for f in reversed_call.failed] == [999999999]
    assert [s.vector_id for s in reversed_call.series] == [41690973]


async def test_each_call_gets_its_series_once_and_in_its_own_order(httpx_mock):
    # Until 2026-12-26 a call for [22, 11] after one for [11, 22] read the first call's order.
    batch = [{"status": "SUCCESS", "object": {**_vector_object(), "vectorId": v}} for v in (11, 22)]
    httpx_mock.add_response(url=f"{BASE}getDataFromVectorsAndLatestNPeriods", json=batch)
    for asked, given in (([11, 22], [11, 22]), ([22, 11], [22, 11]), ([22, 11, 22], [22, 11])):
        result = await client.get_data_from_vectors_and_latest_n_periods(asked, 1)
        assert [s.vector_id for s in result.series] == given
    (request,) = httpx_mock.get_requests(url=f"{BASE}getDataFromVectorsAndLatestNPeriods")
    assert [r["vectorId"] for r in json.loads(request.content)] == [11, 22]


async def test_failed_vector_without_an_echoed_id_falls_back_to_its_position(httpx_mock):
    httpx_mock.add_response(
        url=f"{BASE}getDataFromVectorsAndLatestNPeriods",
        json=[
            {"status": "SUCCESS", "object": _vector_object()},
            {"status": "FAILED", "object": "Vector does not exist. Error code = 3"},
        ],
    )
    result = await client.get_data_from_vectors_and_latest_n_periods([41690973, 999999999], 1)
    assert [f.vector_id for f in result.failed] == [999999999]


async def test_a_batch_of_only_bad_vectors_is_not_found(httpx_mock):
    httpx_mock.add_response(
        url=f"{BASE}getDataFromVectorsAndLatestNPeriods", json=[BATCH_PARTIAL[1]]
    )
    with pytest.raises(NotFound, match="999999999"):
        await client.get_data_from_vectors_and_latest_n_periods([999999999], 1)


# M5 ---------------------------------------------------------------------


async def test_search_matches_a_table_number_in_every_written_form(httpx_mock):
    _mock_cubes(httpx_mock)
    for query in ("18-10-0004", "18100004", "1810000401", "326-0020"):
        found = await client.search_cubes(query)
        assert [c.product_id for c in found.cubes] == [18100004], query


async def test_search_requires_every_content_word_and_ignores_stopwords(httpx_mock):
    _mock_cubes(httpx_mock)
    found = await client.search_cubes("monthly labour force characteristics for the")
    assert [c.product_id for c in found.cubes] == [14100287]
    assert found.provenance.coverage == "4 tables searched"
    assert found.provenance.freshness == "daily at 8:30am ET"


async def test_search_is_accent_insensitive_across_languages(httpx_mock):
    _mock_cubes(httpx_mock)
    found = await client.search_cubes("population active desaisonnalise")
    assert [c.product_id for c in found.cubes] == [14100287]


async def test_search_falls_back_to_the_best_partial_match_and_says_so(httpx_mock):
    """Live: "consumer price index alberta" returned 0 because Alberta is a
    dimension member, not a title word."""
    _mock_cubes(httpx_mock)
    found = await client.search_cubes("consumer price index alberta")
    assert [c.product_id for c in found.cubes] == [18100004, 18100259]
    assert "(alberta)" in (found.provenance.coverage or "")
    # A word no title holds, and that is not a place, is still counted as missing.
    partial = await client.search_cubes("consumer price index zebras")
    assert [c.product_id for c in partial.cubes] == [18100004, 18100259]
    assert "matches 3 of them" in (partial.provenance.coverage or "")


async def test_search_lists_active_tables_before_archived_ones(httpx_mock):
    """Live (2026-11-10): "job vacancy" listed four inactive tables ahead of the
    current monthly ones, in product-id order."""
    inactive = _cube(
        14100224, "284-0001", "Job vacancies and job vacancy rate, three-month average, inactive"
    )
    inactive["archived"] = "1"
    monthly = _cube(14100371, "", "Job vacancies and job vacancy rate, monthly, unadjusted")
    adjusted = _cube(14100432, "", "Job vacancies and job vacancy rate, monthly, adjusted")
    httpx_mock.add_response(url=f"{BASE}getAllCubesListLite", json=[inactive, monthly, adjusted])
    found = await client.search_cubes("job vacancy")
    assert [c.product_id for c in found.cubes] == [14100371, 14100432, 14100224]
    assert [c.archived for c in found.cubes] == [False, False, True]
    # A listing with no query keeps the inventory's own order.
    listing = await client.search_cubes()
    assert [c.product_id for c in listing.cubes] == [14100224, 14100371, 14100432]


async def test_real_time_tables_are_flagged(httpx_mock):
    _mock_cubes(httpx_mock)
    found = await client.search_cubes(limit=10)
    flags = {c.product_id: c.real_time for c in found.cubes}
    assert flags == {18100004: False, 18100259: True, 36100431: True, 14100287: False}


async def test_search_pages_with_limit_and_offset(httpx_mock):
    _mock_cubes(httpx_mock)
    first = await client.search_cubes(limit=2)
    assert (first.total_count, first.returned_count) == (4, 2)
    assert first.provenance.limits is not None and "2 of 4" in first.provenance.limits
    second = await client.search_cubes(limit=2, offset=2)
    assert [c.product_id for c in second.cubes] == [36100431, 14100287]
    assert second.provenance.limits is None


# M6 ---------------------------------------------------------------------


async def test_series_info_keeps_the_fields_wds_returns(httpx_mock):
    httpx_mock.add_response(url=f"{BASE}getSeriesInfoFromVector", json=SERIES_INFO_OK)
    info = await client.get_series_info_from_vector(41690973)
    assert info.series_title_en == "Canada;All-items"
    assert info.series_title_fr == "Canada;Ensemble"
    assert (info.frequency_code, info.scalar_factor_code, info.decimals) == (6, 0, 1)
    assert info.terminated is False
    assert info.member_uom_code == 17


async def test_unknown_vector_is_not_found_not_vector_zero(httpx_mock):
    """Live: SUCCESS with responseStatusCode 4 and empty fields for vector 999999999."""
    httpx_mock.add_response(
        url=f"{BASE}getSeriesInfoFromVector",
        json=[
            {
                "status": "SUCCESS",
                "object": {
                    "responseStatusCode": 4,
                    "productId": 0,
                    "coordinate": ".........",
                    "vectorId": 999999999,
                    "frequencyCode": None,
                    "scalarFactorCode": None,
                    "decimals": None,
                    "terminated": None,
                    "SeriesTitleEn": None,
                    "SeriesTitleFr": None,
                    "memberUomCode": None,
                },
            }
        ],
    )
    with pytest.raises(NotFound):
        await client.get_series_info_from_vector(999999999)


# H5 ---------------------------------------------------------------------


def _metadata(n_members: int, n_footnotes: int) -> list[dict]:
    members = [
        {
            "memberId": i,
            "parentMemberId": None,
            "memberNameEn": f"Place {i}",
            "memberNameFr": f"Lieu {i}",
            "classificationCode": "1",
            "classificationTypeCode": "1",
            "geoLevel": 2,
            "vintage": None,
            "terminated": 0,
            "memberUomCode": None,
        }
        for i in range(1, n_members + 1)
    ]
    return [
        {
            "status": "SUCCESS",
            "object": {
                "responseStatusCode": 0,
                "productId": 98100002,
                "cansimId": None,
                "cubeTitleEn": "Population and dwelling counts",
                "cubeTitleFr": "Chiffres de population et des logements",
                "cubeStartDate": "2021-01-01",
                "cubeEndDate": "2021-01-01",
                "frequencyCode": 18,
                "nbSeriesCube": 1,
                "nbDatapointsCube": 1,
                "releaseTime": "2022-02-09T08:30",
                "archiveStatusCode": "2",
                "archiveStatusEn": "CURRENT",
                "archiveStatusFr": "ACTIF",
                "subjectCode": ["17"],
                "surveyCode": None,
                "cubeNotes": None,
                "dimension": [
                    {
                        "dimensionPositionId": 1,
                        "dimensionNameEn": "Geography",
                        "dimensionNameFr": "Géographie",
                        "hasUom": False,
                        "member": members,
                    },
                    {
                        "dimensionPositionId": 2,
                        "dimensionNameEn": "Population and dwelling counts",
                        "dimensionNameFr": "Population et logements",
                        "hasUom": True,
                        "member": members[:2],
                    },
                ],
                "footnote": [
                    {"footnoteId": i, "footnotesEn": f"Note {i}", "footnotesFr": f"Note {i}"}
                    for i in range(1, n_footnotes + 1)
                ],
                "correction": [],
            },
        }
    ]


async def test_metadata_caps_members_and_footnotes_and_says_so(httpx_mock):
    httpx_mock.add_response(url=f"{BASE}getCubeMetadata", method="POST", json=_metadata(5000, 60))
    meta = await client.get_cube_metadata(98100002)
    geography = meta.dimensions[0]
    assert (geography.member_count, len(geography.members)) == (5000, 100)
    assert len(meta.dimensions[1].members) == 2
    assert (len(meta.footnotes), meta.footnote_count) == (10, 60)
    assert meta.provenance.limits is not None
    assert "dimension 1: 100 of 5000" in meta.provenance.limits
    assert "footnotes: 10 of 60 distinct texts" in meta.provenance.limits
    more = await client.get_cube_metadata(98100002, footnote_limit=60)
    assert len(more.footnotes) == 60
    assert "footnotes" not in (more.provenance.limits or "")


async def test_metadata_can_page_filter_and_pick_a_dimension(httpx_mock):
    httpx_mock.add_response(url=f"{BASE}getCubeMetadata", method="POST", json=_metadata(5000, 0))
    meta = await client.get_cube_metadata(
        98100002, dimension=1, member_query="place 42", member_limit=5
    )
    # Each word must occur somewhere in the name: "42" is in 199 of the numbers 1-5000.
    assert meta.dimensions[0].members_matched == sum("42" in str(i) for i in range(1, 5001))
    assert len(meta.dimensions[0].members) == 5
    assert meta.dimensions[1].members == []  # not the chosen dimension
    paged = await client.get_cube_metadata(98100002, dimension=1, member_offset=4990)
    assert [m.member_id for m in paged.dimensions[0].members][-1] == 5000
    assert paged.provenance.limits is None


async def test_code_sets_are_capped_per_category(httpx_mock):
    subjects = [
        {"subjectCode": str(i), "subjectEn": f"Subject {i}", "subjectFr": f"Sujet {i}"}
        for i in range(300)
    ]
    httpx_mock.add_response(
        url=f"{BASE}getCodeSets", json={"status": "SUCCESS", "object": {"subject": subjects}}
    )
    capped = await client.get_code_sets()
    assert len(capped.subject) == constants.CODE_SET_LIMIT_DEFAULT
    assert capped.counts["subject"] == 300
    assert (
        capped.provenance.limits is not None and "subject: 100 of 300" in capped.provenance.limits
    )
    one = await client.get_code_sets(category="subject", query="sujet 29", limit=50)
    assert len(one.subject) == sum("29" in str(i) for i in range(300)) and one.scalar == []


# L3 ---------------------------------------------------------------------
