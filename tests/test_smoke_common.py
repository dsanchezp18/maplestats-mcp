"""The smoke scripts skip an upstream outage but never a regression."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _smoke_common  # pyright: ignore[reportMissingImports]
from _smoke_common import (  # pyright: ignore[reportMissingImports]
    is_upstream_outage,
    note_skipped_host,
    report_skipped_hosts,
    skip_outage,
    skip_reloading,
    verdict,
)

from maplestats_mcp.shared.errors import DataLocked, UpstreamError


def test_statcans_overnight_lock_is_skipped_not_failed() -> None:
    assert is_upstream_outage(DataLocked("HTTP 409: The product is not released yet"))


def test_an_outage_is_reported_and_the_caller_goes_on_to_its_verdict(capsys) -> None:
    skip_outage("the source", UpstreamError("x returned HTTP 502: bad gateway"))
    assert "SKIP: the source unavailable" in capsys.readouterr().out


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
