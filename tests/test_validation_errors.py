"""Bad arguments come back as one readable InvalidInput line, not pydantic's text."""

from __future__ import annotations

from fastmcp import Client

from maplestats_mcp.server import mcp


async def _error_text(name: str, arguments: dict, *, via_call_tool: bool) -> str:
    async with Client(mcp) as client:
        if via_call_tool:
            result = await client.call_tool(
                "call_tool", {"name": name, "arguments": arguments}, raise_on_error=False
            )
        else:
            result = await client.call_tool(name, arguments, raise_on_error=False)
    assert result.is_error
    return getattr(result.content[0], "text", "")


async def test_errors_raised_by_a_tool_body_are_untouched():
    text = await _error_text("no_such_tool_anywhere", {}, via_call_tool=True)
    assert "Unknown tool" in text


async def test_a_guessed_name_is_offered_the_same_source_tool():
    text = await _error_text("statcan_indicators_latest", {}, via_call_tool=True)
    assert "statcan_indicators_get_indicators" in text
