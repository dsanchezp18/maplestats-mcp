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
        "ref_date",
        "geography",
        "products_and_product_groups",
        "value",
    ]
    assert data["ref_date"].dtype == pl.Date
    assert data.height == 6
    assert len(cpi.citation) == 2 and "18-10-0004" in cpi.citation[0]
    asked = len(client.asked)
    cpi.collect()
    assert len(client.asked) == asked
    assert base._steps == []


def test_displaying_a_query_runs_it_once() -> None:
    client = Replay()
    query = (
        ms.table("18-10-0004", client=client)
        .filter(geo=["Canada", "Alberta"], products="All-items")
        .tail(3)
    )
    assert "All-items" in repr(query) and "v41690973" in repr(query)
    assert "<table" in query._repr_html_()
    assert query.collect().height == 6

    broken = ms.query("no_such_tool", client=client)
    assert "Error" in repr(broken)


def test_series_cmhc_and_alberta() -> None:
    client = Replay()
    rates = ms.series(["FXUSDCAD", "V39079"], client=client).tail(3).collect()
    assert rates.group_by("series").len()["len"].to_list() == [3, 3]

    rents = ms.cmhc("Primary Rental Market/Vacancy Rate (%)", client=client)
    vacancy = rents.filter(geo="Toronto", dwelling_type="Apartment").tail(3)
    total = vacancy.collect().filter(pl.col("bedroom_type") == "Total")
    assert total["ref_date"].to_list()[-1] == dt.date(2026, 10, 1)
    assert "Toronto" in vacancy.citation[0]
    assert ms.isq is ms.quebec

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
    query = ms.quebec("t", client=Replay(pages))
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


def boc(arguments: dict[str, Any], values: dict[str, float], limits: str = "") -> Any:
    observations = [
        {"ref_date": day, "values": {"FXUSDCAD": value}}
        for day, value in values.items()
    ]
    result = {"observations": observations, "provenance": {"limits": limits}}
    arguments = {"series_names": ["FXUSDCAD"]} | arguments
    return {"tool": "boc_get_observations", "arguments": arguments, "result": result}


def test_the_whole_history_is_read_in_pages_and_steps_keep_their_order() -> None:
    client = Replay(
        [
            boc({"start_date": "1800-01-01"}, {"2026-01-05": 1.2}, "Trimmed to fit."),
            boc(
                {"start_date": "1800-01-01", "end_date": "2026-01-04"},
                {"2026-01-02": 1.4},
            ),
            boc({"recent": 1}, {"2026-01-05": 1.2}),
        ]
    )
    rate = ms.series("FXUSDCAD", client=client)
    assert rate.collect()["ref_date"].to_list() == [
        dt.date(2026, 1, 2),
        dt.date(2026, 1, 5),
    ]
    # The latest day is not above 1.3; the latest day above 1.3 is the 2nd.
    assert len(rate.tail(1).filter(pl.col("value") > 1.3)) == 0
    assert rate.filter(pl.col("value") > 1.3).tail(1)["value"].to_list() == [1.4]
    with pytest.raises(ms.MapleStatsError, match="No .*FXEURCAD"):
        rate.filter(pl.col("series") != "FXEURCAD").collect()


def test_an_expression_on_a_dimension_picks_members_and_typos_raise() -> None:
    client = Replay()
    table = ms.table("18-10-0004", client=client)
    picked = table.filter(pl.col("geo").is_in(["Canada", "Alberta"])).filter(
        products="All-items"
    )
    assert picked.tail(3).shape[0] == len(picked.tail(3)) == 6
    for wrong in (pl.col("geo") != "Cananda", ~pl.col("geo").is_in(["Cananda"])):
        with pytest.raises(ms.MapleStatsError, match="Close: 'Canada'"):
            table.filter(wrong).collect()
    with pytest.raises(AttributeError, match=r"\.collect\(\)"):
        table.to_something()


