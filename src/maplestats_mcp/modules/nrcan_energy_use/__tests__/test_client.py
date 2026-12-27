"""Tests for modules/nrcan_energy_use/client.py, shaped on live 2026-09-23 pages."""

from __future__ import annotations

import httpx
import pytest

from maplestats_mcp.modules.nrcan_energy_use import client, constants
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import UpstreamError, UpstreamUnavailable


@pytest.fixture(autouse=True)
def _clear_cache():
    cache_module._caches.clear()
    client._down_until = 0.0
    yield


_REAL_CHECK = client._check_reachable


@pytest.fixture(autouse=True)
def _host_reachable(monkeypatch):
    # The real check opens a TCP socket; tests of it call _REAL_CHECK directly.
    async def reachable(lang: str = "en") -> None:
        return None

    monkeypatch.setattr(client, "_check_reachable", reachable)
    monkeypatch.setattr(client, "_down_until", 0.0)


_MENU = """<html><body><div class="table">
<div class="row"><div class="col-xs-4"><a title="Table 1.1a"
 href="/corporate/statistics/neud/dpa/showTable.cfm?type=SH&sector=aaa&juris=ca&year=2019&rn=1&page=1">Table 1.1a</a></div>
<div class="col-xs-8">General characteristics by region</div></div>
<div class="row"><div class="col-xs-4"><a href="/corporate/statistics/neud/dpa/home.cfm">Home</a></div></div>
</div></body></html>"""


_LIST = """<a href="../../../menus/trends/comprehensive/trends_res_ab.cfm">Alberta</a>
<a href="../../../menus/trends/comprehensive/trends_tran_ca.cfm">Canada</a>"""


async def test_list_products_discovers_comprehensive_menus(httpx_mock):
    httpx_mock.add_response(url=constants.EN_ROOT + constants.COMPREHENSIVE_LIST, text=_LIST)
    result = await client.list_products("fr")
    assert [(m.sector, m.jurisdiction) for m in result.comprehensive] == [
        ("res", "ab"),
        ("tran", "ca"),
    ]
    assert result.comprehensive[0].sector_name == "Résidentiel"
    assert "sheu_2019" in [p.product for p in result.surveys]


async def test_list_tables_parses_menu_and_restores_sector_param(httpx_mock):
    httpx_mock.add_response(url=constants.EN_ROOT + "menus/sheu/2019/tables.cfm", text=_MENU)
    result = await client.list_tables("sheu_2019")
    assert len(result.tables) == 1
    table = result.tables[0]
    assert table.title == "General characteristics by region"
    assert table.table_key == "type=SH&sector=aaa&juris=ca&year=2019&rn=1&page=1"


# oee.nrcan.gc.ca refused or timed out every connection from here on 2026-10-03
# (five polite GETs: ConnectError, then ConnectTimeout), so no new live shape was
# captured; the tests below cover the client's error paths with mocked transports.

_MENU_URL = constants.EN_ROOT + "menus/sheu/2019/tables.cfm"


async def test_upstream_5xx_is_retried_then_upstream_error(httpx_mock):
    # get_raw retries 5xx three times before the client maps the status.
    for _ in range(3):
        httpx_mock.add_response(
            url=_MENU_URL, status_code=503, text="<html>Service Unavailable</html>"
        )
    with pytest.raises(UpstreamError, match="HTTP 503"):
        await client.list_tables("sheu_2019")
    assert len(httpx_mock.get_requests()) == 3


async def test_rate_limited_429_is_retried_and_can_recover(httpx_mock):
    httpx_mock.add_response(url=_MENU_URL, status_code=429, headers={"Retry-After": "0"})
    httpx_mock.add_response(url=_MENU_URL, text=_MENU)
    result = await client.list_tables("sheu_2019")
    assert [t.table_number for t in result.tables] == ["Table 1.1a"]
    assert len(httpx_mock.get_requests()) == 2


