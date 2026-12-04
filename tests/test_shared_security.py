from __future__ import annotations

import asyncio
import logging
from typing import Any, cast

import pytest

from maplestats_mcp import config
from maplestats_mcp.shared import security
from maplestats_mcp.shared.security import (
    origin_allowed,
    with_cors,
    with_health_endpoint,
    with_http_security,
)


def _scope(method: str = "POST", path: str = "/mcp", headers=None, client=("1.2.3.4", 1)):
    return {
        "type": "http",
        "method": method,
        "path": path,
        "headers": headers or [],
        "client": client,
    }


async def _call(app, scope) -> int:
    messages: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    return next(m["status"] for m in messages if m["type"] == "http.response.start")


async def _ok_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b""})


async def test_missing_or_wrong_token_is_401():
    app = with_http_security(_ok_app, auth_token="secret")
    assert await _call(app, _scope()) == 401
    wrong = [(b"authorization", b"Bearer nope")]
    assert await _call(app, _scope(headers=wrong)) == 401


async def test_valid_token_is_accepted():
    app = with_http_security(_ok_app, auth_token="secret")
    assert await _call(app, _scope(headers=[(b"authorization", b"Bearer secret")])) == 200


async def test_non_ascii_token_is_401_not_a_crash():
    app = with_http_security(_ok_app, auth_token="secret")
    headers = [(b"authorization", "Bearer sécret".encode("latin-1"))]
    assert await _call(app, _scope(headers=headers)) == 401


async def test_rate_limit_returns_429():
    app = with_http_security(_ok_app, rate_limit_requests=2, rate_limit_window_seconds=60)
    assert await _call(app, _scope()) == 200
    assert await _call(app, _scope()) == 200
    assert await _call(app, _scope()) == 429


async def test_refusals_are_reported_by_reason_without_the_caller():
    # /stats counts them (shared/usage.py): on 2026-11-20 six steps of the Azure live
    # check met refusals the server kept no trace of.
    reasons: list[str] = []
    app = with_http_security(
        _ok_app, rate_limit_requests=1, rate_limit_window_seconds=60, on_refusal=reasons.append
    )
    assert await _call(app, _scope()) == 200
    assert await _call(app, _scope()) == 429
    assert await _call(app, _scope(client=("5.6.7.8", 1))) == 200
    assert reasons == ["rate_limited"]


async def test_each_request_reports_its_forwarding_shape_and_no_address():
    # 52.4.10.20 stands for a caller; Python counts documentation ranges as private.
    seen: list[tuple[int, str, int]] = []
    app = with_http_security(_ok_app, on_request=lambda *shape: seen.append(shape))

    def via(value: str | None, client=("100.100.0.7", 1)):
        headers = [(b"x-forwarded-for", value.encode())] if value is not None else []
        return _scope(headers=headers, client=client)

    await _call(app, via(None))
    await _call(app, via("52.4.10.20"))
    await _call(app, via("52.4.10.20, 100.100.0.12"))
    await _call(app, via("garbage"))
    assert [(n, last) for n, last, _ in seen] == [
        (0, "none"),
        (1, "public"),
        (2, "private"),  # an internal hop after the caller (100.64.0.0/10 counts)
        (1, "public"),
    ]
    assert all(isinstance(callers, int) and callers >= 1 for *_, callers in seen)


async def test_trusted_proxy_reads_the_rightmost_forwarded_address():
    # Azure Container Apps' ingress connects to the app itself and appends the caller's
    # address to X-Forwarded-For; whatever the caller wrote sits to its left. With the
    # header trusted (the Azure deploy, since 2026-11-20), callers get their own bucket
    # and a forged entry does not buy a new one.
    app = with_http_security(
        _ok_app, rate_limit_requests=1, rate_limit_window_seconds=60, trust_proxy_headers=True
    )
    ingress = ("100.100.0.7", 1)

    def via(*addresses: str):
        return _scope(headers=[(b"x-forwarded-for", ", ".join(addresses).encode())], client=ingress)

    assert await _call(app, via("203.0.113.5")) == 200
    assert await _call(app, via("198.51.100.9")) == 200
    assert await _call(app, via("1.1.1.1", "203.0.113.5")) == 429