def test_missing_dimensions_are_listed_with_a_call_to_paste() -> None:
    said = (
        'Table 14100287 needs one member named for: Gender: "Total", "Men+" | '
        'Age group: "15 years and over" (9 members; ...). Fix: add each.'
    )

    class Refuses(Replay):
        def call_tool(self, tool: str, /, **arguments: Any) -> Any:
            raise ms.MapleStatsError(said)

    with pytest.raises(ms.MapleStatsError) as error:
        ms.table("14-10-0287", client=Refuses()).collect()
    assert "gender: 'Total', 'Men+'" in str(error.value)
    assert "filter(gender='Total', age_group='15 years and over')" in str(error.value)


def test_download_reads_a_zip_and_reports_a_bot_check(tmp_path: Path) -> None:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w") as zipped:
        csv = '"REF_DATE","GEO","SCALAR_ID","VALUE"\n"2026-11","Canada","0","6.5"\n'
        zipped.writestr("14100287.csv", "\ufeff" + csv)
    archive = tmp_path / "table.zip"
    archive.write_bytes(held.getvalue())

    data = ms.download("14-10-0287", zip=archive, cache=tmp_path).collect()
    assert data.to_dicts() == [
        {
            "ref_date": dt.date(2026, 11, 1),
            "geography": "Canada",
            "scalar_id": 0,
            "value": 6.5,
        }
    ]
    # The second read takes the Parquet file: no zip, no server.
    assert ms.download("14100287", cache=tmp_path).collect().height == 1

    challenge = httpx.MockTransport(
        lambda request: httpx.Response(403, headers={"cf-mitigated": "challenge"})
    )
    with pytest.raises(ms.MapleStatsError, match="bot check"):
        bulk._fetch_zip("https://test.invalid/t.zip", tmp_path / "no.zip", challenge)


def test_a_search_row_is_fetchable_and_a_failed_source_is_reported(client, server):
    hit = {
        "source": "cmhc",
        "id": "Primary Rental Market/Vacancy Rate (%)",
        "title": "Vacancy Rate",
        "kind": "table",
        "tool": "cmhc_get_table_options",
        "arguments": {
            "category_level_1": "Primary Rental Market",
            "category_level_2": "Vacancy Rate (%)",
        },
        "needs": [],
        "score": 1.0,
        "also_in": [],
    }
    failed = [{"reason": "timeout", "sources": ["abs", "ilo"]}]
    payload = {"results": [hit], "total_matches": 1, "failed": failed, "skipped": []}

    def answer(request):
        body = json.loads(request.content)
        if body["method"] != "tools/call":
            return None
        reply = {"structuredContent": payload, "content": []}
        message = {"jsonrpc": "2.0", "id": body["id"], "result": reply}
        return httpx.Response(200, json=message)

    server.override = answer
    with pytest.warns(UserWarning, match=r"abs \(timeout\)"):
        found = ms.search("vacancy", client=client)
    assert [issue["source"] for issue in found.failed] == ["abs", "ilo"]
    assert found["id"][0] == "Primary Rental Market/Vacancy Rate (%)"
    query = ms.query(found[0], client=client)
    assert query._tool == "cmhc_get_table_options"
    assert query._arguments == hit["arguments"]


def test_tail_after_frequency_is_not_sent_as_recent() -> None:
    # `recent` counts published observations: one month of days, not 12 months.
    query = ms.series("FXUSDCAD", frequency="monthly", client=Replay()).tail(12)
    local, latest, _, _ = query._plan(lambda where: False)
    assert latest is None and len(local) == 1


def test_ircc_sends_single_values_and_an_empty_group_by() -> None:
    arguments = {
        "table_id": "T",
        "filters": {"province_territory": "Alberta"},
        "group_by": [],
        "year_from": 2025,
        "sort": "period",
        "limit": 5000,
    }
    row = {"period": "2025", "dimensions": {}, "value": 5, "cells": 1}
    result = {"rows": [row], "total_matched": 1, "note": "", "provenance": {}}
    recorded = [
        {"tool": "ircc_monthly_query", "arguments": arguments, "result": result}
    ]
    query = ms.ircc("T", group_by=[], client=Replay(recorded))
    data = query.filter(province_territory="Alberta").between("2025").collect()
    assert data["ref_date"].to_list() == [dt.date(2025, 1, 1)]
