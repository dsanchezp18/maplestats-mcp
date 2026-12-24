"""The answer-key check skips a source outage, including StatCan's overnight lock."""

from __future__ import annotations

import httpx
import pytest

from tests.maple_test import sources_v2_a, sources_v2_b
from tests.maple_test.build_key import build_or_skip, is_outage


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


@pytest.mark.parametrize("module", [sources_v2_a, sources_v2_b])
def test_a_v2_source_that_is_down_skips_the_check(module, monkeypatch) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    monkeypatch.setattr(module, "_client", httpx.Client(transport=httpx.MockTransport(refuse)))
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    fetch = module.get if module is sources_v2_a else module.get_json
    assert build_or_skip(lambda: fetch("https://api.weather.gc.ca/x"), check=True) is None


@pytest.mark.parametrize("module", [sources_v2_a, sources_v2_b])
def test_a_v2_source_that_moved_still_fails_the_check(module, monkeypatch) -> None:
    gone = httpx.MockTransport(lambda request: httpx.Response(404, request=request))
    monkeypatch.setattr(module, "_client", httpx.Client(transport=gone))
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    fetch = module.get if module is sources_v2_a else module.get_json
    with pytest.raises(SystemExit):
        build_or_skip(lambda: fetch("https://api.weather.gc.ca/x"), check=True)