async def test_blocked_429_send_does_not_stall_other_clients():
    # The 429 used to be sent while holding the rate limiter's shared lock,
    # so a client that never read its response froze every other client.
    app = with_http_security(_ok_app, rate_limit_requests=1, rate_limit_window_seconds=60)
    slow_client = ("5.6.7.8", 1)
    assert await _call(app, _scope(client=slow_client)) == 200

    send_started = asyncio.Event()
    never_drains = asyncio.Event()

    async def receive():
        return {"type": "http.request", "body": b""}

    async def blocked_send(message):
        send_started.set()
        await never_drains.wait()

    async def over_limit_request() -> None:
        await app(_scope(client=slow_client), receive, blocked_send)

    blocked = asyncio.create_task(over_limit_request())
    await asyncio.wait_for(send_started.wait(), timeout=1)
    try:
        status = await asyncio.wait_for(_call(app, _scope(client=("9.9.9.9", 1))), timeout=1)
        assert status == 200
    finally:
        blocked.cancel()
        with pytest.raises(asyncio.CancelledError):
            await blocked


async def test_open_sse_streams_do_not_consume_concurrency_slots():
    """Long-lived GET /mcp streams must not lock out POST tool calls."""
    release = asyncio.Event()

    async def streaming_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        if scope["method"] == "GET":
            await release.wait()
        await send({"type": "http.response.body", "body": b""})

    app = with_http_security(streaming_app, max_concurrent_requests=1, rate_limit_requests=0)
    streams = [asyncio.create_task(_call(app, _scope("GET"))) for _ in range(3)]
    await asyncio.sleep(0)
    assert await asyncio.wait_for(_call(app, _scope("POST")), timeout=1) == 200
    release.set()
    assert await asyncio.gather(*streams) == [200, 200, 200]


async def test_short_burst_queues_instead_of_503(monkeypatch):
    monkeypatch.setattr(security, "_QUEUE_TIMEOUT_SECONDS", 1.0)

    async def slow_app(scope, receive, send):
        await asyncio.sleep(0.05)
        await _ok_app(scope, receive, send)

    app = with_http_security(slow_app, max_concurrent_requests=2, rate_limit_requests=0)
    statuses = await asyncio.gather(*(_call(app, _scope()) for _ in range(6)))
    assert statuses == [200] * 6


async def test_saturated_server_still_sheds_load(monkeypatch):
    monkeypatch.setattr(security, "_QUEUE_TIMEOUT_SECONDS", 0.05)
    release = asyncio.Event()

    async def blocking_app(scope, receive, send):
        await release.wait()
        await _ok_app(scope, receive, send)

    reasons: list[str] = []
    app = with_http_security(
        blocking_app, max_concurrent_requests=1, rate_limit_requests=0, on_refusal=reasons.append
    )
    first = asyncio.create_task(_call(app, _scope()))
    await asyncio.sleep(0)
    assert await _call(app, _scope()) == 503
    release.set()
    assert await first == 200
    assert reasons == ["server_busy"]


async def test_health_bypasses_auth():
    app = with_health_endpoint(with_http_security(_ok_app, auth_token="secret"), version="x")
    assert await _call(app, _scope("GET", "/health")) == 200


async def _response(app, scope) -> tuple[int, dict[bytes, bytes]]:
    messages: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    start = next(m for m in messages if m["type"] == "http.response.start")
    return start["status"], {k.lower(): v for k, v in start["headers"]}


