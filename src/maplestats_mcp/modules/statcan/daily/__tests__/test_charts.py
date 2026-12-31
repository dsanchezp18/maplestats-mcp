"""The chart data tables of a Daily page, and the bot check on an article page."""

import pytest

from maplestats_mcp.modules.statcan.daily import charts
from maplestats_mcp.shared.errors import CloudflareChallenge

_BASE = "https://www150.statcan.gc.ca/n1/"
# The markup of a Daily chart page, read live on 2026-12-31 (261009/cg-a001-eng.htm).
_PAGE = """<main><h1>Chart 1<br/>Employment</h1>
<table><caption>Employment rate</caption><thead><tr><th></th><th>%</th></tr></thead>
<tbody><tr><th>August 2026</th><td>60.8</td></tr></tbody></table>
<div class="tableft-end"><div class="tableft-item">Source(s): table 14-10-0287-01.</div></div>
</main>"""


async def test_reads_a_chart_table(httpx_mock):
    url = _BASE + "daily-quotidien/261009/cg-a001-eng.htm"
    httpx_mock.add_response(url=url, html=_PAGE)
    table = (await charts.get_chart_data(url)).tables[0]
    assert (table.columns, table.rows) == (["", "%"], [["August 2026", "60.8"]])
    assert table.notes == ["Source(s): table 14-10-0287-01."]


async def test_bot_check_gives_the_citation(httpx_mock):
    url = _BASE + "pub/75-006-x/2026001/article/00010-eng.htm"
    httpx_mock.add_response(url=url, status_code=403, headers={"cf-mitigated": "challenge"})
    with pytest.raises(CloudflareChallenge, match="75-006-X, 2026001, article 00010"):
        await charts.get_chart_data(url)
