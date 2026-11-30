"""Tests for modules/tc_cadors/store.py: the download, the Parquet copies and their builds.

`host` (host.py) serves the five fixture files as the Azure host does, checked live
2026-11-29: HEAD, `Range: bytes=N-`, 206 to the right `If-Match` and 412 to a wrong one.
"""

from __future__ import annotations

import asyncio
import os
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from maplestats_mcp.modules.tc_cadors import client, constants, store
from maplestats_mcp.modules.tc_cadors.__tests__.host import (
    DAY_TWO,
    Host,
    occurrence_row,
)
from maplestats_mcp.shared.capped_io import FileTooLarge
from maplestats_mcp.shared.errors import NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import recording

OCCURRENCE = constants.OCCURRENCE.url
KEYS = [file.key for file in constants.ALL_FILES]


@pytest.fixture
def clock(monkeypatch):
    """The store's clock, moved by hand."""
    now = {"t": 1000.0}
    monkeypatch.setattr(store, "_now", lambda: now["t"])
    return now


def _copies(tmp_path, key: str | None = None) -> list[str]:
    names = sorted(path.name for path in (tmp_path / "tc_cadors").glob("*.parquet"))
    return [name for name in names if key is None or name.startswith(f"{key}__")]


def _gets(host: Host) -> list[tuple[str, str | None, str | None, int]]:
    return [(key, rng, match, status) for m, key, rng, match, status in host.log if m == "GET"]


async def test_the_five_files_download_one_at_a_time_in_order(host, tmp_path):
    detail = await client.get_occurrence("2026Q1176")
    assert [key for key, _, _, _ in _gets(host)] == KEYS
    assert host.max_active == 1
    # Each file is one ranged read from byte 0, under the ETag its HEAD gave.
    assert {(rng, match, status) for _, rng, match, status in _gets(host)} == {
        ("bytes=0-", '"0x1"', 206)
    }
    assert [key for key in KEYS if len(_copies(tmp_path, key)) == 1] == KEYS
    assert sorted(detail.files_last_modified) == sorted(KEYS)
    assert len(set(detail.files_last_modified.values())) == 1
    # Nothing but the Parquet files stays on disk: no CSV, no part.
    assert sorted(path.suffix for path in (tmp_path / "tc_cadors").iterdir()) == [".parquet"] * 5


async def test_a_dropped_connection_resumes_from_the_last_byte_under_if_match(host):
    host.drop_after[OCCURRENCE] = 3200
    result = await client.search_occurrences(limit=1)
    gets = _gets(host)
    # The 3,200th byte was in a chunk that never completed; 3,000 are on disk.
    assert [(rng, match, status) for _, rng, match, status in gets] == [
        ("bytes=0-", '"0x1"', 206),
        ("bytes=3000-", '"0x1"', 206),
    ]
    assert result.total_matched == 53 and result.coverage.occurrences_in_file == 53


async def test_a_link_that_drops_again_and_again_still_finishes(host):
    def drop_each_time(method: str, url: str) -> None:
        if method == "GET":
            host.drop_after[url] = 1600

    host.on_request = drop_each_time
    result = await client.search_occurrences(limit=1)
    starts = [
        int(str(rng).removeprefix("bytes=").removesuffix("-")) for _, rng, _, _ in _gets(host)
    ]
    # Each read gains 1,500 bytes before it breaks, so each starts further on.
    assert len(starts) > 3 and starts == sorted(set(starts))
    assert result.total_matched == 53


async def test_a_file_replaced_mid_download_starts_again_from_byte_zero(host, tmp_path):
    host.drop_after[OCCURRENCE] = 3200

    def rebuild_before_the_resume(method: str, url: str) -> None:
        if method == "GET" and len(_gets(host)) == 1:
            host.roll_over({OCCURRENCE: host.bodies[OCCURRENCE] + occurrence_row("2026Z7777")})

    host.on_request = rebuild_before_the_resume
    result = await client.search_occurrences(limit=1)
    gets = _gets(host)
    # The resume under the old ETag is a 412; the file is read again from 0 under the new.
    assert [(rng, status) for _, rng, _, status in gets] == [
        ("bytes=0-", 206),
        ("bytes=3000-", 412),
        ("bytes=0-", 206),
    ]
    assert gets[0][2] == '"0x1"' and gets[1][2] == '"0x1"' and gets[2][2] == '"0x2-occurrence"'
    # The result is the new build's: 54 rows, dated by the new Last-Modified.
    assert result.coverage.occurrences_in_file == 54
    assert result.coverage.file_last_modified == datetime(2026, 11, 29, 12, 54, 45, tzinfo=UTC)
    # The bytes of the old file are gone, and one Parquet copy remains.
    assert [path.suffix for path in (tmp_path / "tc_cadors").iterdir()] == [".parquet"]


