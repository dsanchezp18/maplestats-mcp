"""The answer-key check skips a source outage, including StatCan's overnight lock."""

from __future__ import annotations

import json

import httpx
import pytest

from tests.maple_test import build_key_v3, sources_v2_a, sources_v2_b
from tests.maple_test.build_key import SKIPPED_EXIT, build_or_skip, is_outage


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


def _challenged(request: httpx.Request) -> httpx.Response:
    return httpx.Response(403, headers={"Cf-Mitigated": "challenge"}, request=request)


def test_a_bot_check_is_an_outage_and_a_plain_403_is_not(monkeypatch) -> None:
    url = build_key_v3.AB + "package_show"
    monkeypatch.setattr(build_key_v3.time, "sleep", lambda _: None)
    challenged = httpx.Client(transport=httpx.MockTransport(_challenged))
    monkeypatch.setattr(build_key_v3, "_client", challenged)
    with pytest.raises(httpx.HTTPStatusError) as caught:
        build_key_v3.polite("GET", url)
    assert is_outage(caught.value)
    refused = httpx.MockTransport(lambda request: httpx.Response(403, request=request))
    monkeypatch.setattr(build_key_v3, "_client", httpx.Client(transport=refused))
    with pytest.raises(SystemExit):
        build_key_v3.polite("GET", url)


def test_a_source_that_is_down_skips_only_its_own_questions(capsys) -> None:
    def question(value: int) -> dict:
        return {"expected": {"n": value}, "citations": []}

    def fine() -> list[dict]:
        return [question(1), question(2)]

    def down() -> list[dict]:
        raise _status(503, "https://open.alberta.ca/x")

    def last() -> list[dict]:
        return [question(4)]

    old = {"questions": [{"id": f"T-{i:02d}", **question(i)} for i in range(1, 5)]}
    assert build_key_v3.check(old, ((fine, 2), (last, 1))) == 1  # T-03 is 3, not 4
    assert build_key_v3.check(old, ((fine, 2), (down, 1), (last, 1))) == SKIPPED_EXIT
    assert "down (T-03 on, 1 questions) not checked" in capsys.readouterr().out
    old["questions"][3]["expected"] = {"n": 5}
    assert build_key_v3.check(old, ((fine, 2), (down, 1), (last, 1))) == 1
    assert "T-04: expected {'n': 5} -> {'n': 4}" in capsys.readouterr().out


def test_the_parts_cover_the_saved_v3_key() -> None:
    saved = json.loads(build_key_v3.KEY.read_text(encoding="utf-8"))["questions"]
    assert sum(size for _, size in build_key_v3.PARTS) == len(saved)
