"""The one-line search result of each SQL tool says what table and columns to query.

In saved benchmark runs the first wds_query_table call failed in 85 of 86 answers: the
line gave `sql` as an argument and nothing about `obs` or its columns.
"""

import pytest

from maplestats_mcp import config, server
from maplestats_mcp.modules.statcan.wds import client
from maplestats_mcp.modules.statcan.wds.query import OBS_COLUMN_NAMES
from maplestats_mcp.shared.search import brief_description

SQL_TOOLS = (
    "wds_query_table",
    "wds_query_series",
    "eurostat_query_dataset",
    "oecd_query_dataset",
)


@pytest.mark.skipif(not config.get_query_series_enabled(), reason="the SQL tools are off")
async def test_the_search_line_of_a_sql_tool_names_the_table_and_its_columns():
    for name in SQL_TOOLS:
        tool = await server.mcp.get_tool(name)
        assert tool is not None
        line = brief_description(tool.description)
        assert "FROM obs" in line and not line.endswith("..."), name
        for column in ("ref_period (DATE)", "value", "geography"):
            assert column in line, (name, column)
            assert column.split()[0] in OBS_COLUMN_NAMES


def test_a_dimension_is_found_by_position_or_by_name_in_either_language():
    dimensions = [
        {
            "dimensionPositionId": 1,
            "dimensionNameEn": "Geography",
            "dimensionNameFr": "Géographie",
        },
        {"dimensionPositionId": 2, "dimensionNameEn": "Sex", "dimensionNameFr": "Sexe"},
    ]
    assert client._dimension_position("2", dimensions) == 2
    assert client._dimension_position(" geography ", dimensions) == 1
    assert client._dimension_position("Sexe", dimensions) == 2
    assert client._dimension_position("Age", dimensions) is None
    assert client._dimension_position("", dimensions) is None
