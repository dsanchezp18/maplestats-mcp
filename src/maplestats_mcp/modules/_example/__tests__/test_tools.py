from __future__ import annotations

from maplestats_mcp.modules._example.tools import example_echo


async def test_example_echo_returns_typed_model_with_provenance():
    result = await example_echo("hello")
    assert result.message == "hello"
    assert result.provenance.source == "example"
    assert result.provenance.cached is False
