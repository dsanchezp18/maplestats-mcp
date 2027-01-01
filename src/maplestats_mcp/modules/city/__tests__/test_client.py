"""city_profile on small tables shaped like StatCan's.

Names, classification codes, levels and the figures for Edmonton, Calgary, Medicine Hat,
Bracebridge and Surrey are as WDS gave them on 2027-01-01; some member ids are made up.
"""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.city import client, places
from maplestats_mcp.modules.statcan.wds import client as wds
from maplestats_mcp.modules.statcan.wds.schemas import VectorData, VectorSeries
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamUnavailable


def _member(i, name, code=None, level=None, parent=None, terminated=0):
    return {
        "memberId": i,
        "memberNameEn": name,
        "memberNameFr": name,
        "classificationCode": code,
        "geoLevel": level,
        "parentMemberId": parent,
        "terminated": terminated,
    }


def _cube(title, end, geography, *dimensions):
    return {
        "cubeTitleEn": title,
        "cubeTitleFr": title,
        "cubeEndDate": end,
        "releaseTime": "2026-12-21T08:30",
        "dimension": [
            {"dimensionPositionId": p, "member": members}
            for p, members in enumerate(
                [geography, *([_member(*m) for m in d] for d in dimensions)], start=1
            )
        ],
    }


HOUSEHOLD = (
    [(1, "Total – Household type")],
    [(1, "Total - Structural type of dwelling")],
    [(2, "Median total income of households ($) (2020)")],
)
CANADA = _member(1, "Canada", "11124", 0)
STATISTICS = [(1, "Crime severity index")]
CUBES = {
    17100155: _cube(
        "Population, municipalities",
        "2025-01-01",
        [
            CANADA,
            _member(2, "Census subdivisions with 5,000-plus population, Alberta"),
            _member(3, "Census subdivisions with population under 5,000, Quebec"),
            _member(3909, "Edmonton (CY), Alberta", "4811061", 5, 2),
            _member(3908, "Calgary (CY), Alberta", "4806016", 5, 2),
            _member(3917, "Medicine Hat (CY), Alberta", "4801006", 5, 2),
            _member(4, "St. John's (CY), Newfoundland and Labrador", "1001519", 5, 2),
            _member(9, "Grand Falls-Windsor (T), Newfoundland and Labrador", "1006017", 5, 2),
            _member(2136, "Hamilton (C), Ontario", "3525005", 5, 2),
            _member(2270, "Hamilton (TP), Ontario", "3514019", 5, 2),
            _member(2134, "Mississauga (CY), Ontario", "3521005", 5, 2),
            _member(2200, "Bracebridge (T), Ontario", "3544018", 5, 2),
            _member(2146, "Greater Sudbury / Grand Sudbury (CV), Ontario", "3553005", 5, 2),
            _member(1105, "Richmond (V), Quebec", "2442098", 5, 3),
            _member(4337, "Richmond (CY), British Columbia", "5915015", 5, 2),
            _member(4335, "Surrey (CY), British Columbia", "5915004", 5, 2),
            _member(4350, "Langley (CY), British Columbia", "5915002", 5, 2),
            _member(4340, "Langley (DM), British Columbia", "5915001", 5, 2),
        ],
    ),
    17100148: _cube(
        "Population, metropolitan areas",
        "2025-01-01",
        [
            _member(1, "Canada", "1124", 0),
            _member(4, "St. John's (CMA), Newfoundland and Labrador", "001", 503),
            _member(48, "Grand Falls-Windsor (CA), Newfoundland and Labrador", "010", 504),
            _member(15, "Ottawa - Gatineau (CMA), Ontario/Quebec", "505", 503),
            _member(22, "Toronto (CMA), Ontario", "535", 503),
            _member(23, "Hamilton (CMA), Ontario", "537", 503),
            _member(31, "Greater Sudbury (CMA), Ontario", "580", 503),
            _member(37, "Calgary (CMA), Alberta", "825", 503),
            _member(39, "Edmonton (CMA), Alberta", "835", 503),
            _member(44, "Vancouver (CMA), British Columbia", "933", 503),
            _member(130, "Medicine Hat (CA), Alberta", "805", 504),
        ],
        [(1, "Total - gender")],
        [(1, "All ages")],
    ),
    98100003: _cube(
        "Census areas",
        "2021-01-01",
        [
            _member(100, "Edmonton", "835", 503),
            _member(101, "Edmonton", "4811061", 5, 100),
            _member(110, "Calgary", "825", 503),
            _member(111, "Calgary", "4806016", 5, 110),
            _member(120, "Medicine Hat", "805", 504),
            _member(121, "Medicine Hat", "4801006", 5, 120),
            _member(130, "St. John's", "001", 503),
            _member(131, "St. John's", "1001519", 5, 130),
            _member(140, "Grand Falls-Windsor", "010", 504),
            _member(141, "Grand Falls-Windsor", "1006017", 5, 140),
            _member(959, "Toronto", "535", 503),
            _member(972, "Mississauga", "3521005", 5, 959),
            _member(150, "Hamilton", "537", 503),
            _member(151, "Hamilton", "3525005", 5, 150),
            _member(160, "Greater Sudbury", "580", 503),
            _member(161, "Greater Sudbury / Grand Sudbury", "3553005", 5, 160),
            _member(170, "Vancouver", "933", 503),
            _member(171, "Richmond", "5915015", 5, 170),
            _member(172, "Surrey", "5915004", 5, 170),
            _member(173, "Langley", "5915002", 5, 170),
            _member(174, "Langley", "5915001", 5, 170),
        ],
    ),
    98100060: _cube(
        "Household income, municipalities",
        "2021-01-01",
        [CANADA, _member(4372, "Edmonton", "4811061", 5), _member(4300, "Calgary", "4806016", 5)],
        *HOUSEHOLD,
    ),
    98100061: _cube(
        "Household income, metropolitan areas",
        "2021-01-01",
        [CANADA, _member(126, "Edmonton (CMA), Alta.", "835", 503)],
        *HOUSEHOLD,
    ),
    11100009: _cube(
        "Family income",
        "2023-01-01",
        [
            _member(1, "Canada", "11124"),
            _member(34, "Edmonton, Alberta", "835", 503),
            _member(60, "Non CMA-CA, Alberta", "48835"),
        ],
        [(9, "Median total income, all families")],
    ),
    34100133: _cube(
        "Rents",
        "2026-01-01",
        [
            _member(148, "Edmonton, Alberta", "835", 503),
            _member(149, "Edmonton, Alberta", "835", 503, None, 1),
            _member(146, "Calgary, Alberta", "825", 503),
            _member(155, "Medicine Hat, Alberta", "805", 504),
            _member(69, "Bracebridge, Ontario", "3544018", 5),
        ],
        [(1, "Apartment structures of three units and over")],
        [(3, "Two bedroom units")],
    ),
    14100459: _cube(
        "Labour force",
        "2026-11-01",
        [
            CANADA,
            _member(2, "Newfoundland and Labrador", "10", 2),
            _member(3, "St. John's, Newfoundland and Labrador", "1", 503),
            _member(44, "Calgary, Alberta", "825", 503),
            _member(46, "Edmonton, Alberta", "835", 503),
        ],
        [(5, "Unemployment rate")],
        [(1, "Estimate"), (2, "Standard error of estimate")],
        [(1, "Seasonally adjusted")],
    ),
    35100026: _cube(
        "Crime, metropolitan areas",
        "2025-01-01",
        [
            CANADA,
            _member(2, "Newfoundland and Labrador [10]", "10", 2),
            _member(3, "St. John's, Newfoundland and Labrador [10001]", "10001", 35),
            _member(15, "Ottawa-Gatineau, Quebec part [24505]", "24505", 35),
            _member(17, "Ottawa-Gatineau, Ontario/Quebec [24505/35505]", "505", 35),
            _member(18, "Ottawa-Gatineau, Ontario part [35505]", "35505", 35),
            _member(34, "Calgary, Alberta [48825]", "48825", 35),
            _member(35, "Edmonton, Alberta [48835]", "48835", 35),
        ],
        STATISTICS,
    ),
    35100186: _cube(
        "Crime, Atlantic police",
        "2025-01-01",
        [
            _member(
                2,
                "St. John's, Newfoundland and Labrador, Royal Newfoundland Constabulary, "
                "municipal [10500]",
                "10500",
                25,
            )
        ],
        STATISTICS,
    ),
    35100190: _cube(
        "Crime, Alberta police",
        "2025-01-01",
        [
            _member(14, "Edmonton, Alberta, municipal [48033]", "48033", 25),
            _member(
                23, "Edmonton, Alberta, Royal Canadian Mounted Police, rural [48700]", "48700", 25
            ),
            _member(10, "Calgary, Alberta, municipal [48014]", "48014", 25),
            _member(17, "Medicine Hat, Alberta, municipal [48062]", "48062", 25),
        ],
        STATISTICS,
    ),
    35100188: _cube(
        "Crime, Ontario police",
        "2025-01-01",
        [
            _member(
                38, "Peel Region (Mississauga/Brampton), Ontario, municipal [35041]", "35041", 25
            ),
            _member(197, "Waterloo Region (Kitchener), Ontario, municipal [35291]", "35291", 25),
            _member(
                424,
                "Bracebridge (Bracebridge), Ontario, Ontario Provincial Police, municipal [35267]",
                "35267",
                25,
            ),
        ],
        STATISTICS,
    ),
    35100063: _cube(
        "Crime, British Columbia police",
        "2025-01-01",
        [
            _member(239, "Surrey, British Columbia, municipal [59048]", "59048", 25),
            _member(
                34,
                "Surrey, British Columbia, Royal Canadian Mounted Police, municipal [59704]",
                "59704",
                25,
            ),
        ],
        STATISTICS,
    ),
}
VALUES = {
    (17100155, "3909"): 1238295,
    (17100155, "3908"): 1612834,
    (98100060, "4372.1.1.2"): 90000,
    (34100133, "148.1.3"): 1641,
    (34100133, "146.1.3"): 1913,
    (34100133, "155.1.3"): 1284,
    (34100133, "69.1.3"): 1427,
    (14100459, "46.5.1.1"): 6.9,
    (14100459, "46.5.2.1"): 0.7,
    (14100459, "44.5.1.1"): 6.9,
    (14100459, "44.5.2.1"): 0.5,
    (14100459, "1.5.1.1"): 6.5,
    (14100459, "3.5.1.1"): 6.5,
    (35100026, "35.1"): 95.55,
    (35100026, "34.1"): 61.66,
    (35100026, "3.1"): 81.0,
    (35100026, "1.1"): 75.01,
    (35100190, "14.1"): 103.86,
    (35100190, "10.1"): 62.94,
    (35100063, "239.1"): 85.39,
    (35100063, "34.1"): 89.05,
}