async def test_a_412_on_the_first_read_checks_the_host_again(host):
    def rebuild_before_the_read(method: str, url: str) -> None:
        if method == "GET" and not _gets(host):
            host.roll_over()

    host.on_request = rebuild_before_the_read
    result = await client.search_occurrences(limit=1)
    assert [(rng, status) for _, rng, _, status in _gets(host)] == [
        ("bytes=0-", 412),
        ("bytes=0-", 206),
    ]
    # HEAD, the 412, HEAD again (every file is asked again), then the read.
    assert [m for m, *_ in host.log] == ["HEAD", "GET", "HEAD", "GET"]
    assert result.total_matched == 53
    assert result.coverage.file_last_modified == datetime(2026, 11, 29, 12, 54, 45, tzinfo=UTC)


async def test_files_of_another_build_are_fetched_again_so_one_call_joins_one_build(host, tmp_path):
    first = await client.search_occurrences(limit=1)
    assert first.coverage.file_last_modified == datetime(2026, 11, 28, 12, 54, 52, tzinfo=UTC)
    # The daily rebuild comes while the occurrence file is still taken on trust as current.
    host.roll_over()
    detail = await client.get_occurrence("2026Q1176")
    stamps = set(detail.files_last_modified.values())
    assert stamps == {datetime(2026, 11, 29, 12, 54, 45, tzinfo=UTC)}
    assert sorted(detail.files_last_modified) == sorted(KEYS)
    # The occurrence file was read twice (both builds); every other file once.
    reads = [key for key, _, _, _ in _gets(host)]
    assert reads.count("occurrence") == 2 and all(reads.count(key) == 1 for key in KEYS[1:])
    # The first build's copy is gone once the second stands.
    assert len(_copies(tmp_path, "occurrence")) == 1


async def test_a_host_mid_rewrite_is_never_joined(host):
    # The occurrence file is already tomorrow's, the aircraft file still today's.
    host.etags[OCCURRENCE] = '"0x9"'
    host.modified[OCCURRENCE] = DAY_TWO
    with pytest.raises(UpstreamUnavailable, match="replacing its files"):
        await client.search_occurrences(operator="Air Canada")
    # Nothing was downloaded for a build that cannot be one.
    assert _gets(host) == []
    # The host finishes its rewrite: the next call builds from the new files.
    host.roll_over()
    result = await client.search_occurrences(operator="Air Canada")
    assert result.total_matched == 4


async def test_a_host_mid_rewrite_is_answered_from_the_last_complete_build(host, clock):
    first = await client.search_occurrences(operator="Air Canada")
    reads = len(host.log)
    clock["t"] += 2 * constants.RECHECK_SECONDS
    host.etags[OCCURRENCE] = '"0x9"'
    host.modified[OCCURRENCE] = DAY_TWO
    again = await client.search_occurrences(operator="Air Canada")
    assert again.total_matched == first.total_matched == 4
    assert "last complete build" in (again.provenance.limits or "")
    assert again.provenance.cached
    # Two HEADs (occurrence, aircraft) and nothing read.
    assert [m for m, *_ in host.log[reads:]] == ["HEAD", "HEAD"]


async def test_an_unreachable_host_is_survived_only_with_a_complete_build_on_disk(host, clock):
    host.down = True
    with pytest.raises(UpstreamUnavailable, match="CADORS_Occurrence_Information.csv"):
        await client.search_occurrences()
    host.down = False
    first = await client.search_occurrences()
    clock["t"] += 2 * constants.RECHECK_SECONDS
    host.down = True
    again = await client.search_occurrences()
    assert again.total_matched == first.total_matched
    assert "could not be checked" in (again.provenance.limits or "")


