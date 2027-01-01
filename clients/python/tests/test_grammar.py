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
from maplestats import bulk, grammar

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


def _replay(tool: str, arguments: dict[str, Any], result: dict[str, Any]) -> Replay:
    return Replay([{"tool": tool, "arguments": arguments, "result": result}])


def test_code_notes_a_tail_applied_here() -> None:
    arguments = {"table": "MB-F12", "sector": "mobile"}
    result = {"observations": [{"year": 2025, "value": 1}], "provenance": {}}
    query = ms.crtc(
        "MB-F12", client=_replay("telecom_get_market_table", arguments, result)
    ).tail(1)
    query.collect()
    assert query._unapplied == ["tail 1"]


def test_ircc_refuses_part_of_a_year() -> None:
    arguments = {
        "table_id": "T",
        "period": "year",
        "year_from": 2025,
        "year_to": 2025,
        "sort": "period",
        "limit": 5000,
    }
    result = {
        "rows": [{"period": "2025", "dimensions": {}, "value": 5}],
        "total_matched": 1,
        "period": "year",
        "provenance": {},
    }
    client = _replay("ircc_monthly_query", arguments, result)
    query = ms.ircc("T", period="year", client=client)
    with pytest.raises(ms.MapleStatsError, match="only part of a year"):
        query.between("2025-01", "2025-06").collect()
    inside = pl.col("ref_date").is_between(dt.date(2025, 1, 1), dt.date(2025, 6, 30))
    whole = {k: v for k, v in arguments.items() if not k.startswith("year_")}
    client = _replay("ircc_monthly_query", whole, result)
    with pytest.raises(ms.MapleStatsError, match="only part of a year"):
        ms.ircc("T", period="year", client=client).filter(inside).collect()


def test_osfi_tail_of_every_institution_reads_the_history() -> None:
    def reply(*rows: tuple[str, str]) -> dict[str, Any]:
        found = [{"ref_date": d, "institution": who, "value": 1} for d, who in rows]
        return {"rows": found, "provenance": {}}

    class History(Replay):
        def call_tool(self, tool, /, *, detail=None, **arguments):
            if arguments.get("latest_n") == 1:
                return reply(("2026-01-31", "Open"))
            if arguments["start"] == "2026-01":
                return reply(("2026-01-31", "Open"))
            if arguments["start"] == "2025-01":
                return reply(("2025-12-31", "Open"), ("2025-03-31", "Closed"))
            raise ms.MapleStatsError("banks:M4 has no periods in that range")

    query = ms.osfi("banks:M4", "0488", "all", client=History()).tail(1)
    with pytest.warns(UserWarning):
        data = query.collect()
    assert sorted(data["institution"]) == ["Closed", "Open"]


def test_quebec_sends_english() -> None:
    assert ms.quebec("t", lang="en", client=Replay())._arguments["lang"] == "en"


def test_cmhc_periods_are_dated_in_every_form_it_writes() -> None:
    dated = {
        "2026/Q3": "2026-07-01",
        "2026/T3": "2026-07-01",
        "2026 October": "2026-10-01",
        "Oct 2026": "2026-10-01",
        "févr. 1990": "1990-02-01",
        "2009": "2009-01-01",
        "2026/Q5": None,
        "2026 jui": None,
        "Before 1960": None,
    }
    assert {period: grammar._cmhc_date(period) for period in dated} == dated


def test_a_value_withheld_for_confidentiality_says_so_in_status() -> None:
    # v110788194 (13-10-0096), 2021 and 2022, as the server sent them.
    unreliable = {"ref_period": "2021-01-01", "value": None, "security_level_code": 0}
    unreliable |= {"status": "too unreliable to be published"}
    withheld = {"ref_period": "2022-01-01", "value": None, "security_level_code": 1}
    withheld |= {"status": "normal", "security_level": "suppressed"}
    rows = grammar._series_rows({"observations": [unreliable, withheld]})
    assert [row["status"] for row in rows] == [
        "too unreliable to be published",
        "suppressed",
    ]
