"""error_code and hint_for go by the error actually raised, not by what it chains."""

from __future__ import annotations

import httpx
import pytest
from fastmcp.exceptions import NotFoundError, ToolError

from maplestats_mcp.shared.breaker import CircuitOpen
from maplestats_mcp.shared.error_hints import error_code, hint_for, with_hint
from maplestats_mcp.shared.errors import (
    InvalidInput,
    ModuleUnavailable,
    TooLarge,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.http import NotJsonResponse


def _raised_inside(outer: Exception, inner: Exception, *, cause: bool = False) -> Exception:
    try:
        try:
            raise inner
        except type(inner) as handled:
            if cause:
                raise outer from handled
            # The implicit __context__ is what is tested.
            raise outer
    except type(outer) as caught:
        return caught


def test_invalid_input_raised_while_handling_an_outage_is_coded_invalid_input():
    exc = _raised_inside(InvalidInput("year must be 2020 or later"), UpstreamUnavailable("down"))
    assert error_code(exc) == "invalid_input"
    assert "source is down" not in hint_for(exc, "en")


def test_the_same_holds_for_an_explicit_cause():
    exc = _raised_inside(InvalidInput("bad"), UpstreamUnavailable("down"), cause=True)
    assert error_code(exc) == "invalid_input"


def test_a_toolerror_wrapper_defers_to_the_error_it_wraps():
    inner = _raised_inside(InvalidInput("bad"), UpstreamUnavailable("down"))
    wrapped = _raised_inside(ToolError("Error calling tool"), inner, cause=True)
    assert error_code(wrapped) == "invalid_input"


def test_a_paused_host_has_its_own_code_and_says_maplestats_is_up():
    exc = CircuitOpen("www150.statcan.gc.ca failed 5 times in a row")
    assert error_code(exc) == "upstream_paused"
    text = str(with_hint(exc, "en"))
    assert text.startswith("[upstream_paused]")
    assert "MapleStats itself is up" in text and "docs://status" in text
    assert "MapleStats fonctionne" in str(with_hint(exc, "fr"))


def test_an_ordinary_outage_keeps_upstream_unavailable():
    assert error_code(UpstreamUnavailable("down")) == "upstream_unavailable"


def test_an_upstream_error_reporting_a_5xx_is_still_an_outage():
    exc = UpstreamError("the portal returned HTTP 503")
    assert error_code(exc) == "upstream_unavailable"


def test_module_unavailable_keeps_its_code_and_its_own_fix():
    # PR #247: raised while handling the "Unknown tool" NotFoundError it replaces.
    exc = _raised_inside(
        ModuleUnavailable("cdc_x cannot run on this server: ... Fix: this is a fault"),
        NotFoundError("Unknown tool: 'cdc_x'"),
    )
    assert error_code(exc) == "module_unavailable"
    hinted = with_hint(exc, "en")
    assert hinted is not None
    assert str(hinted).startswith("[module_unavailable]")
    assert "call search_tools with a plain-language" not in str(hinted)


def _status_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://example.ca/data")
    return httpx.HTTPStatusError("bad", request=request, response=httpx.Response(status))


@pytest.mark.parametrize(
    "inner, code",
    [
        (_status_error(503), "upstream_unavailable"),
        (_status_error(429), "upstream_unavailable"),
        (httpx.ReadTimeout("slow"), "upstream_unavailable"),
        (httpx.ConnectError("refused"), "upstream_unavailable"),
        (_status_error(404), "upstream_error"),
        (NotJsonResponse("not JSON", "<html>"), "upstream_error"),
    ],
)
def test_an_httpx_error_no_module_wrapped_is_coded_as_the_source_failing(inner, code):
    wrapped = _raised_inside(ToolError("Error calling tool"), inner, cause=True)
    assert error_code(wrapped) == code


def test_a_typed_error_raised_from_an_httpx_error_still_decides():
    exc = _raised_inside(InvalidInput("no such id"), _status_error(503), cause=True)
    assert error_code(exc) == "invalid_input"


def test_a_file_over_the_size_cap_is_not_told_to_retry():
    exc = TooLarge("https://x.ca/a.csv declares 90,000,000 bytes; this reader stops at 50,000,000.")
    text = str(with_hint(exc, "en"))
    assert text.startswith("[too_large]")
    assert "do not retry" in text and "retry once" not in text
    assert "ne réessayez pas" in str(with_hint(exc, "fr"))
    assert error_code(UpstreamError("bad shape")) == "upstream_error"