async def test_no_result_is_built_from_part_of_a_file(host, tmp_path):
    def break_every_read(method: str, url: str) -> None:
        if method == "GET":
            host.drop_after[url] = 0

    host.on_request = break_every_read
    with pytest.raises(UpstreamUnavailable, match="CADORS_Occurrence_Information.csv") as failure:
        await client.search_occurrences()
    assert "resumes where it stopped" in str(failure.value)
    # One try, then MAX_RESUMES more with no gain: then the call gives up.
    assert len(_gets(host)) == constants.MAX_RESUMES + 1
    assert _copies(tmp_path) == []
    host.on_request = lambda method, url: None
    assert (await client.search_occurrences()).total_matched == 53


async def test_a_download_that_runs_out_of_time_keeps_its_bytes_for_the_next_call(
    host, tmp_path, clock
):
    def too_slow(url: str, sent: int) -> None:
        if sent >= 3000 and clock["t"] < 2000:
            clock["t"] += 100.0

    host.on_bytes = too_slow
    with pytest.raises(UpstreamUnavailable, match="resumes where it stopped") as failure:
        await client.count_occurrences(group_by="year")
    assert "CADORS_Occurrence_Information.csv" in str(failure.value)
    assert _copies(tmp_path) == []
    part = next((tmp_path / "tc_cadors").glob("occurrence__*.csv.part"))
    kept = part.stat().st_size
    assert 3000 <= kept < len(host.bodies[OCCURRENCE])
    host.on_bytes = lambda url, sent: None
    result = await client.count_occurrences(group_by="year")
    # The second call continues at the byte the first stopped at, never from 0.
    assert [rng for _, rng, _, _ in _gets(host)] == ["bytes=0-", f"bytes={kept}-"]
    assert result.total_occurrences == 53 and _copies(tmp_path, "occurrence")
    assert not list((tmp_path / "tc_cadors").glob("*.part"))


async def test_a_stream_still_open_at_the_deadline_is_cut_off_and_resumed(
    host, tmp_path, monkeypatch
):
    # The real clock this time: the body trickles in and the budget ends mid-stream.
    host.piece_delay = 0.05
    with monkeypatch.context() as short:
        short.setattr(store, "budget_seconds", lambda: 0.4)
        with pytest.raises(UpstreamUnavailable, match="resumes where it stopped") as failure:
            await client.search_occurrences()
    assert "CADORS_Occurrence_Information.csv" in str(failure.value)
    assert _copies(tmp_path) == []
    part = next((tmp_path / "tc_cadors").glob("occurrence__*.csv.part"))
    kept = part.stat().st_size
    assert kept < len(host.bodies[OCCURRENCE])
    host.piece_delay = 0.0
    result = await client.search_occurrences()
    assert [rng for _, rng, _, _ in _gets(host)][-1] == f"bytes={kept}-"
    assert result.total_matched == 53


async def test_a_conversion_that_fails_keeps_nothing_and_the_next_call_downloads_again(
    host, tmp_path, monkeypatch
):
    with monkeypatch.context() as broken:
        broken.setattr(store, "_convert_sql", lambda file, csv_path, sink: "SELECT broken FROM")
        with pytest.raises(
            UpstreamUnavailable, match="CADORS_Occurrence_Information.csv"
        ) as failure:
            await client.search_occurrences()
    assert "converted to Parquet" in str(failure.value)
    assert list((tmp_path / "tc_cadors").iterdir()) == []
    assert (await client.search_occurrences()).total_matched == 53


async def test_a_part_file_of_another_process_is_left_alone(host, tmp_path, monkeypatch):
    folder = tmp_path / "tc_cadors"
    folder.mkdir()
    # Another server's part of an ETag this one never saw, and its own token.
    other = folder / "occurrence__0123456789.424242.csv.part"
    other.write_bytes(b"another server is filling this")
    result = await client.search_occurrences(limit=1)
    assert result.total_matched == 53
    assert other.exists()
    # The sweep of this process's own parts leaves it; only a long idleness clears it.
    monkeypatch.setattr(constants, "PART_GRACE_SECONDS", -60)  # mtime can lead time.time()
    store._prune()
    assert not other.exists()


