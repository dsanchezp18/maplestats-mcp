from __future__ import annotations

import json

import pytest

from maplestats_mcp.shared.ckan import (
    CkanConfig,
    action,
    excerpt,
    parse_dt,
    pick_translated,
    to_bool,
)
from maplestats_mcp.shared.errors import UpstreamError

_CONFIG = CkanConfig(
    source="ckan-test",
    base_url="https://example.invalid/api/3/action/",
    rate_limit_per_second=100.0,
    rate_limit_capacity=100.0,
)


async def test_action_unwraps_successful_envelope(httpx_mock):
    httpx_mock.add_response(
        url="https://example.invalid/api/3/action/site_read",
        json={"help": "h", "success": True, "result": True},
    )
    result = await action(_CONFIG, "site_read")
    assert result is True


async def test_action_with_a_json_body_posts_it(httpx_mock):
    # A datastore_search filter listing every day of a range does not fit in a URL.
    httpx_mock.add_response(
        url="https://example.invalid/api/3/action/datastore_search",
        method="POST",
        json={"help": "h", "success": True, "result": {"records": []}},
    )
    days = [f"2025-01-{n:02d}" for n in range(1, 32)]
    body = {"resource_id": "r", "filters": {"start_date": days}}
    result = await action(_CONFIG, "datastore_search", json_body=body)
    assert result == {"records": []}
    request = httpx_mock.get_request()
    assert request.method == "POST"
    assert json.loads(request.content) == body


async def test_action_uses_the_portal_timeout(httpx_mock):
    # Quebec's organization_list needs more than the 30 s default (2026-09-26).
    slow = CkanConfig(
        source="ckan-test-slow",
        base_url="https://example.invalid/api/3/action/",
        rate_limit_per_second=100.0,
        rate_limit_capacity=100.0,
        timeout=60.0,
    )
    httpx_mock.add_response(
        url="https://example.invalid/api/3/action/organization_list",
        json={"help": "h", "success": True, "result": []},
    )
    await action(slow, "organization_list")
    assert httpx_mock.get_request().extensions["timeout"]["read"] == 60.0


async def test_action_raises_upstream_error_on_unsuccessful_envelope(httpx_mock):
    """A 200 response with success: false is a distinct failure mode from
    a 4xx status - still not something a caller should treat as data."""
    httpx_mock.add_response(
        url="https://example.invalid/api/3/action/site_read",
        json={"help": "h", "success": False, "result": None},
    )
    with pytest.raises(UpstreamError):
        await action(_CONFIG, "site_read")


async def test_action_raises_upstream_error_on_missing_result_key(httpx_mock):
    """success: true with no "result" key at all (e.g. a misbehaving
    intermediary CDN/WAF) must not leak a raw KeyError past the typed
    error boundary."""
    httpx_mock.add_response(
        url="https://example.invalid/api/3/action/site_read",
        json={"help": "h", "success": True},
    )
    with pytest.raises(UpstreamError):
        await action(_CONFIG, "site_read")


def test_pick_translated_falls_back_to_english_then_flat():
    assert pick_translated("flat", {"en": "english", "fr": "french"}, "fr") == "french"
    assert pick_translated("flat", {"en": "english"}, "fr") == "english"
    assert pick_translated("flat", None, "fr") == "flat"
    assert pick_translated(None, None, "fr") == ""


def test_parse_dt_handles_missing_and_invalid():
    assert parse_dt(None) is None
    assert parse_dt("") is None
    assert parse_dt("not-a-date") is None
    assert parse_dt("2024-01-01T00:00:00") is not None


def test_excerpt_truncates_with_ellipsis():
    assert excerpt("short", 10) == "short"
    assert excerpt("a very long string indeed", 10) == "a very lon…"


def test_excerpt_handles_zero_max_length():
    assert excerpt("anything", 0) == ""


def test_to_bool_handles_real_bools_and_ckan_string_booleans():
    assert to_bool(True) is True
    assert to_bool(False) is False
    assert to_bool("true") is True
    assert to_bool("True") is True
    assert to_bool("false") is False
    assert to_bool("False") is False
    assert to_bool(None) is False
