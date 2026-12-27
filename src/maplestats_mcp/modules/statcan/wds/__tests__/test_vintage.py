import json

import httpx

from maplestats_mcp.modules.statcan.wds import constants, vintage

METADATA_URL = f"{constants.BASE_URL}getCubeMetadata"
DATA_URL = f"{constants.BASE_URL}getDataFromCubePidCoordAndLatestNPeriods"


def _member(member_id, name):
    return {"memberId": member_id, "memberNameEn": name, "memberNameFr": name}


def _dimension(position, name, members):
    return {
        "dimensionPositionId": position,
        "dimensionNameEn": name,
        "dimensionNameFr": name,
        "member": members,
    }


# Shaped like 18-10-0256 and its real-time table 18-10-0259 (live 2026-10-27),
# with the measure numbered differently in the two tables, as the NAICS
# dimension of 12-10-0163 and 12-10-0165 is.
REGULAR = {
    "productId": 18100256,
    "cubeTitleEn": "Consumer Price Index (CPI) statistics",
    "cubeEndDate": "2026-09-01",
    "dimension": [
        _dimension(1, "Geography", [_member(1, "Canada")]),
        _dimension(
            2,
            "Alternative measures",
            [
                _member(3, "CPI-trim (year-over-year percent change)"),
                _member(9, "Not in real time"),
            ],
        ),
    ],
}
REAL_TIME = {
    "productId": 18100259,
    "cubeTitleEn": "Historical (real-time) releases of Consumer Price Index (CPI) statistics",
    "cubeEndDate": "2026-03-01",
    "dimension": [
        _dimension(1, "Geography", [_member(1, "Canada")]),
        _dimension(
            2, "Alternative measures", [_member(7, "CPI-trim (year-over-year  percent change)")]
        ),
        _dimension(
            3,
            "Release",
            [
                _member(113, "April 20, 2026"),
                _member(112, "March 16, 2026"),
                _member(1, "December 22, 2016"),
            ],
        ),
    ],
}


def _metadata(httpx_mock):
    def respond(request):
        pid = json.loads(request.content)[0]["productId"]
        obj = REAL_TIME if pid == 18100259 else REGULAR
        return httpx.Response(200, json=[{"status": "SUCCESS", "object": obj}])

    httpx_mock.add_callback(respond, url=METADATA_URL, method="POST", is_reusable=True)


def _point(ref, value, status=0):
    return {
        "refPer": ref,
        "value": value,
        "decimals": 1,
        "scalarFactorCode": 0,
        "symbolCode": 0,
        "statusCode": status,
        "securityLevelCode": 0,
        "releaseTime": "2026-05-04T08:30" if value is not None else None,
    }


async def test_series_as_of_reads_the_release_on_or_before_the_date(httpx_mock):
    _metadata(httpx_mock)
    httpx_mock.add_response(
        url=DATA_URL,
        method="POST",
        json=[
            {
                "status": "SUCCESS",
                "object": {
                    "productId": 18100259,
                    "coordinate": "1.7.112.0.0.0.0.0.0.0",
                    "vectorId": 1864634477,
                    "vectorDataPoint": [
                        _point("2025-12-01", 2.7),
                        _point("2026-01-01", 2.4),
                        _point("2026-02-01", 2.3),
                        _point("2026-03-01", None, status=1),
                    ],
                },
            }
        ],
    )
    result = await vintage.get_series_as_of(18100256, "1.3", "2026-03-20", latest_n=2)

    assert result.release_date.isoformat() == "2026-03-16"
    # Matched on the member's name, not its id (3 in one table, 7 in the other).
    assert result.real_time_coordinate == "1.7.112.0.0.0.0.0.0.0"
    assert [(o.ref_period.isoformat(), o.value) for o in result.observations] == [
        ("2026-01-01", 2.4),
        ("2026-02-01", 2.3),
    ]
    assert result.earliest_release.isoformat() == "2016-12-22"
    assert result.latest_release.isoformat() == "2026-04-20"
    assert "2026-03-16" in result.notes[0]
    body = json.loads(httpx_mock.get_requests(url=DATA_URL)[0].content)
    assert body[0]["productId"] == 18100259
    assert body[0]["latestN"] >= 2