async def test_a_server_that_ignores_the_range_gives_the_whole_file_from_byte_zero(host):
    host.drop_after[OCCURRENCE] = 3200

    def stop_honouring_ranges(method: str, url: str) -> None:
        if method == "GET" and len(_gets(host)) == 1:
            host.ignore_range = True

    host.on_request = stop_honouring_ranges
    result = await client.search_occurrences(limit=1)
    assert [(rng, status) for _, rng, _, status in _gets(host)] == [
        ("bytes=0-", 206),
        ("bytes=3000-", 200),
    ]
    assert result.total_matched == 53 and result.coverage.occurrences_in_file == 53


async def test_concurrent_calls_and_a_recording_call_share_one_download(host):
    async def recorded():
        with recording() as seen:
            found = await client.search_occurrences(operator="Air Canada", limit=100)
        return found, seen

    (first, seen), second, counted = await asyncio.gather(
        recorded(),
        client.search_occurrences(operator="Air Canada", limit=100),
        client.count_occurrences(group_by="year"),
    )
    # One read of each file, one at a time, and no call saw a half-made file.
    assert [key for key, _, _, _ in _gets(host)] == ["occurrence", "aircraft"]
    assert host.max_active == 1
    numbers = [o.cadors_number for o in first.occurrences]
    assert numbers == [o.cadors_number for o in second.occurrences]
    assert len(numbers) == len(set(numbers)) == first.total_matched == 4
    assert counted.total_occurrences == 53
    # reproduce_code's recording took none of the bulk requests.
    assert seen == []
    # With the files on disk, recording asks the host nothing and starts no download.
    reads = len(host.log)
    with recording() as again:
        warm = await client.search_occurrences(operator="Air Canada", limit=100)
    assert len(host.log) == reads and again == []
    assert warm.provenance.cached and warm.total_matched == 4


async def test_an_unknown_number_fetches_only_the_occurrence_file(host):
    with pytest.raises(NotFound, match="2026Q9999"):
        await client.get_occurrence("2026Q9999")
    assert [key for key, _, _, _ in _gets(host)] == ["occurrence"]
    assert {key for m, key, *_ in host.log if m == "HEAD"} == {"occurrence"}
    # A known number then fetches the other four, once each.
    await client.get_occurrence("2026Q1176")
    assert [key for key, _, _, _ in _gets(host)] == KEYS


async def test_a_second_call_asks_nothing_and_a_call_an_hour_later_only_a_head(host, clock):
    await client.search_occurrences(limit=1)
    assert [m for m, *_ in host.log] == ["HEAD", "GET"]
    await client.search_occurrences(limit=1)
    assert len(host.log) == 2
    clock["t"] += constants.RECHECK_SECONDS + 1
    again = await client.search_occurrences(limit=1)
    # The ETag is the same: the copy stands and nothing is read again.
    assert [m for m, *_ in host.log] == ["HEAD", "GET", "HEAD"]
    assert again.provenance.cached


async def test_a_new_daily_build_replaces_the_old_copy(host, clock, tmp_path):
    await client.search_occurrences(limit=1)
    (old,) = _copies(tmp_path, "occurrence")
    host.roll_over({OCCURRENCE: host.bodies[OCCURRENCE] + occurrence_row("2026Z7777")})
    clock["t"] += constants.RECHECK_SECONDS + 1
    result = await client.search_occurrences(limit=1)
    (new,) = _copies(tmp_path, "occurrence")
    assert new != old and "20261129T125445" in new
    assert result.coverage.occurrences_in_file == 54 and not result.provenance.cached


async def test_the_parquet_files_hold_only_the_columns_the_tools_read(host, tmp_path):
    await client.get_occurrence("2026Q1176")
    for file in constants.ALL_FILES:
        (name,) = _copies(tmp_path, file.key)
        columns = [
            row[0]
            for row in duckdb.connect()
            .execute(f"DESCRIBE SELECT * FROM read_parquet('{tmp_path / 'tc_cadors' / name}')")
            .fetchall()
        ]
        extra = ["canadian_mark", "foreign_mark"] if file.key == "aircraft" else []
        assert columns == [*file.columns, *extra]


async def test_a_file_past_the_size_cap_is_not_downloaded(host, monkeypatch):
    monkeypatch.setattr(constants, "FILE_MAX_BYTES", 1000)
    with pytest.raises(FileTooLarge, match="CADORS_Occurrence_Information.csv"):
        await client.search_occurrences()
    assert _gets(host) == []