async def _no_options_app(scope, receive, send):
    # FastMCP's Streamable HTTP app answers OPTIONS on /mcp with 405.
    status = 405 if scope["method"] == "OPTIONS" else 200
    await send({"type": "http.response.start", "status": status, "headers": []})
    await send({"type": "http.response.body", "body": b""})


def _hosted(**security_options):
    secured = with_http_security(_no_options_app, **security_options)
    return with_cors(secured, allowed_origins=config.DEFAULT_ALLOWED_ORIGINS)


_SITE = [(b"origin", b"https://maplestats.danielstats.io")]


async def test_preflight_from_allowed_origin_gets_cors_headers():
    preflight = _SITE + [
        (b"access-control-request-method", b"POST"),
        (b"access-control-request-headers", b"content-type, mcp-session-id"),
    ]
    status, headers = await _response(_hosted(), _scope("OPTIONS", headers=preflight))
    assert status == 204
    assert headers[b"access-control-allow-origin"] == b"https://maplestats.danielstats.io"
    allow_headers = headers[b"access-control-allow-headers"].lower()
    for name in (b"content-type", b"mcp-session-id", b"mcp-protocol-version", b"authorization"):
        assert name in allow_headers
    assert b"POST" in headers[b"access-control-allow-methods"]


async def test_preflight_bypasses_auth_and_rate_limit():
    app = _hosted(auth_token="secret", rate_limit_requests=1)
    statuses = [(await _response(app, _scope("OPTIONS", headers=_SITE)))[0] for _ in range(5)]
    assert statuses == [204] * 5
    # The preflights spent none of the budget: the first real call still passes.
    authed = _SITE + [(b"authorization", b"Bearer secret")]
    assert (await _response(app, _scope(headers=authed)))[0] == 200


async def test_options_skips_rate_limit_without_cors_wrapper():
    app = with_http_security(_no_options_app, auth_token="secret", rate_limit_requests=1)
    statuses = [await _call(app, _scope("OPTIONS")) for _ in range(3)]
    assert 401 not in statuses and 429 not in statuses


async def test_post_from_unknown_origin_is_403():
    evil = [(b"origin", b"https://evil.example")]
    assert (await _response(_hosted(), _scope(headers=evil)))[0] == 403
    assert (await _response(_hosted(), _scope("OPTIONS", headers=evil)))[0] == 403


async def test_post_without_origin_is_allowed_without_cors_headers():
    status, headers = await _response(_hosted(), _scope())
    assert status == 200
    assert b"access-control-allow-origin" not in headers


async def test_allowed_origin_response_exposes_session_id():
    local = [(b"origin", b"http://localhost:3000")]
    status, headers = await _response(_hosted(), _scope(headers=local))
    assert status == 200
    assert headers[b"access-control-allow-origin"] == b"http://localhost:3000"
    assert b"mcp-session-id" in headers[b"access-control-expose-headers"].lower()


async def test_error_responses_carry_cors_headers():
    status, headers = await _response(_hosted(auth_token="secret"), _scope(headers=_SITE))
    assert status == 401
    assert headers[b"access-control-allow-origin"] == b"https://maplestats.danielstats.io"


def test_origin_patterns():
    allowed = ["https://*.office.com", "http://localhost:*", "https://example.org"]
    assert origin_allowed("https://excel.office.com", allowed)
    assert not origin_allowed("https://office.com", allowed)
    assert not origin_allowed("https://excel.office.com.evil.example", allowed)
    assert origin_allowed("http://localhost", allowed)
    assert origin_allowed("http://LOCALHOST:8080", allowed)
    assert not origin_allowed("http://localhost.evil.example", allowed)
    assert not origin_allowed("http://localhost:80x", allowed)
    assert origin_allowed("https://example.org/", allowed)
    assert not origin_allowed("null", allowed)
    assert not origin_allowed("https://excel.office.com", config.DEFAULT_ALLOWED_ORIGINS)
    assert origin_allowed("https://anything.example", ["*"])


