"""The ChatGPT profile (maplestats_mcp/chatgpt.py): its list is all it can run.

OpenAI's plugin guideline 6.2b (read 2026-12-24): every operation a model can call is its
own tool with a description, an input schema and annotations, and no generic executor
reaches an operation that is not listed.
"""

from __future__ import annotations

import asyncio
import json
import re

import httpx
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from mcp.types import TextContent

from maplestats_mcp import catalogue, chatgpt
from maplestats_mcp.shared import error_hints

GATEWAY = {"search_tools", "call_tool", "plan_query"}


@pytest.fixture(scope="module")
def server():
    # A setting the hosted server turns on (.github/workflows/docker.yml).
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MAPLE_QUERY_SERIES", "1")
        yield chatgpt.build_chatgpt_server()


@pytest.fixture(scope="module")
def every_tool() -> set[str]:
    modules = catalogue.read_catalogue() or {}
    return {tool["name"] for entry in modules.values() for tool in entry["tools"]}


async def test_lists_exactly_the_reviewed_tools(server):
    async with Client(server) as client:
        listed = await client.list_tools()
    assert [tool.name for tool in listed] == list(chatgpt.TOOLS)
    assert not GATEWAY & {tool.name for tool in listed}


async def test_every_tool_is_complete_and_read_only(server):
    async with Client(server) as client:
        for tool in await client.list_tools():
            assert tool.title and tool.description, tool.name
            assert tool.input_schema["type"] == "object", tool.name
            hints = tool.annotations
            assert hints is not None, tool.name
            assert hints.read_only_hint is True, tool.name
            assert hints.destructive_hint is False, tool.name
            assert hints.open_world_hint is not None, tool.name


async def test_no_text_sends_the_model_to_an_unlisted_tool(server, every_tool):
    unlisted = (every_tool | GATEWAY) - set(chatgpt.TOOLS)
    named = re.compile(r"(?<![a-z0-9_])(?:" + "|".join(sorted(unlisted)) + r")(?![a-z0-9_])")
    async with Client(server) as client:
        texts = {
            t.name: (t.description or "") + json.dumps(t.input_schema)
            for t in await client.list_tools()
        }
    texts["instructions"] = chatgpt.INSTRUCTIONS
    for name, text in texts.items():
        assert not named.findall(text), name
        assert "docs://" not in text, name


async def test_every_description_edit_still_applies(server):
    from maplestats_mcp.server import mcp

    for name, edits in chatgpt._DESCRIPTION_EDITS.items():
        full = await mcp.get_tool(name)
        assert full is not None and full.description
        for old, _ in edits:
            assert chatgpt._flexible(old).search(full.description), f"{name}: {old!r}"


async def test_the_listing_stays_small(server):
    async with Client(server) as client:
        listed = await client.list_tools()
    size = sum(len(json.dumps([t.name, t.title, t.description, t.input_schema])) for t in listed)
    assert size < 120_000, size


@pytest.mark.parametrize("name", [*sorted(GATEWAY), "salary_search", "wds_get_series_info"])
async def test_an_unlisted_tool_cannot_run(server, name):
    async with Client(server) as client:
        with pytest.raises(ToolError) as raised:
            await client.call_tool(name, {"name": "boc_get_series", "arguments": {}})
    # The name asked for may be echoed; nothing may point at a gateway tool as a fix.
    assert not GATEWAY & set(re.findall(r"\w+", str(raised.value).replace(name, "")))


async def test_reproduce_code_does_not_run_an_unlisted_tool(server):
    async with Client(server) as client:
        for wanted in ("gazette_list_issues", "call_tool", "maplestats.boc_get_series"):
            with pytest.raises(ToolError, match="must be one of the data tools"):
                await client.call_tool(
                    "reproduce_code", {"tool_name": wanted, "arguments": {}, "language": "r"}
                )


