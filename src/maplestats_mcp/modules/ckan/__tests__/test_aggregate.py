"""ckan_datastore_aggregate: SQL on portals that allow it, a capped scan elsewhere.

Fixtures recorded 2026-12-05: 30 rows of Toronto's TTC subway delays since 2025
(resource 6088e14f-...; Toronto has no datastore_search_sql) and the answer of
Montréal's datastore_search_sql to a cyclist-collision query (resource 05deae93-...).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from maplestats_mcp.modules.ckan import aggregate, constants
from maplestats_mcp.modules.ckan.schemas import Condition
from maplestats_mcp.shared.errors import InvalidInput

_FIXTURES = Path(__file__).parent / "fixtures"
_TORONTO = json.loads((_FIXTURES / "toronto_ttc_delays_slice.json").read_text(encoding="utf-8"))
_MONTREAL = json.loads((_FIXTURES / "montreal_collisions_sql.json").read_text(encoding="utf-8"))
_TTC = "6088e14f-e46e-4f5c-9daa-dea1359ad396"
_COLLISIONS = "05deae93-d9fc-4acb-9779-e0942b5e962f"


def _ok(result: Any) -> dict[str, Any]:
    return {"success": True, "result": result}


def _resource(httpx_mock, rid: str) -> None:
    httpx_mock.add_response(
        url=re.compile(r".*/action/resource_show\?.*"),
        json=_ok({"id": rid, "package_id": "pkg1", "url": "https://example.ca/x.csv"}),
    )


def _schema(httpx_mock, schema: dict[str, Any], total: int | None = None) -> None:
    httpx_mock.add_response(
        url=re.compile(r".*/action/datastore_search\?.*limit=0.*"),
        json=_ok({"fields": schema["fields"], "total": total or schema["total"], "records": []}),
    )


def _page(httpx_mock, records: list[dict[str, Any]], total: int, offset: int) -> None:
    httpx_mock.add_response(
        url=re.compile(rf".*/action/datastore_search\?.*offset={offset}(&.*)?$"),
        json=_ok({"fields": _TORONTO["page"]["fields"], "records": records, "total": total}),
    )


async def test_sql_portal_groups_on_the_server(httpx_mock):
    _resource(httpx_mock, _COLLISIONS)
    _schema(httpx_mock, _MONTREAL["schema"])
    httpx_mock.add_response(
        url=re.compile(r".*/action/datastore_search_sql$"),
        method="POST",
        json=_ok(_MONTREAL["sql"]),
    )
    result = await aggregate.datastore_aggregate(
        "montreal",
        _COLLISIONS,
        group_by=["AN"],
        metrics=["count", "sum:NB_VICTIMES_VELO"],
        where=[
            Condition(column="GRAVITE", op="in", value=["Mortel", "Grave"]),
            Condition(column="NB_VICTIMES_VELO", op=">", value=0),
        ],
        order="groups",
        limit=20,
    )
    assert result.method == "sql"
    assert result.sql is not None
    assert "\"GRAVITE\" IN ('Mortel', 'Grave')" in result.sql
    assert '"NB_VICTIMES_VELO" > 0' in result.sql
    assert result.groups[0] == {"AN": 2012, "count": 32, "sum:NB_VICTIMES_VELO": 32}
    assert result.rows_matched == sum(g["count"] for g in result.groups)
    # The SELECT went in a POST body: Montréal's front end drops a GET holding quotes.
    sent = [r for r in httpx_mock.get_requests() if r.url.path.endswith("datastore_search_sql")]
    assert sent[0].method == "POST"
    assert json.loads(sent[0].content)["sql"] == result.sql


async def test_refused_sql_falls_back_to_the_scan(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "DATASTORE_ROWS_MAX", 1000)
    _resource(httpx_mock, _COLLISIONS)
    _schema(httpx_mock, _MONTREAL["schema"])
    httpx_mock.add_response(
        url=re.compile(r".*/action/datastore_search_sql$"),
        method="POST",
        status_code=403,
        json={"success": False, "error": {"__type": "Authorization Error", "message": "no"}},
    )
    rows = [{"AN": 2020, "GRAVITE": "Mortel"}, {"AN": 2020, "GRAVITE": "Grave"}]
    httpx_mock.add_response(
        url=re.compile(r".*/action/datastore_search\?.*offset=0.*"),
        json=_ok({"fields": [], "records": rows, "total": 2}),
    )
    result = await aggregate.datastore_aggregate(
        "montreal",
        _COLLISIONS,
        group_by=["GRAVITE"],
        where=[Condition(column="AN", op="=", value=2020)],
    )
    assert result.method == "scan"
    assert result.sql is None
    assert {g["GRAVITE"]: g["count"] for g in result.groups} == {"Mortel": 1, "Grave": 1}
    assert result.provenance.limits and "refused the SQL" in result.provenance.limits
    scan = next(r for r in httpx_mock.get_requests() if "offset=0" in str(r.url))
    # The '=' condition went to the portal as an exact-match filter.
    assert json.loads(scan.url.params["filters"]) == {"AN": 2020}


async def test_scan_pages_and_totals_numbers_stored_as_text(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "DATASTORE_ROWS_MAX", 10)
    records = [dict(r) for r in _TORONTO["page"]["records"]]
    records[3] = {**records[3], "Min Delay": "n/a"}  # a stray word is skipped, not fatal
    _resource(httpx_mock, _TTC)
    _schema(httpx_mock, _TORONTO["schema"])
    for offset in (0, 10, 20):
        _page(httpx_mock, records[offset : offset + 10], len(records), offset)
    result = await aggregate.datastore_aggregate(
        "toronto",
        _TTC,
        group_by=["Code"],
        metrics=["sum:Min Delay", "count"],
        where=[Condition(column="Date", op="starts_with", value="2025-06")],
        limit=1000,
    )
    expected: Counter[str] = Counter()
    numeric = set()
    for r in records:
        if r["Min Delay"].strip().isdigit():
            expected[r["Code"]] += int(r["Min Delay"])
            numeric.add(r["Code"])
    got = {g["Code"]: g["sum:Min Delay"] for g in result.groups}
    assert got == {
        r["Code"]: (expected[r["Code"]] if r["Code"] in numeric else None) for r in records
    }
    assert result.method == "scan"
    assert result.rows_scanned == len(records)
    assert result.rows_matched == len(records)
    assert result.skipped_values == {"sum:Min Delay": 1}
    sums = [g["sum:Min Delay"] for g in result.groups if g["sum:Min Delay"] is not None]
    assert sums == sorted(sums, reverse=True)
    first = next(r for r in httpx_mock.get_requests() if "offset=0" in str(r.url))
    assert first.url.params["fields"] == "Code,Min Delay,Date"
    assert first.url.params["limit"] == "10"


async def test_scan_comparisons_on_text_numbers_and_dates(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "DATASTORE_ROWS_MAX", 1000)
    records = [
        {"Date": "2025-03-01", "Code": "A", "Min Delay": "12"},
        {"Date": "2025-03-31", "Code": "A", "Min Delay": "3"},
        {"Date": "2025-04-01", "Code": "B", "Min Delay": "40"},
        {"Date": "2025-03-15", "Code": "B", "Min Delay": ""},
    ]
    _resource(httpx_mock, _TTC)
    _schema(httpx_mock, _TORONTO["schema"])
    _page(httpx_mock, records, len(records), 0)
    result = await aggregate.datastore_aggregate(
        "toronto",
        _TTC,
        metrics=["count", "max:Min Delay"],
        where=[
            Condition(column="Date", op=">=", value="2025-03-01"),
            Condition(column="Date", op="<", value="2025-04-01"),
            Condition(column="Min Delay", op=">", value=5),
        ],
    )
    assert result.groups == [{"count": 1, "max:Min Delay": 12}]
    assert result.rows_matched == 1


async def test_scan_refuses_a_table_over_the_row_cap(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "AGGREGATE_SCAN_MAX_ROWS", 20)
    _resource(httpx_mock, _TTC)
    _schema(httpx_mock, _TORONTO["schema"])
    _page(httpx_mock, _TORONTO["page"]["records"], 50682, 0)
    with pytest.raises(InvalidInput, match="at most 20"):
        await aggregate.datastore_aggregate("toronto", _TTC, group_by=["Code"])


async def test_scan_past_the_time_limit_returns_nothing(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "DATASTORE_ROWS_MAX", 10)
    monkeypatch.setattr(constants, "aggregate_scan_seconds", lambda: -1.0)
    _resource(httpx_mock, _TTC)
    _schema(httpx_mock, _TORONTO["schema"])
    _page(httpx_mock, _TORONTO["page"]["records"][:10], 30, 0)
    with pytest.raises(InvalidInput, match="nothing is returned"):
        await aggregate.datastore_aggregate("toronto", _TTC, group_by=["Code"])


async def test_unknown_columns_and_bad_metrics_are_refused(httpx_mock):
    _resource(httpx_mock, _TTC)
    _schema(httpx_mock, _TORONTO["schema"])
    with pytest.raises(InvalidInput, match="unknown column"):
        await aggregate.datastore_aggregate("toronto", _TTC, group_by=["Codes"])
    with pytest.raises(InvalidInput, match="not understood"):
        await aggregate.datastore_aggregate("toronto", _TTC, metrics=["median:Min Delay"])
    with pytest.raises(InvalidInput, match="non-empty list"):
        await aggregate.datastore_aggregate(
            "toronto", _TTC, where=[Condition(column="Code", op="in", value="MUSAN")]
        )
    with pytest.raises(InvalidInput, match="no DataStore"):
        await aggregate.datastore_aggregate("yt", _TTC)


def test_sql_quotes_every_identifier_and_value():
    metrics = aggregate._parse_metrics(['sum:a"b'], "en")
    kinds = {'a"b': "text", "name": "text", "n": "numeric"}
    sql = aggregate.build_sql(
        "res-1234",
        ["name"],
        metrics,
        [
            Condition(column="name", op="=", value="O'Neil'; DROP TABLE x; --"),
            Condition(column="name", op="contains", value="50%_off"),
            Condition(column="n", op="in", value=["1", 2.5]),
        ],
        kinds,
        "desc",
        10,
    )
    assert '"a""b"' in sql
    assert "'O''Neil''; DROP TABLE x; --'" in sql
    assert "ILIKE '%50\\%\\_off%'" in sql
    assert '"n" IN (1, 2.5)' in sql
    assert sql.endswith('ORDER BY "m0" DESC NULLS LAST, "name" LIMIT 11')
    with pytest.raises(InvalidInput, match="not a number"):
        aggregate.build_sql(
            "res-1234", [], metrics, [Condition(column="n", op="=", value="ten")], kinds, "desc", 10
        )


@pytest.mark.parametrize(
    "op, value, cell, kept",
    [
        # Toronto sends a timestamp cell with its time, and its filter matches the bare
        # date to midnight (live, 2026-12-21): the re-check must not drop those rows.
        ("=", "1948-11-15", "1948-11-15T00:00:00", True),
        ("=", "2024-07-19", "2024-07-19T20:00:00", False),
        ("in", ["1948-11-15"], "1948-11-15T00:00:00", True),
        ("!=", "1948-11-15", "1948-11-15T00:00:00", False),
        ("<=", "2025-03-31", "2025-03-31T00:00:00", True),
        (">", "2025-03-31", "2025-03-31T00:00:00", False),
        ("<=", "2025-03-31", None, False),
    ],
)
def test_the_scan_compares_timestamps_as_the_portal_does(op, value, cell, kept):
    condition = Condition(column="d", op=op, value=value)
    assert aggregate._matches(condition, cell, "timestamp") is kept


@pytest.mark.parametrize(
    "op, value, cell, kept",
    [
        ("=", "2024-01-01", "2024-01-01T00:00:00+00:00", True),
        ("!=", "2024-01-01", "2024-01-01T00:00:00+00:00", False),
        ("=", "2024-01-01", "2024-01-01T00:00:00-05:00", False),
        ("<", "2024-01-01", "2023-12-31T20:00:00-05:00", False),
    ],
)
def test_the_scan_reads_a_date_with_no_offset_as_utc(op, value, cell, kept):
    condition = Condition(column="d", op=op, value=value)
    assert aggregate._matches(condition, cell, "timestamptz") is kept


@pytest.mark.parametrize("op, value", [("!=", "X"), ("not_in", ["X"])])
def test_the_scan_leaves_out_nulls_as_sql_does(op, value):
    # col <> 'X' is NULL, not true, for a NULL cell: both paths must count the same rows.
    condition = Condition(column="code", op=op, value=value)
    assert aggregate._matches(condition, None, "text") is False
    assert aggregate._matches(condition, "Y", "text") is True
    assert aggregate._matches(condition, "X", "text") is False


@pytest.mark.parametrize(
    "cell, number",
    [
        # Laval's contracts write "9743,14" beside "9743": half the dollars were left out.
        ("9743,14", 9743.14),
        ("9743", 9743.0),
        ("-0,5", -0.5),
        ("1 234 567,89", 1234567.89),
        ("1\u00a0234,5", 1234.5),
        ("12 500", 12500.0),
        ("1,234,567", 1234567.0),
        ("1,234.56", 1234.56),
        # A thousand in English, one and a bit in French: not guessed.
        ("1,234", None),
        ("0,234", 0.234),
        ("n/a", None),
        ("", None),
    ],
)
def test_numbers_written_as_text(cell, number):
    assert aggregate._number(cell) == number


async def test_sql_reports_the_cells_it_could_not_read(httpx_mock):
    _resource(httpx_mock, _COLLISIONS)
    schema = {"fields": [{"id": "montant", "type": "text"}], "total": 4}
    _schema(httpx_mock, schema)
    httpx_mock.add_response(
        url=re.compile(r".*/action/datastore_search_sql$"),
        method="POST",
        json=_ok({"fields": [], "records": [{"m0": 19486.28, "u0": "2"}]}),
    )
    result = await aggregate.datastore_aggregate(
        "montreal",
        _COLLISIONS,
        metrics=["sum:montant"],
        where=[Condition(column="montant", op=">=", value=0)],
    )
    assert result.groups == [{"sum:montant": 19486.28}]
    assert result.skipped_values == {"sum:montant": 2}
    assert "2 cell(s) not read as a number" in (result.provenance.limits or "")
    assert "do not meet the > or < condition" in (result.provenance.limits or "")