async def test_a_body_longer_than_declared_is_cut_off_and_not_kept(host, tmp_path, monkeypatch):
    host.extra_bytes = 400
    with pytest.raises(UpstreamError, match="more than the"):
        await client.search_occurrences()
    assert _copies(tmp_path) == []
    # The same overrun past the byte cap is the cap's error.
    monkeypatch.setattr(constants, "FILE_MAX_BYTES", len(host.bodies[OCCURRENCE]) + 100)
    with pytest.raises(FileTooLarge, match="larger than"):
        await client.search_occurrences()


def test_the_store_folder_follows_the_environment(tmp_path, monkeypatch):
    assert store.cache_dir() == tmp_path / "tc_cadors"
    monkeypatch.delenv("MAPLE_TC_CADORS_CACHE_DIR")
    assert store.cache_dir().parts[-2:] == ("maplestats-mcp", "tc_cadors")


# --- review fixes -----------------------------------------------------------------------


async def test_a_call_cancelled_during_conversion_keeps_the_lock_until_it_ends(host, monkeypatch):
    original = store._convert
    seen = {"active": 0, "peak": 0, "calls": 0}

    def slow_convert(file, csv_path, target, lang):
        seen["active"] += 1
        seen["calls"] += 1
        seen["peak"] = max(seen["peak"], seen["active"])
        try:
            time.sleep(0.4)
            return original(file, csv_path, target, lang)
        finally:
            seen["active"] -= 1

    monkeypatch.setattr(store, "_convert", slow_convert)
    first = asyncio.create_task(client.search_occurrences(limit=1))
    while not seen["calls"]:
        await asyncio.sleep(0.01)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    # The thread is still converting; a second call must wait for it, not convert again.
    second = await client.search_occurrences(limit=1)
    assert second.total_matched == 53
    assert seen == {"active": 0, "peak": 1, "calls": 1}
    assert [key for key, _, _, _ in _gets(host)] == ["occurrence"]


async def test_a_conversion_runs_alone_and_scans_share_the_remaining_slots():
    events: list[str] = []

    async def scanning(name: str, hold: float) -> None:
        async with store.scan():
            events.append(f"{name} in")
            await asyncio.sleep(hold)
            events.append(f"{name} out")

    async def converting() -> None:
        async with store.exclusive():
            events.append("convert in")
            await asyncio.sleep(0.05)
            events.append("convert out")

    first = asyncio.create_task(scanning("a", 0.05))
    await asyncio.sleep(0)
    second = asyncio.create_task(converting())
    await asyncio.sleep(0.01)
    third = asyncio.create_task(scanning("b", 0.01))
    await asyncio.gather(first, second, third)
    assert events.index("a out") < events.index("convert in")
    assert events.index("convert out") < events.index("b in")
    # Two scans do run together.
    events.clear()
    await asyncio.gather(scanning("c", 0.05), scanning("d", 0.05))
    assert events[:2] == ["c in", "d in"]


async def test_the_conversion_and_the_scans_use_one_thread(host, monkeypatch):
    statements: list[str] = []

    class Spy:
        def __init__(self, connection):
            self.connection = connection

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return self.connection.__exit__(*exc)

        def execute(self, sql, *args):
            statements.append(sql)
            return self.connection.execute(sql, *args)

        def close(self):
            self.connection.close()

    real = store.duck.connect
    monkeypatch.setattr(store.duck, "connect", lambda: Spy(real()))
    alone: list[str] = []
    exclusive = store.exclusive

    @asynccontextmanager
    async def noting():
        async with exclusive():
            alone.append("converting")
            yield

    monkeypatch.setattr(store, "exclusive", noting)
    await client.search_occurrences(limit=1)
    assert "SET threads=1" in statements
    # The one conversion ran inside the all-slots gate.
    assert alone == ["converting"]
    opened = await store.load([constants.OCCURRENCE], store.new_deadline())
    connection = client._open(opened)
    try:
        assert connection.execute("SELECT current_setting('threads')").fetchone()[0] == 1
    finally:
        connection.close()


