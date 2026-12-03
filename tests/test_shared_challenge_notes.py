"""The notes shared/http.py adds to a Cloudflare challenge error."""

from __future__ import annotations

import pytest

from maplestats_mcp.shared.challenge_notes import note_for


@pytest.mark.parametrize(
    "path",
    [
        "/api/3/action/package_search",
        "/data/datasets/rent/resource/9d6ceba0/download/rent.csv",
    ],
)
def test_open_yukon_ca_names_the_statcan_tables_that_still_answer(path: str) -> None:
    note = note_for("open.yukon.ca", path)
    assert note is not None
    en, fr = note
    for table in ("17-10-0009-01", "18-10-0004-01", "14-10-0292-01", "36-10-0402-01"):
        assert table in en and table in fr
    assert "yukon_stats_" in en and "yukon_stats_" in fr
    # No StatCan paragraph: this is the Government of Yukon's change, not StatCan's.
    assert "Statistics Canada started" not in en


def test_a_host_with_no_note_gets_none() -> None:
    assert note_for("example.org", "/api/3/action/package_search") is None
