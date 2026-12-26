"""The smoke scripts skip an upstream outage but never a regression."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _smoke_common  # pyright: ignore[reportMissingImports]
from _smoke_common import (  # pyright: ignore[reportMissingImports]
    SKIPPED_EXIT,
    is_upstream_outage,
    note_skipped_host,
    report_skipped_hosts,
    skip_outage,
    skip_reloading,
    verdict,
)

from maplestats_mcp.shared.errors import DataLocked, UpstreamError, UpstreamUnavailable


def test_outages_are_timeouts_network_failures_and_5xx() -> None:
    assert is_upstream_outage(UpstreamUnavailable("timed out"))
    assert is_upstream_outage(UpstreamError("x returned HTTP 503: down"))
    assert not is_upstream_outage(UpstreamError("x returned HTTP 404: gone"))
    assert not is_upstream_outage(UpstreamError("the response shape changed"))
    assert not is_upstream_outage(ValueError("not an upstream error"))


def test_statcans_overnight_lock_is_skipped_not_failed() -> None:
    assert is_upstream_outage(DataLocked("HTTP 409: The product is not released yet"))


def test_an_outage_is_reported_and_the_caller_goes_on_to_its_verdict(capsys) -> None:
    skip_outage("the source", UpstreamError("x returned HTTP 502: bad gateway"))
    assert "SKIP: the source unavailable" in capsys.readouterr().out


def test_anything_else_is_raised_again() -> None:
    with pytest.raises(UpstreamError, match="HTTP 404"):
        skip_outage("the source", UpstreamError("x returned HTTP 404: gone"))


def test_an_empty_table_is_a_reload_and_the_run_is_skipped(capsys, monkeypatch) -> None:
    monkeypatch.setattr(_smoke_common, "_skipped", [])
    skip_reloading("open.canada.ca DataStore", "grants")
    assert verdict("PROACTIVE DISCLOSURE", True) == SKIPPED_EXIT
    out = capsys.readouterr().out
    assert "SKIP: open.canada.ca DataStore is reloading (grants has 0 rows)" in out
    assert "SKIPPED" in out


def test_a_failed_check_before_the_reload_still_fails(monkeypatch) -> None:
    monkeypatch.setattr(_smoke_common, "_skipped", [])
    skip_reloading("open.canada.ca DataStore", "grants")
    assert verdict("PROACTIVE DISCLOSURE", False) == 1


def _breaker_with(monkeypatch, errors: dict[str, int]) -> None:
    hosts = {host: {"errors": {"timeout": n}} for host, n in errors.items()}
    monkeypatch.setattr(
        _smoke_common, "BREAKER", SimpleNamespace(snapshot=lambda: {"hosts": hosts})
    )


def test_a_script_with_its_own_skips_still_names_its_hosts(monkeypatch, capsys) -> None:
    """smoke_test and smoke_test_modules keep their own list of skips, so a source that
    was down two weeks in a row never reached check_skipped_hosts."""
    monkeypatch.setattr(_smoke_common, "_skipped", [])
    monkeypatch.setattr(_smoke_common, "_skipped_hosts", set())
    _breaker_with(monkeypatch, {"data.tc.gc.ca": 2, "www150.statcan.gc.ca/wds": 1, "ok.ca": 0})
    note_skipped_host("www.ourcommons.ca")
    report_skipped_hosts("smoke_test_modules")
    assert capsys.readouterr().out.splitlines() == [
        "SKIPHOST data.tc.gc.ca smoke_test_modules",
        "SKIPHOST www.ourcommons.ca smoke_test_modules",
        "SKIPHOST www150.statcan.gc.ca smoke_test_modules",
    ]


def test_a_recorded_outage_is_not_mixed_with_errors_that_passed(monkeypatch, capsys) -> None:
    monkeypatch.setattr(_smoke_common, "_skipped", ["the source"])
    monkeypatch.setattr(_smoke_common, "_skipped_hosts", {"down.ca"})
    _breaker_with(monkeypatch, {"retried.ca": 1})
    report_skipped_hosts("smoke_test_x")
    assert capsys.readouterr().out == "SKIPHOST down.ca smoke_test_x\n"
