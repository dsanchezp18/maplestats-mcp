"""A table read through its Parquet copy answers exactly as file_tables.scan does."""

from __future__ import annotations

import asyncio
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import pytest

from maplestats_mcp.shared import file_tables, table_store
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError

# A title row and a blank record above the header, a blank record inside the data,
# ragged records, padded and accented cells, a non-breaking space and a long cell.
CSV = (
    "Ottawa 311 requests\n"
    "\n"
    "Type | Genre,Ward,Status,Notes\n"
    "Graffiti,Kanata  North,Open,ÉCOLE road\n"
    "Potholes,Rideau-Vanier,Closed\n"
    ",,,\n"
    "Graffiti,kanata north,Closed,straße repair,extra cell\n"
    f"Noise,Somerset,Open,{'x' * 600}\n"
).encode()

CASES = [
    {},
    {"offset": 1, "limit": 2},
    {"limit": 0},
    {"columns": ["ward", "STATUS"]},
    {"filters": {"Ward": "KANATA NORTH"}},
    {"filters": {"notes": "école road"}},
    {"filters": {"Notes": ""}},
    {"contains": "STRASSE"},
    {"contains": "école"},
    {"contains": "   "},
    {"contains": "extra"},
    {"header_row": 1},
    {"header_row": 3, "header_rows": 2},
    {"filters": {"Status": "open"}, "contains": "x", "columns": ["Type | Genre"]},
]


def _defaults(case: dict) -> dict:
    return {
        "header_row": None,
        "header_rows": 1,
        "columns": None,
        "filters": None,
        "contains": None,
        "offset": 0,
        "limit": 50,
        **case,
    }


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    source = tmp_path / "table.csv"
    source.write_bytes(CSV)
    target = tmp_path / "table.parquet"
    table_store.convert(source, target, strict=False)
    return target


@pytest.mark.parametrize("case", CASES)
def test_parquet_pages_match_scan(stored: Path, case: dict) -> None:
    options = _defaults(case)
    expected = file_tables.scan(CSV, "csv", file_tables.CSV_SHEET, **options)
    assert table_store.query(stored, **options) == expected


def test_unknown_columns_and_page_limits_fail_as_in_scan(stored: Path) -> None:
    with pytest.raises(InvalidInput, match="unknown column 'borough'"):
        table_store.query(stored, **_defaults({"filters": {"borough": "x"}}))
    with pytest.raises(InvalidInput, match="at most 4"):
        table_store.query(stored, **_defaults({"limit": 2, "max_page_cells": 4}))


def test_scan_cap_is_reported(stored: Path, monkeypatch) -> None:
    monkeypatch.setattr(file_tables, "MAX_SCAN_ROWS", 2)
    assert table_store.query(stored, **_defaults({})).capped


def test_a_file_the_strict_reader_refuses_is_not_stored(tmp_path: Path) -> None:
    source = tmp_path / "page.csv"
    source.write_bytes(b"<html><body>Not found</body></html>")
    target = tmp_path / "page.parquet"
    with pytest.raises(UpstreamError, match="could not read the file"):
        table_store.convert(source, target, strict=True)
    assert not list(tmp_path.glob("page.parquet*"))


async def test_conversion_runs_once_in_a_child_and_the_cache_keeps_its_budget(
    tmp_path: Path,
) -> None:
    first = await table_store.local_table(CSV, strict=False, root=tmp_path, max_bytes=10**9)
    again = await table_store.local_table(CSV, strict=False, root=tmp_path, max_bytes=10**9)
    assert first == again and first.exists()
    other = CSV.replace(b"Noise", b"Snow")
    newest = await table_store.local_table(other, strict=False, root=tmp_path, max_bytes=1)
    assert newest.exists() and not first.exists()
    assert not list(tmp_path.glob("*.part"))


async def test_a_failed_conversion_is_not_kept_in_memory(tmp_path: Path, monkeypatch) -> None:
    # A failed task keeps its exception's frames, which hold the file's bytes: until
    # 2026-12-26 each refused file stayed in memory until the server restarted.
    async def here(source: Path, target: Path, strict: bool) -> None:
        table_store.convert(source, target, strict)

    monkeypatch.setattr(table_store, "_convert_elsewhere", here)
    with pytest.raises(UpstreamError):
        await table_store.local_table(b'a,b\n"1"x,2\n', strict=True, root=tmp_path, max_bytes=10**9)
    await asyncio.sleep(0)
    assert table_store._conversions == {}


async def test_a_killed_conversion_leaves_no_file_and_says_what_to_do(
    tmp_path: Path, monkeypatch
) -> None:
    class Killed:
        """A pool whose child the system stopped after it staged its rows."""

        def __init__(self, **_: object) -> None: ...

        def submit(self, _convert, _source: str, target: str, _strict: bool):
            for suffix in (".jsonl.part", ".part"):
                Path(target + suffix).write_bytes(b"{}")
            raise BrokenProcessPool("A process in the process pool was terminated abruptly")

        def shutdown(self) -> None: ...

    monkeypatch.setattr(table_store, "ProcessPoolExecutor", Killed)
    with pytest.raises(UpstreamError, match="lack of memory.*download the file"):
        await table_store.local_table(CSV, strict=False, root=tmp_path, max_bytes=10**9)
    assert list(tmp_path.iterdir()) == []
