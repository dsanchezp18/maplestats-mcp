"""A deadline reached while waiting on work that outlives the call says to call again."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from maplestats_mcp.shared import table_store, upstream_wait
from maplestats_mcp.shared.cache import cached_fetch
from maplestats_mcp.shared.error_hints import ErrorHintMiddleware
from maplestats_mcp.shared.timeouts import ToolTimeoutMiddleware


def _server(tool) -> FastMCP:
    server = FastMCP("t")
    server.add_middleware(ErrorHintMiddleware())  # same order as server.py
    server.add_middleware(ToolTimeoutMiddleware(1.0))
    server.tool(tool, name="read")
    return server


async def _refusal(client: Client, **arguments) -> str:
    with pytest.raises(ToolError) as caught:
        await client.call_tool("read", arguments)
    return str(caught.value)


async def test_a_conversion_that_outlives_the_call_is_worth_calling_again(monkeypatch, tmp_path):
    release = asyncio.Event()

    async def slow_build(table: bytes, target: Path, strict: bool, max_bytes: int) -> Path:
        await release.wait()
        return target

    monkeypatch.setattr(table_store, "_build", slow_build)

    async def read(lang: str = "en") -> str:
        path = await table_store.local_table(b"a\n1\n", strict=False, root=tmp_path, max_bytes=1)
        return path.suffix

    async with Client(_server(read)) as client:
        english = await _refusal(client)
        assert english.startswith("[upstream_unavailable] read did not finish within 1 s")
        assert "make the same call again" in english
        assert "narrow" not in english and "source is down" not in english
        assert "refaites le même appel" in await _refusal(client, lang="fr")
        release.set()
        result = await client.call_tool("read", {})
    assert result.data == ".parquet"


async def test_a_call_that_joined_another_calls_fetch_is_told_to_call_again():
    release = asyncio.Event()

    async def fetch() -> str:
        await release.wait()
        return "rows"

    owner = asyncio.create_task(cached_fetch("joined", 60, fetch))
    await asyncio.sleep(0)

    async def read() -> str:
        return (await cached_fetch("joined", 60, fetch))[0]

    async with Client(_server(read)) as client:
        text = await _refusal(client)
        assert text.startswith("[upstream_unavailable]") and "make the same call again" in text
        release.set()
        assert (await client.call_tool("read", {})).data == "rows"
    await owner


async def test_shared_work_is_counted_only_while_awaited():
    state = upstream_wait.UpstreamWait()
    token = upstream_wait.current.set(state)
    try:
        work = asyncio.get_running_loop().create_future()
        waiter = asyncio.create_task(upstream_wait.shared(work))
        await asyncio.sleep(0)
        assert state.on_shared == 1
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert state.on_shared == 0 and not work.cancelled()
    finally:
        upstream_wait.current.reset(token)
