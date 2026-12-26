"""Tests on lines trimmed from NRCan's mineral production files (2026-10-03)."""

from __future__ import annotations

import httpx
import pytest

from maplestats_mcp.modules.nrcan_minerals import client, constants
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

_PAGE = """<html><body><main><form id="Form1"><select id="vYear" name="vYear">
<option value="2025" selected="selected">2025p</option><option value="2019">2019</option>
<option value="2018">2018</option></select></form></main></body></html>"""

# 2019 onward: quoted cells, a Symbol column, ".." and "x".
_NEW = (
    '﻿"Preliminary estimate of the mineral production in Canada, 2025(1),(2)","","",""\n'
    '"","","","","","","",""\n'
    '"Year","Type","Commodity","Province or Territory","Category","Value","Units","Symbol"\n'
    '"2025","Metals","Gold","Ontario","Quantity produced","74,883","Kilograms","p"\n'
    '"2025","Metals","Gold","Canada","Quantity shipped","184,456","Kilograms","p"\n'
    '"2025","Metals","Gold","Canada","Value of shipments","x","Thousands of dollars","p"\n'
    '"2025","Metals","Cobalt","Prince Edward Island","Quantity produced","..","Metric tonnes",""\n'
    '"2025","Metals","Iron, agglomerates(4)","Canada","Value of shipments","1,000",'
    '"Thousands of dollars","p"\n'
    '"2025","Metals","Iron, concentrates(4)","Canada","Value of shipments","2,000",'
    '"Thousands of dollars","p"\n'
    '"2025","Total annual mineral production, including coal¹(14)","Grand total","Canada",'
    '"Value of shipments","69,317,583","Thousands of dollars","p"\n'
    '"Source: Statistics Canada","","","","","","",""\n'
)
# 1990-2018: no Symbol column, plain decimals, historical grand totals.
_OLD = (
    '﻿"Mineral production in Canada, 2018",,,,,,\n'
    ",,,,,,\n"
    "Year,Commodity,Commodity Group,Province/Territory,Value Type,Units,Value\n"
    "2018,Gold,Metals,Canada,Quantity shipped,kilograms,191881.859\n"
    "2018,Gold,Metals,Canada,Value of shipments,thousands of dollars,\n"
    "2018,Iron ore,Metals,Canada,Value of shipments,thousands of dollars,x\n"
    '2018,"Grand total, 2017","Historical data (1988 - 2018), by Province or Territory",'
    "Canada,Value of shipments,thousands of dollars,45323180.277\n"
    '2018,"Grand total, 2018","Historical data (1988 - 2018), by Province or Territory",'
    "Canada,Value of shipments,thousands of dollars,49049260\n"
    "(1) Marketable production.,,,,,,\n"
    "Source: Natural Resources Canada,,,,,,\n"
)


def _mock(httpx_mock, *years: int) -> None:
    httpx_mock.add_response(url=constants.ANNUAL_PAGE, text=_PAGE)
    for year in years:
        body = _OLD if year <= 2018 else _NEW.replace("2025", str(year))
        httpx_mock.add_response(url=constants.CSV_URL.format(year=year), text=body)


def test_names_and_values():
    assert client.clean_name("Lime¹(10)") == "Lime"
    assert client.clean_name("Potash (K₂O)(3)") == "Potash (K₂O)"
    assert client.clean_name("in Canada, 2025(1),(2)") == "in Canada, 2025"
    assert client.parse_value("2,309", "p") == (2309.0, "preliminary")
    assert client.parse_value("x") == (None, "confidential")
    assert client.parse_value("..") == (None, "not_available")
    assert client.parse_value("27058554.021") == (27058554.021, "final")
    # 1991-1998 files mark revised values with a trailing "ʳ".
    assert client.parse_value("386 ʳ") == (386.0, "final")
    assert client.parse_years(_PAGE) == [2025, 2019, 2018]