async def test_connection_failures_become_upstream_unavailable(httpx_mock):
    # The failure seen live on 2026-10-03: the host drops or never accepts the connection.
    for _ in range(3):
        httpx_mock.add_exception(httpx.ConnectTimeout("timed out"), url=_MENU_URL)
    with pytest.raises(UpstreamUnavailable):
        await client.list_tables("sheu_2019")
    assert len(httpx_mock.get_requests()) == 3
    # The next call fails at once, without another request.
    with pytest.raises(UpstreamUnavailable, match="could not be reached"):
        await client.get_table("type=SH&sector=aaa&juris=ca&year=2019&rn=1&page=1")
    assert len(httpx_mock.get_requests()) == 3
    # The survey list still answers, with the menus left out and the reason given.
    products = await client.list_products()
    assert len(products.surveys) == 11 and products.comprehensive == []
    assert "not loaded" in (products.provenance.limits or "")


async def test_unreachable_host_fails_fast_and_is_remembered(monkeypatch):
    # Live 2026-10-03: TCP connects to oee.nrcan.gc.ca:443 time out; each tool
    # used to wait about 67 s (60 s read timeout plus retries) before failing.
    calls = 0

    async def never_connects(host: str, port: int):
        nonlocal calls
        calls += 1
        raise TimeoutError

    monkeypatch.setattr(client.asyncio, "open_connection", never_connects)
    with pytest.raises(UpstreamUnavailable, match="did not accept a connection"):
        await _REAL_CHECK()
    with pytest.raises(UpstreamUnavailable, match="not accepting connections"):
        await _REAL_CHECK()
    assert calls == 1
    with pytest.raises(UpstreamUnavailable, match="n'accepte pas les connexions"):
        await _REAL_CHECK("fr")


async def test_list_products_keeps_the_static_surveys_when_the_site_is_down(monkeypatch):
    async def down(lang: str = "en") -> None:
        raise UpstreamUnavailable("nrcan_energy_use: host down")

    monkeypatch.setattr(client, "_check_reachable", down)
    result = await client.list_products()
    assert len(result.surveys) == len(constants.SURVEYS)
    assert result.comprehensive == []
    assert result.note is not None and "comprehensive" in result.note


# Comprehensive Energy Use Database, recorded live 2026-11-07 (trimmed): the
# tables now run to 2023, and the menu links carry year=2023. Page 0 shows
# 2000 and 2018-2023; page=1 holds 2000-2017. The h1 is empty, so the title
# comes from the caption, written with <br /> lines and a footnote <sup>.
_COMPREHENSIVE_MENU = """<div class="table">
       	<div class="row mrgn-bttm-md">
           	<div class="col-xs-4 col-sm-2 col-md-2"><a title="Table 1" href="/corporate/statistics/neud/dpa/showTable.cfm?type=CP&sector=res&juris=ab&year=2023&rn=1&page=0">Table 1:</a></div>
			<div class="col-xs-8 col-sm-9 col-md-10">Secondary Energy Use and <abbr title="Greenhouse Gas">GHG</abbr> Emissions by Energy Source</div>
		</div>
		<div class="row mrgn-bttm-md">
			<div class="col-xs-4 col-sm-2 col-md-2"><a title="Table 2" href="/corporate/statistics/neud/dpa/showTable.cfm?type=CP&sector=res&juris=ab&year=2023&rn=2&page=0">Table 2:</a></div>
			<div class="col-xs-8 col-sm-9 col-md-10">Households, Floor Space and Energy Use</div>
		</div></div>"""

_COMPREHENSIVE_KEY = "type=CP&sector=res&juris=ab&year=2023&rn=1&page=0"


async def test_comprehensive_menu_lists_2023_tables(httpx_mock):
    httpx_mock.add_response(
        url=constants.EN_ROOT + "menus/trends/comprehensive/trends_res_ab.cfm",
        text=_COMPREHENSIVE_MENU,
    )
    result = await client.list_tables("comprehensive", "res", "ab")
    assert [t.table_key for t in result.tables] == [
        _COMPREHENSIVE_KEY,
        "type=CP&sector=res&juris=ab&year=2023&rn=2&page=0",
    ]
    assert result.tables[0].title == "Secondary Energy Use and GHG Emissions by Energy Source"
