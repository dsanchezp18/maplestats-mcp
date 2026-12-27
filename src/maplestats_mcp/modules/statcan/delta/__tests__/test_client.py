from __future__ import annotations

import httpx

from maplestats_mcp.modules.statcan.delta import client


async def test_get_file_link_existing_file(httpx_mock):
    httpx_mock.add_response(
        method="HEAD",
        url="https://www150.statcan.gc.ca/delta/20260918.zip",
        headers={"Content-Length": "4688355"},
    )
    result = await client.get_file_link("2026-09-18")
    assert result.exists is True
    assert result.size_bytes == 4688355
    assert result.url == "https://www150.statcan.gc.ca/delta/20260918.zip"


async def test_get_file_link_missing_file(httpx_mock):
    httpx_mock.add_response(
        method="HEAD", url="https://www150.statcan.gc.ca/delta/20260920.zip", status_code=404
    )
    result = await client.get_file_link("2026-09-20")
    assert result.exists is False
    assert result.size_bytes is None


async def test_head_is_retried_after_a_timeout(httpx_mock):
    """Live 2026-10-02: one HEAD timed out after 15.5 s, the next answered in 0.3 s."""
    url = "https://www150.statcan.gc.ca/delta/20261001.zip"
    httpx_mock.add_exception(httpx.ReadTimeout("timed out"), method="HEAD", url=url)
    httpx_mock.add_response(
        method="HEAD", url=url, headers={"Content-Length": "3874723643"}, status_code=200
    )
    result = await client.get_file_link("2026-10-01")
    assert result.exists is True
    assert result.size_bytes == 3_874_723_643