def _observation(pid, value):
    return {
        "ref_period": CUBES[pid]["cubeEndDate"],
        "value": value,
        "decimals": 0,
        "scalar_factor_code": 0,
        "symbol_code": 0,
        "status_code": 0 if value is not None else 8,
        "status": "normal" if value is not None else "too unreliable to be published",
        "security_level_code": 0,
    }


@pytest.fixture(autouse=True)
def statcan(monkeypatch):
    down: set[int] = set()

    async def metadata(pid):
        return CUBES[pid], False

    async def data(pid, coordinates, latest_n):
        if pid in down:
            raise UpstreamUnavailable("StatCan did not answer")
        series = [
            VectorSeries.model_validate(
                {
                    "product_id": pid,
                    "coordinate": c + ".0" * (9 - c.count(".")),
                    "vector_id": 7,
                    "observations": [_observation(pid, VALUES.get((pid, c)))],
                }
            )
            for c in coordinates
        ]
        return VectorData(
            **series[0].model_dump(),
            series=series if len(series) > 1 else None,
            provenance=make_provenance(source="t", url="u", cached=False, schema_name="t"),
        )

    monkeypatch.setattr(wds, "cube_metadata_raw", metadata)
    monkeypatch.setattr(wds, "get_data_from_cube_pid_coords_and_latest_n_periods", data)
    return down