async def test_no_resources_or_prompts(server):
    async with Client(server) as client:
        assert await client.list_resources() == []
        assert await client.list_resource_templates() == []
        assert await client.list_prompts() == []
        with pytest.raises(Exception, match="docs://catalogue|[Nn]ot found|[Uu]nknown"):
            await client.read_resource("docs://catalogue")


async def test_results_are_brief_unless_asked(server, httpx_mock):
    httpx_mock.add_response(
        json={
            "terms": {"url": "https://www.bankofcanada.ca/terms/"},
            "seriesDetail": {
                "FXUSDCAD": {"label": "USD/CAD", "description": "US dollar", "dimension": {}}
            },
            "observations": [
                {"d": f"2026-12-{day:02d}", "FXUSDCAD": {"v": "1.37"}} for day in range(1, 20)
            ],
        },
        is_reusable=True,
        is_optional=True,
    )
    arguments = {"series_names": ["FXUSDCAD"], "recent": 19}
    async with Client(server) as client:
        brief = await client.call_tool("boc_get_observations", arguments)
        full = await client.call_tool("boc_get_observations", {**arguments, "detail": "full"})
    assert brief.structured_content and full.structured_content
    assert brief.structured_content["observations"]["format"] == "csv"
    assert len(full.structured_content["observations"]) == 19


def test_no_error_hint_names_an_unlisted_tool():
    texts = [text for _, en, fr in error_hints._HINTS for text in (en, fr)]
    for text in [*texts, *error_hints._FALLBACK]:
        cleaned = chatgpt.without_unlisted(f"[x] It failed. {text}")
        assert not chatgpt.names_unlisted(cleaned)
        assert cleaned.startswith("[x] It failed.")
        assert "  " not in cleaned and " ," not in cleaned, cleaned


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Nothing to cut: listed tools, and field names that only look like tools.
        (
            "Read it with wds_get_cube_metadata (example_coordinates).",
            "Read it with wds_get_cube_metadata (example_coordinates).",
        ),
        # The clause that names it; a parenthesis; the second of two tools; the sentence.
        (
            "Not when a period was first published: statcan_daily_search_archive gives the date.",
            "Not when a period was first published.",
        ),
        (
            "Check the vector (wds_get_series_info) and the window.",
            "Check the vector and the window.",
        ),
        (
            "Take the id from statcan_daily_get_releases or statcan_daily_search_archive.",
            "Take the id from statcan_daily_get_releases.",
        ),
        ("It is revised. Fix: call wds_get_series_as_of.", "It is revised."),
        # A family of tools, one of the full server's pages, French, an abbreviation.
        (
            "The CIMT database (cimt_ tools) is customs basis.",
            "The CIMT database is customs basis.",
        ),
        ("Retry once; docs://status lists every paused source.", "Retry once."),
        (
            "Vérifiez le vecteur (wds_get_series_info), p. ex. v41690973. Voir search_tools.",
            "Vérifiez le vecteur, p. ex. v41690973.",
        ),
        ("See sdmx_get_data.", ""),
    ],
)
def test_a_text_loses_only_what_names_an_unlisted_tool(text, expected):
    assert chatgpt.without_unlisted(text) == expected


async def test_results_do_not_name_an_unlisted_tool():
    from fastmcp import FastMCP

    app = FastMCP("x")
    # A table whose last column is a note, as ckan_list_portals writes it.
    rows = 'id,note\na,"Kept, as it is."\nb,'
    data = {
        "value": 1.5,
        "note": "See wds_get_code_sets.",
        "empty": "",
        "csv": rows + "See sdmx_get_data.",
        "provenance": {"caveats": ["Kept.", "See plan_query.", "Revised (sdmx_space_ tools)."]},
    }

    @app.tool
    def boc_get_series() -> dict:
        return data

    app.add_middleware(chatgpt.ProfileTextMiddleware())
    async with Client(app) as client:
        result = await client.call_tool("boc_get_series", {})
    expected = {
        "value": 1.5,
        "empty": "",
        "csv": rows,
        "provenance": {"caveats": ["Kept.", "Revised."]},
    }
    assert result.structured_content == expected
    (block,) = result.content
    assert isinstance(block, TextContent)
    assert json.loads(block.text) == expected  # the two never disagree