def test_subdomain_wildcard_matches_an_origin_with_a_port():
    allowed = ["https://*.dev.example"]
    assert origin_allowed("https://app.dev.example", allowed)
    assert origin_allowed("https://app.dev.example:3000", allowed)
    assert origin_allowed("https://APP.dev.example:443/", allowed)
    assert not origin_allowed("https://dev.example:3000", allowed)
    assert not origin_allowed("https://app.dev.example:30x0", allowed)
    assert not origin_allowed("https://app.dev.example.evil.example:3000", allowed)
    assert not origin_allowed("http://app.dev.example:3000", allowed)
    # A port written into the entry itself still has to match exactly.
    pinned = ["https://*.dev.example:8443"]
    assert origin_allowed("https://app.dev.example:8443", pinned)
    assert not origin_allowed("https://app.dev.example:9000", pinned)
    assert not origin_allowed("https://app.dev.example", pinned)


def test_allowed_origins_env(monkeypatch):
    monkeypatch.delenv("MAPLE_ALLOWED_ORIGINS", raising=False)
    assert config.get_allowed_origins() == config.DEFAULT_ALLOWED_ORIGINS
    monkeypatch.setenv("MAPLE_ALLOWED_ORIGINS", " https://*.office.com , https://a.example ")
    assert config.get_allowed_origins() == ("https://*.office.com", "https://a.example")