def _rows(profile, indicator, level):
    return [r for r in profile.rows if (r.indicator, r.area_level) == (indicator, level)]


async def test_two_cities_keep_area_levels_apart():
    p = await client.city_profile(["Edmonton", "Calgary, AB"])
    edmonton, calgary = _rows(p, "rent_two_bedroom", "metropolitan_area")
    assert (edmonton.value, calgary.value, calgary.vs_first) == (1641, 1913, 16.6)
    assert (edmonton.area, edmonton.period) == ("Edmonton (CMA), Alberta", "2026-10")
    city, _ = _rows(p, "median_household_income", "municipality")
    assert (city.value, city.period, city.vector_id) == (90000, "2020", 7)
    a, b = _rows(p, "unemployment_rate", "metropolitan_area")
    assert (a.value, a.standard_error, a.canada, b.vs_first) == (6.9, 0.7, 6.5, 0.0)
    assert b.within_sampling_error is True
    crime, lower = _rows(p, "crime_severity_index", "metropolitan_area")
    assert (crime.value, lower.vs_first, crime.canada) == (95.55, -35.5, 75.01)
    # The rural RCMP detachment called Edmonton is not the city's police.
    assert [r.value for r in _rows(p, "crime_severity_index", "police_service")] == [103.86, 62.94]
    assert any("34-10-0133-01" in c and "Vector" not in c for c in p.citations)