async def test_a_newer_build_that_cannot_be_downloaded_is_answered_from_the_earlier_one(
    host, clock, tmp_path
):
    first = await client.search_occurrences(operator="Air Canada")
    clock["t"] += 2 * constants.RECHECK_SECONDS
    host.roll_over()

    def break_the_aircraft_read(method: str, url: str) -> None:
        if method == "GET" and url == constants.AIRCRAFT.url:
            host.drop_after[url] = 0

    host.on_request = break_the_aircraft_read
    again = await client.search_occurrences(operator="Air Canada")
    # The occurrence file of the new build was downloaded and converted, the aircraft
    # file's was not: the earlier build of both answers, and says so.
    assert again.total_matched == first.total_matched == 4
    assert "still being downloaded" in (again.provenance.limits or "")
    assert "the next call resumes it" in (again.provenance.limits or "")
    assert again.coverage.files_last_modified == first.coverage.files_last_modified
    assert len(_copies(tmp_path, "occurrence")) == 2
    assert list((tmp_path / "tc_cadors").glob("aircraft__*.csv.part"))
    # The next call resumes the aircraft file and answers from the new build.
    host.on_request = lambda method, url: None
    later = await client.search_occurrences(operator="Air Canada")
    assert later.coverage.file_last_modified == datetime(2026, 11, 29, 12, 54, 45, tzinfo=UTC)
    assert "still being downloaded" not in (later.provenance.limits or "")


async def test_a_store_that_cannot_be_checked_is_not_asked_again_for_a_few_minutes(host, clock):
    await client.search_occurrences()
    clock["t"] += 2 * constants.RECHECK_SECONDS
    host.down = True
    asked: list[str] = []
    host.on_request = lambda method, url: asked.append(method)
    await client.search_occurrences()
    attempts = len(asked)
    assert attempts >= 1
    # Within the stand-down the build on disk answers and the host is left alone.
    again = await client.search_occurrences()
    assert len(asked) == attempts
    assert "could not be checked" in (again.provenance.limits or "")
    clock["t"] += constants.FAILED_CHECK_SECONDS + 1
    await client.search_occurrences()
    assert len(asked) > attempts
    # Once the host answers, the stand-down ends.
    host.down = False
    clock["t"] += constants.FAILED_CHECK_SECONDS + 1
    back = await client.search_occurrences()
    assert "could not be checked" not in (back.provenance.limits or "")


async def test_files_the_host_left_from_two_builds_are_joined_once_settled(host, monkeypatch):
    # The occurrence file is tomorrow's, the aircraft file still today's.
    host.etags[OCCURRENCE] = '"0x9"'
    host.modified[OCCURRENCE] = DAY_TWO
    with monkeypatch.context() as settled:
        # Ten hours after the newer file: no rewrite is under way.
        settled.setattr(store, "_wall", lambda: datetime(2026, 11, 29, 23, 0, tzinfo=UTC))
        result = await client.search_occurrences(operator="Air Canada")
        assert result.total_matched == 4
        assert "not of one daily build" in (result.provenance.limits or "")
        assert "occurrence 2026-11-29 12:54" in (result.provenance.limits or "")
        assert "aircraft 2026-11-28 12:54" in (result.provenance.limits or "")
        stamps = result.coverage.files_last_modified
        assert stamps["occurrence"] > stamps["aircraft"]
        # Settled files are a store like any other: a second call asks the host nothing.
        reads = len(host.log)
        warm = await client.search_occurrences(operator="Air Canada")
        assert len(host.log) == reads and warm.provenance.cached
        assert "not of one daily build" in (warm.provenance.limits or "")


async def test_a_duplicated_cadors_number_is_counted_once(host):
    url = constants.OCCURRENCE.url
    row = occurrence_row("2026Z5555", "2026-11-13", "0900 Z")
    host.bodies[url] += row + row
    day = "2026-11-13"
    found = await client.search_occurrences(date_from=day, date_to=day)
    assert found.total_matched == 1
    counted = await client.count_occurrences(group_by="month", date_from=day, date_to=day)
    assert counted.total_occurrences == 1
    assert [g.occurrences for g in counted.groups] == [1]
    assert counted.occurrences_in_groups_not_shown == 0


async def test_provenance_lists_the_url_of_every_file_a_result_used(host):
    plain = await client.search_occurrences(limit=1)
    assert constants.OCCURRENCE.url in (plain.provenance.coverage or "")
    assert constants.AIRCRAFT.url not in (plain.provenance.coverage or "")
    detail = await client.get_occurrence("2026Q1176")
    for file in constants.ALL_FILES:
        assert file.url in (detail.provenance.coverage or "")