async def test_the_full_profile_lists_every_tool_and_no_executor(every_tool, monkeypatch):
    monkeypatch.setenv("MAPLE_QUERY_SERIES", "1")
    monkeypatch.setenv("MAPLE_PUMF_TABULATE", "1")
    async with Client(chatgpt.build_chatgpt_server(chatgpt.full_profile())) as client:
        listed = await client.list_tools()
        with pytest.raises(ToolError):
            await client.call_tool("call_tool", {"name": "boc_get_series", "arguments": {}})
    assert {t.name for t in listed} == every_tool | {chatgpt.GUIDE_TOOL}
    texts = [json.dumps([t.name, t.description, t.input_schema]) for t in listed]
    assert not re.search(r"search_tools|call_tool", " ".join(texts))
    assert sum(map(len, texts)) < 400_000  # about 100,000 tokens


def test_the_full_server_is_untouched():
    from maplestats_mcp.server import mcp

    assert not any(isinstance(t, chatgpt.ListedToolsTransform) for t in mcp.transforms)


async def test_both_addresses_are_served_over_http(monkeypatch):
    monkeypatch.setenv("MAPLE_PRELOAD", "0")
    from maplestats_mcp import asgi

    app = asgi.build_asgi_app()
    headers = {"accept": "application/json, text/event-stream"}
    hello = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    }

    started, stop, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def receive():
        if not started.is_set():
            return {"type": "lifespan.startup"}
        await stop.wait()
        return {"type": "lifespan.shutdown"}

    async def send(message):
        assert "failed" not in message["type"], message
        (started if "startup" in message["type"] else stopped).set()

    lifespan = asyncio.create_task(app({"type": "lifespan", "asgi": {}}, receive, send))
    await asyncio.wait_for(started.wait(), 30)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
            names = {}
            for path in ("/mcp", "/mcp/", chatgpt.PATH, chatgpt.PATH + "/"):
                answer = await http.post(path, json=hello, headers=headers)
                assert answer.status_code == 200, (path, answer.text)
                found = re.search(r'"serverInfo":\{[^}]*?"name":"([^"]+)"', answer.text)
                assert found, answer.text
                names[path] = found[1]
            # A spelling the limits do not know must not be served: they would be skipped.
            # Nor redirected: behind a TLS proxy the redirect pointed at plain http.
            unknown = [
                p + end for p in ("/mcp", chatgpt.PATH) for end in ("//", "///", "%0A", "/%0A")
            ]
            for path in unknown:
                answer = await http.post(path, json=hello, headers=headers)
                assert answer.status_code == 404, (path, answer.status_code)
        assert names["/mcp"] == names["/mcp/"] == "maplestats-mcp"
        assert names[chatgpt.PATH] == names[chatgpt.PATH + "/"] == "maplestats-chatgpt"
    finally:
        stop.set()
        await asyncio.wait_for(lifespan, 30)
    assert stopped.is_set()


@pytest.mark.parametrize("path", ["/mcp", "/mcp/", chatgpt.PATH, chatgpt.FULL_PATH])
async def test_every_accepted_spelling_goes_through_the_checks(path, monkeypatch):
    from maplestats_mcp import asgi

    monkeypatch.setenv("MAPLE_AUTH_TOKEN", "secret")
    monkeypatch.setenv("MAPLE_RATE_LIMIT_REQUESTS", "2")
    transport = httpx.ASGITransport(app=asgi.build_asgi_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as http:
        foreign = await http.post(path, json={}, headers={"origin": "https://evil.example"})
        assert foreign.status_code == 403
        statuses = [(await http.post(path, json={})).status_code for _ in range(3)]
    assert statuses == [401, 401, 429]