async def test_codes_never_cross_provinces_and_areas():
    """St. John's is 001, 1 and 10001; province 10 is not Grand Falls-Windsor (010)."""
    p = await client.city_profile(["St. John's", "Grand Falls-Windsor"])
    rate, small = _rows(p, "unemployment_rate", "metropolitan_area")
    assert rate.value == 6.5
    assert small.value is None and "census agglomeration" in (small.missing or "")
    crime = _rows(p, "crime_severity_index", "metropolitan_area")
    assert [r.value for r in crime] == [81.0, None]
    members = places.metro_members(places.geography(CUBES[35100026]))
    assert members["505"]["memberId"] == 17


async def test_names_with_several_places():
    p = await client.city_profile(["Hamilton", "Richmond", "Sudbury", "Mississauga"])
    assert [c.municipality_code for c in p.cities] == ["3525005", "5915015", "3553005", "3521005"]
    assert "3514019" in (p.cities[0].note or "") and "2442098" in (p.cities[1].note or "")
    assert p.cities[3].metropolitan_code == "535"
    with pytest.raises(InvalidInput, match="5915001"):
        await client.city_profile(["Langley"])
    with pytest.raises(NotFound, match="Edmonton"):
        await client.city_profile(["Edmontn"])


async def test_missing_figures_say_why(statcan):
    statcan.add(14100459)
    p = await client.city_profile(["Bracebridge", "Surrey", "Edmonton"])
    # CMHC surveys the town itself, which is in no CMA or CA: not compared with a CMA's rent.
    town = next(r for r in p.rows if r.indicator == "rent_two_bedroom" and r.value == 1427)
    assert town.area_level == "municipality"
    assert next(r for r in p.rows if r.value == 1641).vs_first is None
    # Two forces policed Surrey in 2025: both are given and neither stands for the city.
    surrey = [r.value for r in _rows(p, "crime_severity_index", "police_service")][1:3]
    assert surrey == [85.39, 89.05]
    down = next(r for r in p.rows if r.table == "14-10-0459-01" and r.city.startswith("Edmonton"))
    assert down.value is None and down.missing == "StatCan did not answer"
    assert all(r.missing for r in p.rows if r.value is None)


async def test_renumbered_members_are_refused(monkeypatch):
    changed = {**CUBES[35100026], "dimension": [dict(d) for d in CUBES[35100026]["dimension"]]}
    changed["dimension"][1]["member"] = [_member(1, "Violent crime severity index")]
    monkeypatch.setitem(CUBES, 35100026, changed)
    p = await client.city_profile(["Edmonton"])
    (row,) = _rows(p, "crime_severity_index", "metropolitan_area")
    assert row.value is None and "35-10-0026-01" in (row.missing or "")