def test_both_layouts():
    new = client.parse_csv(_NEW, 2025)
    assert new.title == "Preliminary estimate of the mineral production in Canada, 2025"
    assert new.rows[0].commodity == "Gold" and new.rows[0].symbol == "preliminary"
    assert new.rows[-1].group == "Total annual mineral production, including coal"
    old = client.parse_csv(_OLD, 2018)
    assert [(r.commodity, r.year, r.value) for r in old.rows[-2:]] == [
        ("Grand total", 2017, 45323180.277),
        ("Grand total", 2018, 49049260.0),
    ]
    assert old.rows[1].symbol == "not_available"
    with pytest.raises(UpstreamError):
        client.parse_csv("<html>error</html>", 2018)


async def test_production_filters(httpx_mock):
    _mock(httpx_mock, 2025)
    latest = await client.get_production(commodity="gold", province="ca", category="quantity")
    assert latest.year == 2025 and latest.preliminary
    assert [(r.category, r.value) for r in latest.rows] == [("Quantity shipped", 184456.0)]
    assert "Iron, concentrates" in latest.commodities
    with pytest.raises(NotFound):
        await client.get_production(1989)
    with pytest.raises(InvalidInput):
        await client.get_production(province="Atlantis")


async def test_french_provenance_notes_and_errors(httpx_mock):
    _mock(httpx_mock, 2025)
    result = await client.get_production(commodity="gold", lang="fr")
    assert (result.provenance.freshness or "").startswith("annuelle : une estimation")
    assert "lignes dans le fichier 2025" in (result.provenance.coverage or "")
    assert "anglais seulement" in (result.provenance.limits or "")
    assert (result.provenance.licence or "").startswith("Avis de Ressources naturelles Canada")
    with pytest.raises(InvalidInput, match="province inconnue"):
        await client.get_production(province="Atlantis", lang="fr")
    with pytest.raises(NotFound, match="^Aucune correspondance trouvée : nrcan_minerals"):
        await client.get_production(1989, lang="fr")


def test_short_rows_and_unread_values_are_counted():
    body = _OLD.replace(
        "2018,Iron ore,Metals,Canada,Value of shipments,thousands of dollars,x\n",
        "2018,Iron ore,Metals,Canada,Value of shipments,thousands of dollars,see note\n"
        "2018,Copper,Metals,Canada\n",
    )
    data = client.parse_csv(body, 2018)
    assert data.short_rows == 1
    iron = next(r for r in data.rows if r.commodity == "Iron ore")
    assert iron.value is None and iron.value_as_published == "see note"
    note = client._quality_note([data], list(data.rows), "en") or ""
    assert "fewer cells than the header: 1" in note
    assert "value_as_published: 1" in note


async def test_series_names_the_group_kept_when_several_match(httpx_mock):
    httpx_mock.add_response(url=constants.ANNUAL_PAGE, text=_PAGE)
    body = _NEW.replace(
        '"Source: Statistics Canada"',
        '"2025","Non-metals","Gold","Canada","Value of shipments","5","Thousands of dollars","p"'
        '\n"Source: Statistics Canada"',
    )
    httpx_mock.add_response(url=constants.CSV_URL.format(year=2025), text=body)
    gold = await client.get_series("gold", from_year=2025)
    assert gold.points[0].value is None and gold.points[0].group == "Metals"
    assert "first group's row is shown: 2025 (Metals)" in gold.note


async def test_series_across_layouts(httpx_mock):
    _mock(httpx_mock, 2018, 2019, 2025)
    gold = await client.get_series("gold", category="quantity_shipped")
    assert [(p.year, p.value, p.units) for p in gold.points] == [
        (2018, 191881.859, "kilograms"),
        (2019, 184456.0, "Kilograms"),
        (2025, 184456.0, "Kilograms"),
    ]
    total = await client.get_series("Grand total")
    # The 2018 file's 2017 grand total is not taken as a 2018 point.
    assert (total.points[0].year, total.points[0].value) == (2018, 49049260.0)
    # "iron" is one commodity before 2019 and two after.
    iron = await client.get_series("iron")
    assert [p.year for p in iron.points] == [2018] and iron.missing_years == [2019, 2025]
    assert "Iron, agglomerates" in iron.note
    with pytest.raises(InvalidInput):
        await client.get_series("gold", category="tonnes")


