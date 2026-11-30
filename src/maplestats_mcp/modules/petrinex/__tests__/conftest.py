"""Fixtures for the Petrinex tests: the fake Petrinex host, and today's date."""

from __future__ import annotations

from datetime import date

import pytest

from maplestats_mcp.modules.petrinex import client
from maplestats_mcp.modules.petrinex.__tests__.helpers import ANY_FILE, Server


@pytest.fixture
def serve(httpx_mock):
    def install(blobs: dict[str, bytes]) -> Server:
        server = Server(blobs)
        httpx_mock.add_callback(server, url=ANY_FILE, is_reusable=True, is_optional=True)
        return server

    return install


@pytest.fixture(autouse=True)
def today(monkeypatch):
    """Today is 2026-11-29: 2026-10 is the newest month and still open to first reports."""
    monkeypatch.setattr(client, "_today", lambda: date(2026, 11, 29))
