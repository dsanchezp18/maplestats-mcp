from fastmcp import Client

from maplestats_mcp.server import mcp


async def test_a_wrong_name_called_directly_is_corrected():
    async with Client(mcp) as client:
        result = await client.call_tool_mcp("wds_serch_cubes", {})
    assert result.is_error
    assert "wds_search_cubes" in result.content[0].text
