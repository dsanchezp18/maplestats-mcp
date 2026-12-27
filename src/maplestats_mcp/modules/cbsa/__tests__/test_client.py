"""Tests on lines trimmed from CBSA's wait times files (2026-10-03)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from maplestats_mcp.modules.cbsa import client
from maplestats_mcp.shared.errors import UpstreamError

# The real files: ";; " separators, a trailing ";; " on every line, a BOM, CRLF-free.
_EN = (
    "﻿Customs Office;; Location;; Last updated;; Commercial Flow - Canada bound;; "
    "Commercial Flow - U.S. bound;; Travellers Flow - Canada bound;; Travellers Flow - U.S. "
    "bound;;\n"
    "St. Stephen;; St. Stephen, NB/Calais, ME;; 2026-10-03 13:54 ADT;; Not Applicable;; "
    "--;; 5 minutes;; --;; \n"
    "Peace Bridge;; Fort Erie, ON/Buffalo, NY;; 2026-10-03 13:20 EDT;; No Delay;; --;; "
    "26 minutes;; --;; \n"
    "Ambassador Bridge;; Windsor, ON/Detroit, MI;; 2026-10-03 12:50 EDT;; Closed;; --;; "
    "1 minute;; --;; \n"
    "North Portal;; North Portal, SK/Portal, ND;; 2026-10-03 11:15 CST;; No Delay;; --;; "
    "No Delay;; --;; \n"
    "\n"
).encode()


def test_wait_values():
    assert client.parse_wait("No Delay").minutes == 0
    assert client.parse_wait("Aucun délai").status == "no_delay"
    assert client.parse_wait("1 minute").minutes == 1
    assert client.parse_wait("26 minutes").minutes == 26
    assert client.parse_wait("--").status == "not_reported"
    assert client.parse_wait("Ne s'applique pas").status == "not_applicable"
    assert client.parse_wait("Fermé").status == "closed"
    assert client.parse_wait("Lane maintenance").status == "other"


def test_waits_written_as_a_whole_duration():
    # The French feed's form on 2026-12-25, when the English one said "15 minutes".
    french = client.parse_wait("0 semaine, 0 jour, 0 heure, 15 minutes")
    assert (french.status, french.minutes) == ("minutes", 15)
    assert client.parse_wait("0 semaine, 0 jour, 1 heure, 5 minutes").minutes == 65
    assert client.parse_wait("2 hours, 1 minute").minutes == 121
    assert client.parse_wait("1 heure, voie fermée").status == "other"


def test_a_temporary_closure_is_closed():
    assert client.parse_wait("Temporarily closed").status == "closed"
    assert client.parse_wait("Temporairement fermé").status == "closed"


def test_update_time_zones():
    eastern = client.parse_updated("2026-10-03 13:20 EDT")
    assert eastern is not None and eastern.utcoffset() == timedelta(hours=-4)
    french = client.parse_updated("2026-10-03 13:54 HAA")
    assert french is not None and french.utcoffset() == timedelta(hours=-3)
    assert client.parse_updated("2026-10-03 13:54 XYZ") is None


def test_parse_file_fields():
    crossings = client.parse_file(_EN.decode("utf-8-sig"))
    assert [c.office for c in crossings] == [
        "St. Stephen",
        "Peace Bridge",
        "Ambassador Bridge",
        "North Portal",
    ]
    peace = crossings[1]
    assert (peace.province, peace.us_state) == ("ON", "NY")
    assert peace.travellers_canada_bound is not None
    assert peace.travellers_canada_bound.minutes == 26
    assert peace.travellers_us_bound is not None
    assert peace.travellers_us_bound.status == "not_reported"
    assert crossings[3].updated_at is not None
    assert crossings[3].updated_at.utcoffset() == timedelta(hours=-6)
    with pytest.raises(UpstreamError):
        client.parse_file("<html>moved</html>")