def test_hosted_app_refuses_require_auth_without_a_token(monkeypatch):
    from maplestats_mcp.asgi import build_asgi_app

    # `uvicorn maplestats_mcp.asgi:app` imports this module and never runs
    # __main__.main(), so the refusal has to happen while the app is built.
    monkeypatch.setenv("MAPLE_REQUIRE_AUTH", "1")
    monkeypatch.delenv("MAPLE_AUTH_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="MAPLE_REQUIRE_AUTH"):
        build_asgi_app()
    monkeypatch.setenv("MAPLE_AUTH_TOKEN", "secret")
    assert build_asgi_app() is not None


def test_external_bind_without_a_token_is_warned_about(monkeypatch, caplog):
    from maplestats_mcp.asgi import check_hosting_config

    monkeypatch.delenv("MAPLE_REQUIRE_AUTH", raising=False)
    monkeypatch.delenv("MAPLE_AUTH_TOKEN", raising=False)
    with caplog.at_level(logging.WARNING, logger="maplestats_mcp.asgi"):
        monkeypatch.setenv("MAPLE_HOST", "0.0.0.0")
        check_hosting_config()
        assert "bound externally without MAPLE_AUTH_TOKEN" in caplog.text
        caplog.clear()
        # Quiet for a loopback bind, and for an external one that has a token.
        monkeypatch.setenv("MAPLE_HOST", "127.0.0.1")
        check_hosting_config()
        monkeypatch.setenv("MAPLE_HOST", "0.0.0.0")
        monkeypatch.setenv("MAPLE_AUTH_TOKEN", "secret")
        check_hosting_config()
        assert caplog.text == ""


def test_hosted_app_answers_preflight_and_rejects_foreign_origin():
    from starlette.testclient import TestClient

    from maplestats_mcp.asgi import build_asgi_app

    with TestClient(cast(Any, build_asgi_app())) as client:
        preflight = client.options(
            "/mcp",
            headers={
                "Origin": "https://maplestats.danielstats.io",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert preflight.status_code == 204
        assert preflight.headers["access-control-allow-origin"] == (
            "https://maplestats.danielstats.io"
        )
        evil = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Origin": "https://evil.example", "Accept": "application/json"},
        )
        assert evil.status_code == 403


async def test_oversized_body_is_413_before_the_app_runs():
    app = with_http_security(_ok_app, max_body_bytes=10)
    big = [(b"content-length", b"11")]
    assert await _call(app, _scope(headers=big)) == 413
    assert await _call(app, _scope(headers=[(b"content-length", b"10")])) == 200


async def test_chunked_body_past_the_cap_reads_as_a_disconnect():
    seen: list[dict] = []

    async def reader(scope, receive, send):
        seen.append(await receive())
        seen.append(await receive())
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    chunks = iter(
        [
            {"type": "http.request", "body": b"x" * 8, "more_body": True},
            {"type": "http.request", "body": b"x" * 8, "more_body": False},
        ]
    )

    async def receive():
        return next(chunks)

    async def send(message):
        pass

    app = with_http_security(reader, max_body_bytes=10)
    await app(_scope(), receive, send)
    assert seen[0]["type"] == "http.request" and seen[1] == {"type": "http.disconnect"}


async def test_one_client_cannot_hold_every_slot():
    release = asyncio.Event()

    async def slow(scope, receive, send):
        await release.wait()
        await _ok_app(scope, receive, send)

    app = with_http_security(slow, max_concurrent_requests=8, max_requests_per_client=2)
    held = [asyncio.create_task(_call(app, _scope())) for _ in range(2)]
    await asyncio.sleep(0)
    assert await _call(app, _scope()) == 429
    other = asyncio.create_task(_call(app, _scope(client=("5.6.7.8", 1))))
    await asyncio.sleep(0)
    release.set()
    assert await other == 200
    assert await asyncio.gather(*held) == [200, 200]


def test_ipv6_addresses_share_their_slash_64_bucket():
    assert security._bucket("2001:db8:1:2::1") == security._bucket("2001:db8:1:2:ffff::9")
    assert security._bucket("2001:db8:1:2::1") != security._bucket("2001:db8:1:3::1")
    assert security._bucket("::ffff:1.2.3.4") == "1.2.3.4"
    assert security._bucket("1.2.3.4") == "1.2.3.4"
    assert security._bucket("unknown") == "unknown"


async def test_admin_header_gets_its_own_slots_when_public_pool_is_full(monkeypatch):
    monkeypatch.setattr(security, "_QUEUE_TIMEOUT_SECONDS", 0.05)
    release = asyncio.Event()

    async def blocking_app(scope, receive, send):
        if scope["path"] == "/mcp" and not any(
            k == b"x-maple-internal" for k, _ in scope["headers"]
        ):
            await release.wait()
        await _ok_app(scope, receive, send)

    app = with_http_security(
        blocking_app, max_concurrent_requests=1, rate_limit_requests=0, admin_token="god"
    )
    held = asyncio.create_task(_call(app, _scope()))
    await asyncio.sleep(0)
    assert await _call(app, _scope()) == 503
    admin = [(b"x-maple-internal", b"god")]
    assert await _call(app, _scope(headers=admin)) == 200
    assert await _call(app, _scope(headers=[(b"x-maple-internal", b"nope")])) == 503
    release.set()
    assert await held == 200


async def test_admin_header_skips_rate_limit():
    app = with_http_security(_ok_app, rate_limit_requests=1, admin_token="god")
    assert await _call(app, _scope()) == 200
    assert await _call(app, _scope()) == 429
    admin = [(b"x-maple-internal", b"god")]
    assert [await _call(app, _scope(headers=admin)) for _ in range(5)] == [200] * 5


async def test_admin_header_without_configured_token_is_ordinary():
    app = with_http_security(_ok_app, rate_limit_requests=1)
    assert await _call(app, _scope(headers=[(b"x-maple-internal", b"")])) == 200
    assert await _call(app, _scope(headers=[(b"x-maple-internal", b"anything")])) == 429


async def test_admin_header_still_needs_the_bearer_token_when_auth_is_on():
    app = with_http_security(_ok_app, auth_token="secret", admin_token="god")
    admin = [(b"x-maple-internal", b"god")]
    assert await _call(app, _scope(headers=admin)) == 401
    both = [*admin, (b"authorization", b"Bearer secret")]
    assert await _call(app, _scope(headers=both)) == 200
