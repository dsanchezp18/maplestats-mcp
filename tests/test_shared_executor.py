from __future__ import annotations

import asyncio
import threading
import time

import pytest

from maplestats_mcp import config
from maplestats_mcp.shared import executor, file_tables
from maplestats_mcp.shared.errors import UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.i18n import reset_call_lang, set_call_lang


async def test_run_parse_uses_the_dedicated_pool():
    name = await executor.run_parse(lambda: threading.current_thread().name)
    assert name.startswith("maple-parse")


async def test_run_in_pool_passes_arguments():
    assert await executor.run_in_pool(lambda a, b=0: a + b, 2, b=3) == 5


async def test_pool_size_comes_from_config(monkeypatch):
    monkeypatch.setattr(executor, "_executor", None)
    monkeypatch.setenv("MAPLE_PARSE_WORKERS", "2")
    try:
        assert executor.get_executor()._max_workers == 2
    finally:
        executor.get_executor().shutdown(wait=False)
    monkeypatch.setattr(executor, "_executor", None)


def test_parse_config_bounds(monkeypatch):
    monkeypatch.delenv("MAPLE_PARSE_WORKERS", raising=False)
    monkeypatch.delenv("MAPLE_PARSE_TIMEOUT_SECONDS", raising=False)
    assert config.get_parse_workers() == 4
    assert config.get_parse_timeout_seconds() == 60.0
    monkeypatch.setenv("MAPLE_PARSE_WORKERS", "0")
    assert config.get_parse_workers() == 1


async def test_slow_parse_fails_at_the_budget_and_the_thread_stops(monkeypatch):
    monkeypatch.setattr(config, "get_parse_timeout_seconds", lambda: 0.2)
    stopped = threading.Event()

    def pathological() -> None:
        try:
            while True:
                executor.check_deadline()
                time.sleep(0.01)
        finally:
            stopped.set()

    started = time.monotonic()
    with pytest.raises(UpstreamError, match="longer than"):
        await executor.run_parse(pathological)
    assert time.monotonic() - started < 2
    # check_deadline() ends the worker too, so its slot is freed.
    assert stopped.wait(2)


async def test_the_workers_own_deadline_gives_the_same_message(monkeypatch):
    # check_deadline() in the worker can fire a moment before the awaiting side times
    # out; the caller must read the same budget message either way.
    monkeypatch.setattr(config, "get_parse_timeout_seconds", lambda: 30.0)

    def worker_stops_itself() -> None:
        raise executor.ParseBudgetExceeded("file parsing ran past its time budget")

    with pytest.raises(executor.ParseBudgetExceeded) as caught:
        await executor.run_parse(worker_stops_itself)
    message = str(caught.value)
    assert "worker_stops_itself) took longer than 30 s" in message
    assert "ran past its time budget" not in message


async def test_csv_scan_honours_the_budget(monkeypatch):
    monkeypatch.setattr(config, "get_parse_timeout_seconds", lambda: 0.05)
    real_check = executor.check_deadline

    def slow_check() -> None:
        time.sleep(0.01)
        real_check()

    monkeypatch.setattr(file_tables, "check_deadline", slow_check)
    body = b"a,b,c\n" + b"1,2,3\n" * 50_000
    with pytest.raises(UpstreamError):
        await executor.run_parse(file_tables.describe, body, "csv", None)


def test_check_deadline_is_a_no_op_outside_the_pool():
    executor.check_deadline()


async def test_tabulations_have_their_own_limit_and_leave_the_parsing_pool_free(monkeypatch):
    # Four tabulations used to hold all four parsing threads, so any other file read
    # failed at its budget. The limit counts a thread whose caller has already given up.
    monkeypatch.setattr(executor, "_tabulation_executor", None)
    monkeypatch.setenv("MAPLE_PUMF_MAX_CONCURRENT", "2")
    release = threading.Event()
    lock = threading.Lock()
    running: list[str] = []

    def tabulation() -> str:
        with lock:
            running.append(threading.current_thread().name)
        release.wait(10)
        return "done"

    calls = [asyncio.create_task(executor.run_tabulation(tabulation)) for _ in range(5)]
    try:
        while len(running) < 2:
            await asyncio.sleep(0.01)
        calls[0].cancel()
        await asyncio.sleep(0.05)
        assert len(running) == 2
        assert all(name.startswith("maple-tabulate") for name in running)
        assert await asyncio.wait_for(executor.run_parse(lambda: "read"), 5) == "read"
        release.set()
        assert await asyncio.gather(*calls[1:]) == ["done"] * 4
    finally:
        release.set()
        executor.get_tabulation_executor().shutdown(wait=False)
        monkeypatch.setattr(executor, "_tabulation_executor", None)


@pytest.mark.parametrize(
    ("lang", "busy", "slow"),
    [
        ("en", "busy reading other files.*Fix: make the same call again", "took longer than"),
        ("fr", "occupé à lire d'autres fichiers.*Solution.*même appel", "a été arrêtée"),
    ],
)
async def test_a_file_that_never_got_a_worker_is_not_called_too_large(
    monkeypatch, lang, busy, slow
):
    monkeypatch.setattr(executor, "_executor", None)
    monkeypatch.setenv("MAPLE_PARSE_WORKERS", "1")
    monkeypatch.setattr(config, "get_parse_timeout_seconds", lambda: 0.1)
    release = threading.Event()
    token = set_call_lang(lang)
    try:
        holder = asyncio.create_task(executor.run_in_pool(release.wait, 10))
        await asyncio.sleep(0.05)
        with pytest.raises(UpstreamUnavailable, match=busy):
            await executor.run_parse(lambda: "read")
        release.set()
        await holder
        with pytest.raises(executor.ParseBudgetExceeded, match=slow):
            await executor.run_parse(time.sleep, 0.3)
    finally:
        release.set()
        reset_call_lang(token)
        executor.get_executor().shutdown(wait=False)
        monkeypatch.setattr(executor, "_executor", None)