# Members that share a name. The real-time table numbers its members differently, so the
# name is all that links the two tables; when it is not unique the parent member (the
# hierarchy position) has to decide, and when that cannot either, the answer is an error
# listing the candidates, not the first hit.
def _child(member_id, name, parent):
    return {**_member(member_id, name), "parentMemberId": parent}


def _release_dimension(position):
    return _dimension(position, "Release", [_member(112, "March 16, 2026")])


def _serve_metadata(httpx_mock, regular_dims, rt_dims):
    regular = {**REGULAR, "dimension": regular_dims}
    real_time = {**REAL_TIME, "dimension": rt_dims}

    def respond(request):
        pid = json.loads(request.content)[0]["productId"]
        obj = real_time if pid == 18100259 else regular
        return httpx.Response(200, json=[{"status": "SUCCESS", "object": obj}])

    httpx_mock.add_callback(respond, url=METADATA_URL, method="POST", is_reusable=True)


def _data_response(httpx_mock, coordinate):
    httpx_mock.add_response(
        url=DATA_URL,
        method="POST",
        json=[
            {
                "status": "SUCCESS",
                "object": {
                    "productId": 18100259,
                    "coordinate": coordinate,
                    "vectorId": 1,
                    "vectorDataPoint": [_point("2026-02-01", 2.3)],
                },
            }
        ],
    )


_SECTORS = [
    _dimension(
        1,
        "Sector",
        [
            _member(1, "Goods"),
            _member(2, "Services"),
            _child(3, "Other", 1),
            _child(4, "Other", 2),
        ],
    )
]


async def test_a_name_under_two_parents_is_matched_through_its_parent(httpx_mock):
    # Real-time ids 10 and 11 are swapped against the regular table's 1 and 2, and
    # both "Other" members carry the same name: the first hit would be the Services one.
    rt_dims = [
        _dimension(
            1,
            "Sector",
            [
                _member(10, "Services"),
                _member(11, "Goods"),
                _child(12, "Other", 10),
                _child(13, "Other", 11),
            ],
        ),
        _release_dimension(2),
    ]
    _serve_metadata(httpx_mock, _SECTORS, rt_dims)
    _data_response(httpx_mock, "13.112.0.0.0.0.0.0.0.0")

    result = await vintage.get_series_as_of(18100256, "3", "2026-03-20", latest_n=1)

    # Regular member 3 is "Other" under Goods: real-time member 13, not 12.
    assert result.real_time_coordinate == "13.112.0.0.0.0.0.0.0.0"
    body = json.loads(httpx_mock.get_requests(url=DATA_URL)[0].content)
    assert body[0]["coordinate"] == "13.112.0.0.0.0.0.0.0.0"


def _coded(member_id, name, code, parent=None):
    return {**_member(member_id, name), "parentMemberId": parent, "classificationCode": code}


def _two_others_with_codes():
    """'Other' under Goods (code A1) and under Services (code B2) in the regular table; the
    real-time table words the two parents differently."""
    regular_dims = [
        _dimension(
            1,
            "Sector",
            [
                _member(1, "Goods"),
                _member(2, "Services"),
                _coded(3, "Other", "A1", 1),
                _coded(4, "Other", "B2", 2),
            ],
        )
    ]
    return regular_dims


async def test_a_parent_worded_differently_is_decided_by_the_classification_code(httpx_mock):
    # "Goods" is "Goods-producing industries" in the real-time table, so no "Other" sits
    # under a parent of the same name; exactly one of them has the code A1.
    rt_dims = [
        _dimension(
            1,
            "Sector",
            [
                _member(10, "Goods-producing industries"),
                _member(11, "Service-producing industries"),
                _coded(12, "Other", "B2", 11),
                _coded(13, "Other", "A1", 10),
            ],
        ),
        _release_dimension(2),
    ]
    _serve_metadata(httpx_mock, _two_others_with_codes(), rt_dims)
    _data_response(httpx_mock, "13.112.0.0.0.0.0.0.0.0")

    result = await vintage.get_series_as_of(18100256, "3", "2026-03-20", latest_n=1)

    assert result.real_time_coordinate == "13.112.0.0.0.0.0.0.0.0"
