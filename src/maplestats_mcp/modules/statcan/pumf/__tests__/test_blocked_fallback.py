"""StatCan's PUMF search page is challenged: the answer comes from Borealis."""

from maplestats_mcp.modules.statcan.pumf import client
from maplestats_mcp.shared.errors import CloudflareChallenge


async def test_search_falls_back_to_borealis(monkeypatch):
    async def challenged(*args, **kwargs):
        raise CloudflareChallenge("challenged")

    async def deposits(query, lang, limit):
        return "from borealis"

    monkeypatch.setattr(client.reference, "search_data", challenged)
    monkeypatch.setattr(client, "_search_odesi", deposits)
    assert await client.search("labour") == "from borealis"
