"""error_code and hint_for go by the error actually raised, not by what it chains."""

from __future__ import annotations

from maplestats_mcp.shared.breaker import CircuitOpen
from maplestats_mcp.shared.error_hints import error_code, with_hint
from maplestats_mcp.shared.errors import (
    InvalidInput,
    TooLarge,
    UpstreamError,
    UpstreamUnavailable,
)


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


def test_the_same_holds_for_an_explicit_cause():
    exc = _raised_inside(InvalidInput("bad"), UpstreamUnavailable("down"), cause=True)
    assert error_code(exc) == "invalid_input"


def test_a_paused_host_has_its_own_code_and_says_maplestats_is_up():
    exc = CircuitOpen("www150.statcan.gc.ca failed 5 times in a row")
    assert error_code(exc) == "upstream_paused"
    text = str(with_hint(exc, "en"))
    assert text.startswith("[upstream_paused]")
    assert "MapleStats itself is up" in text and "docs://status" in text
    assert "MapleStats fonctionne" in str(with_hint(exc, "fr"))


def test_an_upstream_error_reporting_a_5xx_is_still_an_outage():
    exc = UpstreamError("the portal returned HTTP 503")
    assert error_code(exc) == "upstream_unavailable"


def test_a_file_over_the_size_cap_is_not_told_to_retry():
    exc = TooLarge("https://x.ca/a.csv declares 90,000,000 bytes; this reader stops at 50,000,000.")
    text = str(with_hint(exc, "en"))
    assert text.startswith("[too_large]")
    assert "do not retry" in text and "retry once" not in text
    assert "ne réessayez pas" in str(with_hint(exc, "fr"))
    assert error_code(UpstreamError("bad shape")) == "upstream_error"