@pytest.mark.parametrize(
    ("lang", "words"),
    [
        ("en", "totals up to 2001 include crude oil, natural gas"),
        ("fr", "totaux jusqu'en 2001 comprennent le pétrole brut"),
    ],
)
async def test_a_total_across_2001_says_oil_and_gas_leave_it(httpx_mock, lang, words):
    page = _PAGE.replace("2025", "2002").replace("2019", "2001").replace("2018", "2000")
    httpx_mock.add_response(url=constants.ANNUAL_PAGE, text=page)
    for year in (2000, 2001, 2002):
        body = _OLD.replace("2018", str(year))
        httpx_mock.add_response(url=constants.CSV_URL.format(year=year), text=body)
    across = await client.get_series("Grand total", from_year=2000, lang=lang)
    assert [p.year for p in across.points] == [2000, 2001, 2002]
    assert words in across.note
    # One side of the break, or one mineral: nothing to say.
    for one in (
        await client.get_series("Grand total", to_year=2001, lang=lang),
        await client.get_series("gold", from_year=2000, lang=lang),
    ):
        assert words not in one.note


# A year's file is read only up to the cap. The first body declares no
# Content-Length and never ends, so a reader that buffers it would not return.


class _EndlessBody(httpx.AsyncByteStream):
    def __init__(self, chunk: int = 1024) -> None:
        self.chunk = chunk
        self.sent = 0

    async def __aiter__(self):
        while True:
            self.sent += self.chunk
            yield b"x" * self.chunk


async def test_file_over_the_cap_stops_the_read(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "MAX_FILE_BYTES", 10_000)
    body = _EndlessBody()
    httpx_mock.add_response(url=constants.ANNUAL_PAGE, text=_PAGE)
    httpx_mock.add_response(url=constants.CSV_URL.format(year=2025), stream=body)
    with pytest.raises(UpstreamError, match="larger than 10,000 bytes"):
        await client.get_production(2025)
    assert body.sent < 10_000 + 4 * body.chunk


async def test_file_declared_over_the_cap_is_refused_unread(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "MAX_FILE_BYTES", 10_000)
    httpx_mock.add_response(url=constants.ANNUAL_PAGE, text=_PAGE)
    httpx_mock.add_response(url=constants.CSV_URL.format(year=2025), content=b"x" * 20_000)
    with pytest.raises(UpstreamError, match="is 20,000 bytes"):
        await client.get_production(2025)


async def test_year_without_a_file_redirects_off_the_portal_and_is_not_found(httpx_mock):
    # Checked live 2026-10-17: a missing file answers 302 to www.nrcan.gc.ca/error.
    httpx_mock.add_response(url=constants.ANNUAL_PAGE, text=_PAGE)
    httpx_mock.add_response(
        url=constants.CSV_URL.format(year=2025),
        status_code=302,
        headers={"location": "https://www.nrcan.gc.ca/error"},
    )
    with pytest.raises(NotFound, match="redirects off the portal"):
        await client.get_production(2025)
    assert len(httpx_mock.get_requests()) == 2


def test_unquoted_thousands_are_put_back_together():
    # As published for 1990-2014: the total reads "19,375,536 ʳ" without quotes, and
    # $19.4 billion came back as 19.
    header = _OLD[: _OLD.index("2018,Gold")]
    group = "Total,Nonmetals,Canada,Value of shipments,thousands of dollars"
    text = (
        header
        + f"2008,{group},19,375,536 ʳ\n"
        + f"2008,{group},1,234.5\n"
        + f"2008,{group},19,3,536\n"
        + f"2008,{group},386,\n"
    )
    rows = client.parse_csv(text, 2008).rows
    assert [r.value for r in rows] == [19375536.0, 1234.5, None, 386.0]
