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


def test_a_word_names_a_dimension_only_when_one_column_can_be_meant():
    columns = ["gender", "age_group", "labour_group"]
    aliases = table_query._dimension_aliases('SELECT sex, age, "x" FROM obs', columns)
    assert aliases == {"sex": "gender", "age": "age_group"}
    assert table_query._dimension_aliases("SELECT group_ FROM obs", columns) == {}
