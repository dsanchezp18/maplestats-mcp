"""The chainable queries against responses recorded from the hosted server.

fixtures/grammar.json holds the calls made on 2026-12-30 (tool, arguments,
result), with long lists shortened. The ISQ answer and the zip are made up.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest

import maplestats as ms
from maplestats import bulk

RECORDED = json.loads(
    (Path(__file__).parent / "fixtures" / "grammar.json").read_text(encoding="utf-8")
)


class Replay(ms.Client):
    """Answers call_tool from the recordings and keeps what was asked."""

    def __init__(self, recorded: list[dict[str, Any]] = RECORDED) -> None:
        super().__init__(url="https://test.invalid/mcp")
        self.recorded = recorded
        self.asked: list[tuple[str, dict[str, Any]]] = []

    def call_tool(
        self, tool: str, /, *, detail: str | None = None, **arguments: Any
    ) -> Any:
        self.asked.append((tool, arguments))
        for call in self.recorded:
            if call["tool"] == tool and call["arguments"] == arguments:
                return call["result"]
        raise AssertionError(f"No recording for {tool} {arguments}")


def test_table_query_is_lazy_and_tidy() -> None:
    client = Replay()
    base = ms.table("18-10-0004", client=client)
    cpi = base.filter(geo=["Canada", "Alberta"], products="All-items").tail(3)
    assert client.asked == []
    data = cpi.collect()
    assert data.columns[:4] == [
        "ref_period",
        "geography",
        "products_and_product_groups",
        "value",
    ]
    assert data["ref_period"].dtype == pl.Date
    assert data.height == 6
    assert len(cpi.citation) == 2 and "18-10-0004" in cpi.citation[0]
    asked = len(client.asked)
    cpi.collect()
    assert len(client.asked) == asked
    assert base._named == []


def test_series_cmhc_and_alberta() -> None:
    client = Replay()
    rates = ms.series(["FXUSDCAD", "V39079"], client=client).tail(3).collect()
    assert rates.group_by("series").len()["len"].to_list() == [3, 3]

    rents = ms.cmhc("Primary Rental Market", "Vacancy Rate (%)", client=client)
    vacancy = rents.filter(geo="Toronto", dwelling_type="Apartment").tail(3)
    total = vacancy.collect().filter(pl.col("bedroom_type") == "Total")
    assert total["date"].to_list()[-1] == dt.date(2026, 10, 1)
    assert "Toronto" in vacancy.citation[0]

    alberta = ms.alberta("UnemploymentRates_14100287", client=client)
    jobs = alberta.filter(geo="Alberta", sex="Both sexes", age="15 years and over")
    assert jobs.tail(3).collect().height == 3


def test_isq_reads_every_page_and_keeps_flags() -> None:
    def page(offset: int, region: str, flags: dict[str, str]) -> dict[str, Any]:
        arguments = {"table": "t", "lang": "fr", "offset": offset, "max_rows": 5000}
        result = {"kind": "dynamic", "returned_count": 1, "total_rows": 2}
        result |= {"rows": [{"Région": region, "2025": 1.0}], "flags": [flags]}
        return {"tool": "isq_get_table", "arguments": arguments, "result": result}

    pages = [page(0, "Montréal", {}), page(1, "Laval", {"2025": "p"})]
    query = ms.isq("t", client=Replay(pages))
    data = query.filter(region="laval").collect()
    assert data.to_dicts() == [{"Région": "Laval", "2025": 1.0, "2025 flag": "p"}]


def test_a_cut_result_raises() -> None:
    cut = [
        {
            "tool": "boc_get_observations",
            "arguments": {"series_names": ["FXUSDCAD"], "start_date": "1800-01-01"},
            "result": {"provenance": {"limits": "Trimmed to fit the budget."}},
        }
    ]
    query = ms.series("FXUSDCAD", client=Replay(cut)).filter(pl.col("value") > 1)
    with pytest.raises(ms.MapleStatsError, match="all the rows"):
        query.collect()


def test_download_reads_a_zip_and_reports_a_bot_check(tmp_path: Path) -> None:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w") as zipped:
        csv = '"REF_DATE","GEO","SCALAR_ID","VALUE"\n"2026-11","Canada","0","6.5"\n'
        zipped.writestr("14100287.csv", "\ufeff" + csv)
    archive = tmp_path / "table.zip"
    archive.write_bytes(held.getvalue())

    data = ms.download("14-10-0287", zip=archive, cache=tmp_path).collect()
    assert data.to_dicts() == [
        {"ref_date": "2026-11", "geo": "Canada", "scalar_id": 0, "value": 6.5}
    ]
    # The second read takes the Parquet file: no zip, no server.
    assert ms.download("14100287", cache=tmp_path).collect().height == 1

    challenge = httpx.MockTransport(
        lambda request: httpx.Response(403, headers={"cf-mitigated": "challenge"})
    )
    with pytest.raises(ms.MapleStatsError, match="bot check"):
        bulk._fetch_zip("https://test.invalid/t.zip", tmp_path / "no.zip", challenge)
