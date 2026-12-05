"""The answer-key check skips a source outage, including StatCan's overnight lock."""

from __future__ import annotations

import httpx

from tests.maple_test.build_key import is_outage


def _status(status: int, url: str) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", url)
    response = httpx.Response(status, request=request)
    return httpx.HTTPStatusError(f"HTTP {status}", request=request, response=response)


def test_statcans_lock_and_server_errors_are_outages() -> None:
    wds = "https://www150.statcan.gc.ca/t1/wds/rest/getSeriesInfoFromVector"
    assert is_outage(_status(409, wds))
    assert is_outage(_status(503, "https://api.worldbank.org/v2/x"))
    assert is_outage(httpx.ConnectError("refused"))


def test_other_client_errors_are_drift() -> None:
    assert not is_outage(_status(404, "https://www150.statcan.gc.ca/t1/wds/rest/x"))
    assert not is_outage(_status(409, "https://api.worldbank.org/v2/x"))
    assert not is_outage(ValueError("shape changed"))
