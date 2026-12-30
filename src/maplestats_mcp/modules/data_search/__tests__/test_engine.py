import asyncio

from maplestats_mcp.catalogue import read_catalogue
from maplestats_mcp.modules.data_search import engine
from maplestats_mcp.modules.data_search.sources import Candidate, Query, Source, all_sources


def _source(key, fetch):
    return Source(key, "federal", fetch, "data_search", upstream=True)


async def test_a_source_that_fails_or_is_slow_is_reported_and_the_rest_answer():
    async def good(q):
        return [Candidate("1", "Unemployment rate", "wds_search_cubes", {})]

    async def bad(q):
        raise RuntimeError("boom")

    async def slow(q):
        await asyncio.sleep(30)
        return []

    async def refused(q):
        raise ValueError("returned HTTP 403")

    sources = [
        _source(k, f)
        for k, f in (("good", good), ("bad", bad), ("slow", slow), ("refused", refused))
    ]
    outcomes = await engine.ask_all(sources, Query("unemployment", "en"), 1.0)

    assert {o.source.key: o.reason for o in outcomes} == {
        "good": None,
        "bad": "failed",
        "slow": "timeout",
        "refused": "blocked",
    }


def test_every_source_is_asked_or_reported_skipped():
    asked, skipped, _ = engine.select("building permits Ottawa", [])
    listed = [s.key for s in asked] + [k for issue in skipped for k in issue.sources]

    assert {s.key for s in all_sources()} <= set(listed)
    assert "arcgis_hub:ottawa" in [s.key for s in asked]


def test_fetch_tools_exist():
    catalogue = read_catalogue() or {}
    tools = {t["name"] for entry in catalogue.values() for t in entry["tools"]}

    assert {s.tool for s in all_sources() if s.key != "tools"} <= tools