async def test_a_range_that_does_not_start_where_asked_is_refused_and_dropped(host, tmp_path):
    host.drop_after[OCCURRENCE] = 3200

    def shift_the_resume(method: str, url: str) -> None:
        if method == "GET" and len(_gets(host)) == 1:
            host.range_shift = 500

    host.on_request = shift_the_resume
    with pytest.raises(UpstreamError, match="not at byte 3000"):
        await client.search_occurrences()
    # Appended anywhere else the bytes would corrupt the file: it is dropped whole.
    assert list((tmp_path / "tc_cadors").glob("*.part")) == []
    host.range_shift = 0
    host.on_request = lambda method, url: None
    assert (await client.search_occurrences()).total_matched == 53


async def test_part_files_carry_a_token_of_the_process_not_its_pid(host, clock, tmp_path):
    def too_slow(url: str, sent: int) -> None:
        if sent >= 3000 and clock["t"] < 2000:
            clock["t"] += 100.0

    host.on_bytes = too_slow
    with pytest.raises(UpstreamUnavailable):
        await client.search_occurrences()
    (part,) = (tmp_path / "tc_cadors").glob("*.csv.part")
    assert part.name.split(".")[1] == store._TOKEN
    assert store._TOKEN != str(os.getpid()) and len(store._TOKEN) == 8
    # Another process's part of the same file is no business of this one's sweep; this
    # process's own part of an ETag the host no longer serves is.
    folder = tmp_path / "tc_cadors"
    other = folder / "occurrence__0123456789.deadbeef.csv.part"
    other.write_bytes(b"another container's bytes")
    own_old = folder / f"occurrence__0123456789.{store._TOKEN}.csv.part"
    own_old.write_bytes(b"this process's bytes of an earlier ETag")
    host.on_bytes = lambda url, sent: None
    await client.search_occurrences()
    assert other.exists() and not own_old.exists()


async def test_a_part_that_is_not_the_files_size_is_not_converted(host, tmp_path, monkeypatch):
    async def wrong_size(file, remote, part, deadline, lang):
        part.write_bytes(b"too short")

    with monkeypatch.context() as broken:
        broken.setattr(store, "_download", wrong_size)
        with pytest.raises(UpstreamUnavailable, match="downloaded part of"):
            await client.search_occurrences()
    assert list((tmp_path / "tc_cadors").iterdir()) == []


def test_a_paused_download_of_the_current_etag_survives_the_prune(tmp_path, monkeypatch):
    monkeypatch.setattr(constants, "PART_GRACE_SECONDS", -60)  # mtime can lead time.time()
    folder = tmp_path / "tc_cadors"
    folder.mkdir()
    current = folder / f"occurrence__aaaaaaaaaa.{store._TOKEN}.csv.part"
    obsolete = folder / f"occurrence__bbbbbbbbbb.{store._TOKEN}.csv.part"
    unknown = folder / "aircraft__cccccccccc.deadbeef.csv.part"
    for path in (current, obsolete, unknown):
        path.write_bytes(b"x")
    store._prune(current={"occurrence": "aaaaaaaaaa"})
    # The current ETag's part stands however long it has been idle; the process's own part
    # of another ETag is obsolete; another process's part of a file nobody asked about is idle.
    assert current.exists() and not obsolete.exists() and not unknown.exists()
    # With a real grace the idle part of an unknown file stays.
    monkeypatch.setattr(constants, "PART_GRACE_SECONDS", 36 * 3600)
    unknown.write_bytes(b"x")
    store._prune(current={"occurrence": "aaaaaaaaaa"})
    assert current.exists() and unknown.exists()


def test_a_file_that_cannot_be_removed_does_not_stop_the_prune(tmp_path, monkeypatch):
    monkeypatch.setattr(constants, "PART_GRACE_SECONDS", -60)  # mtime can lead time.time()
    folder = tmp_path / "tc_cadors"
    folder.mkdir()
    names = [
        f"aircraft__cccccccccc.{token}.csv.part" for token in ("aaaa0001", "aaaa0002", "aaaa0003")
    ]
    for name in names:
        (folder / name).write_bytes(b"x")
    real = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == names[0]:
            raise PermissionError("held open")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    store._prune()
    # The first is held (as Windows holds an open file); the others still go.
    assert (folder / names[0]).exists()
    assert not (folder / names[1]).exists() and not (folder / names[2]).exists()
