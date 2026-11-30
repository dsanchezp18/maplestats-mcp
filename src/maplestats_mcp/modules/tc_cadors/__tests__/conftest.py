"""Fixtures for the tc_cadors tests: a cache folder per test and the stand-in host."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from maplestats_mcp.modules.tc_cadors import constants, store
from maplestats_mcp.modules.tc_cadors.__tests__.host import Host


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("MAPLE_TC_CADORS_CACHE_DIR", str(tmp_path / "tc_cadors"))
    # Small reads, so every file arrives in several chunks that cut through records.
    monkeypatch.setattr(constants, "STREAM_CHUNK_BYTES", 1500)
    monkeypatch.setattr(constants, "RESUME_WAIT_SECONDS", 0.0)
    # A superseded copy is removed at once, so the tests can see it go. Below zero, as a
    # file's mtime on Windows can be a moment after time.time() read just after writing it.
    monkeypatch.setattr(constants, "PRUNE_GRACE_SECONDS", -60)
    # Five minutes after the second build of host.py (DAY_TWO): a rewrite may still be
    # under way, so files from two builds are not yet joined. Tests that need the host to
    # have settled move this.
    monkeypatch.setattr(store, "_wall", lambda: datetime(2026, 11, 29, 13, 0, tzinfo=UTC))
    store.reset()
    yield
    store.reset()


@pytest.fixture
def host(httpx_mock):
    served = Host()
    httpx_mock.add_callback(served, is_reusable=True, is_optional=True)
    return served
