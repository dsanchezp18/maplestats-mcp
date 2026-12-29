"""One call by member names, and SQL columns, never guess."""

import pytest

from maplestats_mcp.modules.statcan.wds import by_members, client, table_query
from maplestats_mcp.shared.errors import InvalidInput


def _member(number: int, name: str, parent: int | None = None) -> dict:
    return {"memberId": number, "memberNameEn": name, "parentMemberId": parent}


_CUBE = {
    "dimension": [
        {
            "dimensionPositionId": 1,
            "dimensionNameEn": "Geography",
            "member": [_member(1, "Canada"), _member(2, "Alberta", 1)],
        },
        {
            "dimensionPositionId": 2,
            "dimensionNameEn": "Gender",
            "member": [_member(1, "Total - Gender"), _member(2, "Men+", 1)],
        },
    ]
}


async def test_members_fill_a_total_and_refuse_an_unnamed_geography(monkeypatch):
    async def cube(pid):
        return _CUBE, False

    monkeypatch.setattr(client, "cube_metadata_raw", cube)
    coordinates, defaulted = await by_members.coordinates_for(1, {"Geography": "alberta"})
    assert coordinates == ["2.1"]
    assert defaulted == ["Gender = Total - Gender"]
    with pytest.raises(InvalidInput, match="Geography"):
        await by_members.coordinates_for(1, {"Gender": "Men+"})


async def test_headline_members_are_filled_only_when_the_names_settle_them(monkeypatch):
    def flat(position, dimension, *names):
        members = [_member(i, name) for i, name in enumerate(names, 1)]
        return {"dimensionPositionId": position, "dimensionNameEn": dimension, "member": members}

    lfs = {
        "frequencyCode": 6,
        "dimension": [
            flat(1, "Age group", "15 to 24 years", "15 years and over", "55 years and over"),
            flat(2, "Statistics", "Estimate", "Standard error of estimate"),
            flat(3, "Data type", "Trend-cycle", "Seasonally adjusted", "Unadjusted"),
        ],
    }

    async def cube(pid):
        return lfs, False

    monkeypatch.setattr(client, "cube_metadata_raw", cube)
    coordinates, _ = await by_members.coordinates_for(1, {"Data type": "Unadjusted"})
    assert coordinates == ["2.1.3"]
    lfs["frequencyCode"] = 9
    with pytest.raises(InvalidInput, match="Data type"):
        await by_members.coordinates_for(1, {})


def test_a_word_names_a_dimension_only_when_one_column_can_be_meant():
    columns = ["gender", "age_group", "labour_group"]
    aliases = table_query._dimension_aliases('SELECT sex, age, "x" FROM obs', columns)
    assert aliases == {"sex": "gender", "age": "age_group"}
    assert table_query._dimension_aliases("SELECT group_ FROM obs", columns) == {}
