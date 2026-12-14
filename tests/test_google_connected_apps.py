"""Google Connected Apps domain challenge and its independence from OpenAI."""

from __future__ import annotations

import httpx
import pytest

from maplestats_mcp import config
from maplestats_mcp.shared.security import (
    GOOGLE_CONNECTED_APPS_PATH,
    OPENAI_APPS_CHALLENGE_PATH,
)


@pytest.mark.parametrize("value", [None, "", "   ", "  google-token  "])
def test_google_token_env(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("MAPLE_GOOGLE_CONNECTED_APPS_TOKEN", raising=False)
    else:
        monkeypatch.setenv("MAPLE_GOOGLE_CONNECTED_APPS_TOKEN", value)
    assert config.get_google_connected_apps_token() == ((value or "").strip() or None)


@pytest.mark.parametrize(
    ("google_token", "openai_token"),
    [
        ('google-"token"\\check', "openai-token"),
        ("google-token", None),
        (None, "openai-token"),
        (None, None),
    ],
)
async def test_hosted_challenges_are_independent_and_public(
    monkeypatch, google_token, openai_token
):
    from maplestats_mcp.asgi import build_asgi_app

    for name, value in [
        ("MAPLE_GOOGLE_CONNECTED_APPS_TOKEN", google_token),
        ("MAPLE_OPENAI_APPS_CHALLENGE", openai_token),
    ]:
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)

    monkeypatch.setenv("MAPLE_AUTH_TOKEN", "private-mcp-token")
    monkeypatch.setenv("MAPLE_REQUIRE_AUTH", "1")
    monkeypatch.setenv("MAPLE_PRELOAD", "0")
    transport = httpx.ASGITransport(app=build_asgi_app())  # pyright: ignore[reportArgumentType]
    async with httpx.AsyncClient(
        transport=transport, base_url="https://test", follow_redirects=False
    ) as client:
        google = await client.get(GOOGLE_CONNECTED_APPS_PATH)
        head = await client.head(GOOGLE_CONNECTED_APPS_PATH)
        openai = await client.get(OPENAI_APPS_CHALLENGE_PATH)
        guarded = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
        health = await client.get("/health")
        wrong_path = await client.get(GOOGLE_CONNECTED_APPS_PATH + ".json")
        wrong_method = await client.post(GOOGLE_CONNECTED_APPS_PATH)

    expected_google_status = 200 if google_token else 404
    assert google.status_code == head.status_code == expected_google_status
    assert google.headers["cache-control"] == "no-store"
    assert "location" not in google.headers
    assert head.content == b""
    assert int(head.headers["content-length"]) == len(google.content)
    if google_token:
        assert google.headers["content-type"] == "application/json"
        assert google.json() == {"verification_tokens": [google_token]}
    else:
        assert google.content == b"Not Found"

    assert openai.status_code == (200 if openai_token else 404)
    assert openai.headers["content-type"].startswith("text/plain")
    assert openai.content == (openai_token.encode() if openai_token else b"Not Found")
    assert guarded.status_code == 401
    assert health.status_code == 200
    assert wrong_path.status_code == 404
    assert wrong_method.status_code in (404, 405)
