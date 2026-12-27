"""The notes shared/http.py adds to a Cloudflare challenge error."""

from __future__ import annotations

from maplestats_mcp.shared.challenge_notes import note_for


def test_a_host_with_no_note_gets_none() -> None:
    assert note_for("example.org", "/api/3/action/package_search") is None
