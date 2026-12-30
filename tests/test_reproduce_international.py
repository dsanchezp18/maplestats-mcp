"""Sources whose recorded request a script could not replay as is (reproduce/international.py)."""

from __future__ import annotations

from maplestats_mcp.modules.eurostat import client as eurostat_client
from maplestats_mcp.modules.reproduce import international


def _result(url: str, **fields):
    return {"provenance": {"url": url}, **fields}


async def test_eurostat_asks_for_csv_not_json_stat(monkeypatch):
    async def structure(code, lang):
        dims = [("freq", ["M"]), ("geo", ["DE"])]
        return {"dimensions": [{"id": i, "codes": [(c, {}) for c in cs]} for i, cs in dims]}, False

    monkeypatch.setattr(eurostat_client, "_structure", structure)
    url = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/une_rt_m?geo=DE"
    spec = await international.eurostat({}, _result(url + "&geo=US&sinceTimePeriod=2026-01"))
    assert spec.kind == "csv"
    assert spec.url.endswith("/sdmx/2.1/data/une_rt_m/.DE?format=SDMX-CSV&startPeriod=2026-01")


async def test_ons_reads_the_list_for_its_frequency():
    observations = [{"period": "2026-Q3", "value": 0.2}]
    result = _result("u", frequency="quarterly", series_id="IHYQ", observations=observations)
    spec = await international.ons({}, result)
    assert spec.records_path == ["quarters"]
    assert spec.filters[0].value == ["2026 Q3"]


async def test_gleif_ownership_writes_no_script_for_parents_and_keeps_the_record_whole():
    parents = _result("u", entity={"lei": "L"}, direction="parents")
    assert (await international.gleif_ownership({}, parents)).kind == "none"
    assert (await international.gleif_entity({}, parents)).single_object


async def test_worldbank_profile_reads_the_metadata_list():
    spec = await international.worldbank_profile({}, _result("https://x/metadata?format=json"))
    assert "metatype" in spec.native["python"].body
