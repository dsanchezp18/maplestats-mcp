"""Shared async HTTP GET with retry, used by every module's client.py.

Retries only genuinely transient statuses (429/500/502/503/504) with
exponential backoff. 409 is deliberately excluded — for StatCan's WDS,
409 means "data locked during the 12am-8:30am ET update window," a
scheduled state that retrying blindly will not resolve; callers that
need to interpret 409 specially (see modules/statcan/wds/client.py)
should catch httpx.HTTPStatusError themselves rather than rely on this
layer to retry it away.

`http2=True` below is load-bearing, not an optimization: diagnosed live
against statcan.gc.ca, a plain httpx/httpcore client with the default
`http2=False` sends a TLS ClientHello whose ALPN extension offers only
"http/1.1", and something on StatCan's network path (a WAF/CDN, not
this code) blocks exactly that fingerprint — confirmed by reproducing
the identical hang with a raw `ssl` socket once ALPN was narrowed to
that single value, and confirming it disappears the moment "h2" is
added back to the ALPN list. The connection still negotiates and
transacts over HTTP/1.1 either way; `http2=True` only changes what's
offered during the handshake, not what's actually used. Do not remove
this thinking it's dead weight — it is the fix for real connections to
this project's primary data source silently timing out.

Every client made here sends through `BreakerClient`, the per-host circuit
breaker in shared/breaker.py: a host that keeps failing is refused at once
for a cooldown instead of costing each caller its full timeout. The retrying
functions below run each call in `breaker.one_call()`, so their retries count
as one failure.
"""

from __future__ import annotations

import codecs
import functools
import json
import re
import ssl
from collections.abc import AsyncIterator, Callable, Coroutine, Iterator
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from maplestats_mcp import __version__
from maplestats_mcp.shared import challenge_notes, path_health, upstream_wait
from maplestats_mcp.shared.blocked_hosts import challenge_fix
from maplestats_mcp.shared.breaker import BREAKER, is_failure_status, one_call
from maplestats_mcp.shared.errors import CloudflareChallenge, PublisherBlock, TooLarge
from maplestats_mcp.shared.fr_typography import call_error
from maplestats_mcp.shared.i18n import fr_number

_RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
# Built from the package version so the User-Agent upstreams see (and can
# contact us about) never goes stale after a release.
_DEFAULT_HEADERS = {"User-Agent": f"maplestats-mcp/{__version__}"}


@dataclass
class RecordedRequest:
    """One upstream request made while recording (see `recording`)."""

    method: str
    url: str
    body: bytes
    content_type: str
    accept: str = ""
    status: int | None = None
    response_type: str = ""


# reproduce_code runs a tool inside `recording()` to learn the exact
# upstream requests (URL with every query parameter, POST body) instead
# of guessing them from the result's provenance URL, which often omits
# filters. Hooks on every client this module creates feed the list.
_recorded: ContextVar[list[RecordedRequest] | None] = ContextVar(
    "maplestats_recorded", default=None
)
_pending: dict[int, RecordedRequest] = {}


async def _record_request(request: httpx.Request) -> None:
    requests = _recorded.get()
    if requests is None:
        return
    # A streamed request has no readable body (AER's streamed downloads raised
    # RequestNotRead here, 2026-09-25); every body worth replaying is small.
    try:
        body = request.content
    except httpx.RequestNotRead:
        body = b""
    entry = RecordedRequest(
        method=request.method,
        url=str(request.url),
        body=body,
        content_type=request.headers.get("content-type", ""),
        accept=request.headers.get("accept", ""),
    )
    requests.append(entry)
    _pending[id(request)] = entry


async def _record_response(response: httpx.Response) -> None:
    entry = _pending.pop(id(response.request), None)
    if entry is not None:
        entry.status = response.status_code
        entry.response_type = response.headers.get("content-type", "")


_HOOKS = {"request": [_record_request], "response": [_record_response]}


@contextmanager
def recording() -> Iterator[list[RecordedRequest]]:
    """Collect every upstream request made in this context."""
    requests: list[RecordedRequest] = []
    token = _recorded.set(requests)
    try:
        yield requests
    finally:
        _recorded.reset(token)
        # Requests that never got a response (errors) must not linger.
        for key in [k for k, v in _pending.items() if v in requests]:
            _pending.pop(key, None)


def is_recording() -> bool:
    return _recorded.get() is not None


_track = upstream_wait.track


def breaker_key(host: str, path: str) -> str:
    """The breaker's key: the host, or host/group for a StatCan host whose paths fail apart.

    www150 serves WDS, SDMX, CIMT, The Daily and the file downloads, and its paths time
    out independently (checked live 2026-11-27: vectors, SDMX and CIMT timed out while
    metadata, Daily and the indicators answered). One breaker for the host let the slow
    paths pause the healthy ones, so each group gets its own. The groups are the fixed
    ones in path_health.PATHS, never a caller's text.
    """
    group = path_health.path_key(host, path)
    return f"{host}/{group}" if group else host


class BreakerClient(httpx.AsyncClient):
    """An AsyncClient whose every request passes the host's circuit breaker.

    Overriding `send` covers get, post, request and stream alike, and keeps
    httpx's own transport (http2, verify, proxies) and pytest-httpx's mocks.
    A request to a host whose breaker is open raises breaker.CircuitOpen (an
    UpstreamUnavailable) before anything is sent. A read timeout while a
    streamed body is read happens after `send` returns and is not counted.
    """

    async def send(self, request: httpx.Request, *args: Any, **kwargs: Any) -> httpx.Response:
        host = request.url.host
        key = breaker_key(host, request.url.path)
        probe = BREAKER.before_request(key)
        _track(1)
        try:
            response = await super().send(request, *args, **kwargs)
        except httpx.TimeoutException:
            _track(-1)
            BREAKER.record_failure(key, "timeout", probe=probe)
            raise
        except (httpx.NetworkError, httpx.RemoteProtocolError):
            _track(-1)
            BREAKER.record_failure(key, "network", probe=probe)
            raise
        except BaseException:
            _track(-1)
            BREAKER.release(key, probe=probe)
            raise
        if kwargs.get("stream"):
            # A streamed body is read after send returns: the wait lasts until the
            # response is closed (httpx's stream() closes it on exit).
            close = response.aclose
            closed = False

            async def aclose() -> None:
                nonlocal closed
                if not closed:
                    closed = True
                    _track(-1)
                await close()

            response.aclose = aclose  # type: ignore[method-assign]
        else:
            _track(-1)
        if response.headers.get("cf-mitigated", "").lower() == "challenge":
            BREAKER.record_failure(key, "cloudflare", probe=probe)
            path_health.record_challenge(host, request.url.path)
        elif is_failure_status(response.status_code):
            BREAKER.record_failure(key, "server_error", probe=probe)
        elif response.status_code == 403:
            # Neither: Cloudflare's challenge without its header is only known
            # once the body is read (raise_if_cloudflare_challenge counts it).
            BREAKER.release(key, probe=probe)
        else:
            BREAKER.record_success(key)
            path_health.record_answer(host, request.url.path)
        return response


def counted_once[**P, R](
    fn: Callable[P, Coroutine[Any, Any, R]],
) -> Callable[P, Coroutine[Any, Any, R]]:
    """Run `fn` (a call with its own retries) in breaker.one_call(): one failure at most."""

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        with one_call():
            return await fn(*args, **kwargs)

    return wrapper


_client = BreakerClient(timeout=30.0, http2=True, event_hooks=_HOOKS)


def new_client(
    *,
    timeout: float = 30.0,
    http2: bool = True,
    follow_redirects: bool = False,
    verify: ssl.SSLContext | bool = True,
    headers: dict[str, str] | None = None,
) -> httpx.AsyncClient:
    """A module-owned client, for the few sources the shared singleton cannot serve.

    Use this instead of a bare `httpx.AsyncClient(...)` when a source
    needs its own cookie jar (a session warm-up the shared client must
    not leak into other sources), redirect following, or `http2=False`
    (CRA's registry page, see its client.py), or a `verify` context that
    adds an intermediate certificate a server fails to send (CIPO's
    opic-cipo.ca, see ised/ip_horizons/client.py), or extra `headers` a
    source requires (StatCan's /n1/ listings, see statcan/reference). It keeps
    the project's identifying User-Agent and the `http2=True` default that
    StatCan's network path requires (see this module's docstring).
    """
    return BreakerClient(
        timeout=timeout,
        http2=http2,
        follow_redirects=follow_redirects,
        verify=verify,
        headers={**_DEFAULT_HEADERS, **(headers or {})},
        event_hooks=_HOOKS,
    )


# StatCan hosts whose load balancers pin each connection to one backend.
# Probed 2026-09-27 from three GitHub runners and locally: on a reused
# connection geo.statcan.gc.ca answered 500 ten times in a row on one runner
# and 200 ten times on the others, and www12's census REST API answered twice
# and then timed out for the rest of the connection. With a new connection per
# request, failures were independent (geo: 6 of 10 succeeded), so a retry can
# reach a healthy backend instead of repeating the broken one.
_FRESH_CONNECTION_HOSTS = frozenset({"geo.statcan.gc.ca", "www12.statcan.gc.ca"})

# www150 (WDS, SDMX, CIMT) keeps its connection on the main helpers below and
# opens a fresh one only for a retry, so a retry still reaches another backend.
# Measured 2026-11-09 from the hosted container (Azure Canada Central), 20
# sequential getCodeSets GETs each way: a new connection per request took a
# median 109 ms (p90 124 ms), a reused one 20 ms (p90 38 ms), every answer a
# 200 with the same 314,809-byte body. Sources with their own client
# (send_with_retry, request_headers) still close every www150 connection,
# since they cannot switch to a fresh client for a retry.
_FRESH_ON_RETRY_HOSTS = frozenset({"www150.statcan.gc.ca"})

# The attempt number of the main helpers' current try (tenacity's `before`
# hook sets it), so a retry knows to leave the shared connection pool.
_attempt: ContextVar[int] = ContextVar("maplestats_attempt", default=1)


def _note_attempt(state: RetryCallState) -> None:
    _attempt.set(state.attempt_number)


def _is_fresh_retry(url: str) -> bool:
    return _attempt.get() > 1 and httpx.URL(url).host in _FRESH_ON_RETRY_HOSTS


def _request_headers(
    url: str, headers: dict[str, str] | None, *, reuse: bool = False
) -> dict[str, str]:
    """Identify this client while preserving source-specific overrides.

    Montreal's CKAN edge returns 403 to requests with no User-Agent but
    accepts the same request once the client identifies itself. Keeping this
    in shared HTTP plumbing fixes that portal without changing StatCan's
    required HTTP/2 transport or repeating the header in every source client.
    StatCan hosts also get `Connection: close` (see _FRESH_CONNECTION_HOSTS),
    except a first try to www150 from the main helpers (`reuse=True`, see
    _FRESH_ON_RETRY_HOSTS).
    """
    host = httpx.URL(url).host
    close = host in _FRESH_CONNECTION_HOSTS or (
        host in _FRESH_ON_RETRY_HOSTS and not (reuse and _attempt.get() == 1)
    )
    fresh = {"Connection": "close"} if close else {}
    return {**_DEFAULT_HEADERS, **fresh, **(headers or {})}


@asynccontextmanager
async def _client_for(url: str) -> AsyncIterator[httpx.AsyncClient]:
    """The shared client, or a one-off client for a retry to www150.

    `Connection: close` alone would not do for a retry: the request would
    still go out on the pooled connection that just failed.
    """
    if _is_fresh_retry(url):
        async with BreakerClient(timeout=30.0, http2=True, event_hooks=_HOOKS) as fresh:
            yield fresh
    else:
        yield _client


# Public names for sources that keep their own client and retry policy (HEAD,
# range reads, streamed downloads) but should send the same headers and honour
# the same Retry-After as the main HTTP path.
def request_headers(url: str, headers: dict[str, str] | None) -> dict[str, str]:
    return _request_headers(url, headers)


def is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in _RETRYABLE_STATUSES
    # TimeoutException covers connect/read/write/pool timeouts; NetworkError
    # covers connect/read/write/close failures; RemoteProtocolError is a
    # server dropping the connection mid-response -- all transient on a
    # flaky government server, unlike a malformed request.
    return isinstance(exc, (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError))


# The title of a challenge page that does not say "Just a moment": StatCan's own, served by
# www150 from 2026-11-17 (measured the same day: HTTP 403, `Cf-Mitigated: challenge`, a
# 21,545-byte page titled "Vérification de sécurité / Security Check", no "Just a moment").
# Matched in the title only, so a page that merely mentions a security check is not one.
_CHALLENGE_TITLE = re.compile(
    rb"<title[^>]*>[^<]{0,120}?(?:Security Check|V(?:\xc3\xa9|&eacute;|e)rification de "
    rb"s(?:\xc3\xa9|&eacute;|e)curit(?:\xc3\xa9|&eacute;|e))",
    re.IGNORECASE,
)


def is_cloudflare_challenge(response: httpx.Response) -> bool:
    """True when Cloudflare answered with its managed bot challenge.

    Confirmed live 2026-10-02 for www12.statcan.gc.ca: HTTP 403 with
    `Server: cloudflare`, `Cf-Mitigated: challenge` and a "Just a moment..."
    interstitial for every path, and on 2026-11-17 for www150.statcan.gc.ca,
    whose page carries StatCan's own title ("Security Check"). The challenge needs
    a browser to solve; this project does not try to defeat it (no spoofed
    headers, no automation), it only recognises it so a caller gets a clear
    "unavailable" error instead of a misleading 403 or "not found". Without the
    header the page's text decides: "Just a moment" or a Security Check title.
    """
    if response.status_code not in (403, 429, 503):
        return False
    if response.headers.get("cf-mitigated", "").lower() == "challenge":
        return True
    if response.status_code != 403:
        return False
    start = response.content[:4096]
    return b"Just a moment" in start or _CHALLENGE_TITLE.search(start) is not None


# Hosts whose AWS load balancer has turned whole networks away. Confirmed live 2026-12-31:
# www.cihi.ca answered 403 (`Server: awselb/2.0`, a 118-byte page) on every path,
# robots.txt included, to this project's User-Agent from a GitHub runner and a home
# connection, while the hosted server still got its files.
_LOAD_BALANCER_REFUSERS = frozenset({"www.cihi.ca"})


def _raise_if_load_balancer_refusal(response: httpx.Response) -> None:
    host = response.request.url.host
    if (
        response.status_code != 403
        or host not in _LOAD_BALANCER_REFUSERS
        or not response.headers.get("server", "").startswith("awselb")
    ):
        return
    error = call_error(
        PublisherBlock,
        f"{host} refused this server's request (HTTP 403 from its load balancer), so this "
        "source is unavailable from here. MapleStats does not try to get around the refusal. "
        "Fix: do not retry now; open the page in a web browser, or try again another day.",
        f"{host} a refusé la requête de ce serveur (HTTP 403 de son répartiteur de charge) ; "
        "cette source est donc indisponible d'ici. MapleStats n'essaie pas de contourner ce "
        "refus. Solution : ne réessayez pas maintenant ; ouvrez la page dans un navigateur ou "
        "réessayez un autre jour.",
    )
    error.host = host
    raise error


def raise_if_cloudflare_challenge(response: httpx.Response) -> None:
    """Raise for a Cloudflare challenge, or a load balancer's refusal of this server."""
    _raise_if_load_balancer_refusal(response)
    if is_cloudflare_challenge(response):
        host = response.request.url.host
        # BreakerClient counted the challenges that carry Cf-Mitigated already.
        if response.headers.get("cf-mitigated", "").lower() != "challenge":
            BREAKER.record_failure(
                breaker_key(host, response.request.url.path),
                "cloudflare",
            )
        path_health.record_challenge(host, response.request.url.path)
        # The publisher's own context and the closest route still open, when known.
        note = challenge_notes.note_for(host, response.request.url.path)
        note_en = f" {note[0]}" if note else ""
        note_fr = f" {note[1]}" if note else ""
        error = call_error(
            CloudflareChallenge,
            f"{host} is behind a Cloudflare bot challenge (HTTP {response.status_code}, "
            "Cf-Mitigated: challenge) that automated clients cannot pass, so this "
            "service is unavailable from MapleStats until its publisher lifts it. MapleStats "
            f"does not try to bypass it.{note_en}{challenge_fix(host, False)}",
            f"{host} est protégé par un défi anti-robot Cloudflare (HTTP {response.status_code}, "
            "Cf-Mitigated : challenge) que les clients automatisés ne peuvent pas franchir ; ce "
            "service est donc indisponible depuis MapleStats tant que son éditeur ne le "
            f"lève pas. MapleStats n'essaie pas de le contourner.{note_fr}"
            f"{challenge_fix(host, True)}",
        )
        error.host = host
        raise error


class NotJsonResponse(httpx.DecodingError):
    """A 2xx answer whose body is not JSON; keeps the start of the body for the error."""

    def __init__(self, message: str, body: str) -> None:
        super().__init__(message)
        self.body_start = body[:2000]


def decode_json(response: httpx.Response, url: str = "") -> Any:
    try:
        return response.json()
    except ValueError as exc:
        raise NotJsonResponse(
            f"Response from {url or response.url} was not valid JSON", response.text
        ) from exc


_RETRY_AFTER_CAP_SECONDS = 30.0
_backoff = wait_exponential(multiplier=1, min=1, max=10)


def retry_after_seconds(header: str, now: datetime | None = None) -> float | None:
    """Seconds a Retry-After header asks for, in either form RFC 9110 allows.

    A whole number of seconds, or an HTTP date (`Wed, 21 Oct 2015 07:28:00
    GMT`), read as the time until that date (0 when it has passed). None
    when the header is absent or unreadable.
    """
    header = header.strip()
    if not header:
        return None
    if header.isascii() and header.isdigit():
        return float(header)
    try:
        when = parsedate_to_datetime(header)
    except (TypeError, ValueError, IndexError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - (now or datetime.now(UTC))).total_seconds())


def _wait_honouring_retry_after(state: RetryCallState) -> float:
    """Exponential backoff, or the server's Retry-After (capped) when it sent one."""
    wait = _backoff(state)
    exc = state.outcome.exception() if state.outcome else None
    if isinstance(exc, httpx.HTTPStatusError):
        asked = retry_after_seconds(exc.response.headers.get("retry-after", ""))
        if asked is not None:
            return max(wait, min(asked, _RETRY_AFTER_CAP_SECONDS))
    return wait


wait_honouring_retry_after = _wait_honouring_retry_after


async def _array_items(response: httpx.Response, add: Callable[[Any], None], url: str) -> None:
    """Parse a top-level JSON array chunk by chunk, handing each element to `add`."""
    decoder = json.JSONDecoder()
    text = codecs.getincrementaldecoder("utf-8-sig")()
    buffer = ""
    opened = False
    async for chunk in response.aiter_bytes():
        buffer += text.decode(chunk)
        at = 0
        while True:
            while at < len(buffer) and buffer[at] in " \t\r\n,":
                at += 1
            if at == len(buffer):
                break
            if not opened:
                if buffer[at] != "[":
                    raise NotJsonResponse(f"Response from {url} was not a JSON array", buffer)
                opened = True
                at += 1
                continue
            if buffer[at] == "]":
                return
            try:
                item, end = decoder.raw_decode(buffer, at)
            except ValueError:
                break
            # A number cut by the chunk boundary parses too: wait for what follows.
            if end == len(buffer):
                break
            add(item)
            at = end
        buffer = buffer[at:]
    raise NotJsonResponse(f"Response from {url} was not a complete JSON array", buffer)


@counted_once
@retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(3),
    wait=_wait_honouring_retry_after,
    before=_note_attempt,
    reraise=True,
)
async def api_get_array[S](
    url: str,
    *,
    start: Callable[[], S],
    add: Callable[[S, Any], None],
    params: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> S:
    """`api_get` for a JSON array too large to hold: each element goes to `add` as it arrives.

    `start` makes the state `add` fills, anew on each retry, and that state is returned.
    A body that is not an array raises NotJsonResponse.
    """
    async with (
        _client_for(url) as client,
        client.stream(
            "GET",
            url,
            params=params,
            headers=_request_headers(url, None, reuse=True),
            timeout=timeout,
        ) as live,
    ):
        if live.status_code >= 300:
            body = bytearray()
            async for chunk in live.aiter_bytes():
                body.extend(chunk)
                if len(body) >= _ERROR_BODY_MAX_BYTES:
                    break
            answer = _copy_answer(live, bytes(body[:_ERROR_BODY_MAX_BYTES]))
            raise_if_cloudflare_challenge(answer)
            answer.raise_for_status()
        state = start()
        await _array_items(live, lambda item: add(state, item), url)
        return state


@counted_once
@retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(3),
    wait=_wait_honouring_retry_after,
    before=_note_attempt,
    reraise=True,
)
async def api_get(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> Any:
    async with _client_for(url) as client:
        response = await client.get(
            url,
            params=params,
            headers=_request_headers(url, headers, reuse=True),
            timeout=timeout,
        )
    raise_if_cloudflare_challenge(response)
    response.raise_for_status()
    return decode_json(response, url=url)


_PASSTHROUGH_STATUSES = frozenset({406, 409})
# An error answer is only inspected (its status and headers, a Cloudflare page), so
# a server that streams a huge one costs at most this much memory (the same bound as
# shared/file_download.py).
_ERROR_BODY_MAX_BYTES = 64 * 1024


def _copy_answer(response: httpx.Response, body: bytes) -> httpx.Response:
    """The same answer holding `body`: status, headers and request kept, and the
    encoding headers dropped because aiter_bytes() already decoded what was read.

    The headers are copied as the raw bytes received: httpx decodes a value as
    Latin-1 but encodes a str value as ASCII, so copying the decoded text raised
    UnicodeEncodeError on an accented header value (DFO's 'é', 2026-11-19)."""
    headers = [
        (name, value)
        for name, value in response.headers.raw
        if name.lower() not in (b"content-encoding", b"content-length", b"transfer-encoding")
    ]
    return httpx.Response(
        response.status_code, headers=headers, content=body, request=response.request
    )


def _too_large(url: str, max_bytes: int, declared: int | None) -> TooLarge:
    seen = (
        f"declares {declared:,} bytes"
        if declared is not None
        else f"is larger than {max_bytes:,} bytes (stopped reading at the cap)"
    )
    seen_fr = (
        f"annonce {fr_number(declared)} octets"
        if declared is not None
        else f"dépasse {fr_number(max_bytes)} octets (lecture arrêtée à la limite)"
    )
    return call_error(
        TooLarge,
        f"{url} {seen}; this reader stops at {max_bytes:,}. Download it from the publisher "
        "instead.",
        f"{url} {seen_fr} ; ce lecteur s'arrête à {fr_number(max_bytes)}. Téléchargez-le "
        "plutôt depuis le site de l'éditeur.",
    )


async def stream_capped(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
    max_bytes: int,
) -> httpx.Response:
    """GET `url` on `client` and return the whole answer, reading at most `max_bytes` of it.

    `client.get()` reads the whole body before a caller can look at its size. Here a
    declared Content-Length above the cap is refused without reading the body, and a
    body that outgrows the cap without declaring a length is aborted mid-stream;
    either raises TooLarge (an UpstreamError). An error status (4xx, 5xx) or a
    redirect keeps at most 64 KB of its body, enough for the callers that read its
    status, its Location header or a Cloudflare page. A success comes back as an
    ordinary httpx.Response, so callers use `.content`, `.text` and `.headers` as
    they would after `client.get()`.
    """
    async with client.stream("GET", url, params=params, headers=headers, timeout=timeout) as live:
        if live.status_code >= 300:
            body = bytearray()
            async for chunk in live.aiter_bytes():
                body.extend(chunk)
                if len(body) >= _ERROR_BODY_MAX_BYTES:
                    break
            return _copy_answer(live, bytes(body[:_ERROR_BODY_MAX_BYTES]))
        declared = live.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > max_bytes:
            raise _too_large(url, max_bytes, int(declared))
        body = bytearray()
        async for chunk in live.aiter_bytes():
            body.extend(chunk)
            if len(body) > max_bytes:
                raise _too_large(url, max_bytes, None)
        return _copy_answer(live, bytes(body))


@counted_once
@retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(3),
    wait=_wait_honouring_retry_after,
    before=_note_attempt,
    reraise=True,
)
async def get_raw(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
    max_bytes: int | None = None,
) -> httpx.Response:
    """GET without JSON-decoding — for non-JSON responses (e.g. SDMX-ML/XML).

    Statuses in _PASSTHROUGH_STATUSES (406, 409) are returned as-is,
    unraised — callers need to inspect these themselves (StatCan uses
    409 for its daily lock window and 406 for a rejected parameter
    combination, neither a generic failure). Every other non-2xx status
    still raises via raise_for_status(), so the retry decorator's
    is_retryable check still fires for genuinely transient statuses
    (429/500/502/503/504).

    The whole body is read into memory. A caller that knows the largest file it
    accepts passes `max_bytes`: a longer body raises TooLarge before it is held
    (see `stream_capped`), instead of after, as a check on `len(response.content)`
    would. Without it the read is unbounded, as it always was.
    """
    async with _client_for(url) as client:
        if max_bytes is None:
            response = await client.get(
                url,
                params=params,
                headers=_request_headers(url, headers, reuse=True),
                timeout=timeout,
            )
        else:
            response = await stream_capped(
                client,
                url,
                params=params,
                headers=_request_headers(url, headers, reuse=True),
                timeout=timeout,
                max_bytes=max_bytes,
            )
    if response.status_code in _PASSTHROUGH_STATUSES:
        return response
    raise_if_cloudflare_challenge(response)
    response.raise_for_status()
    return response


@counted_once
@retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(3),
    wait=_wait_honouring_retry_after,
    before=_note_attempt,
    reraise=True,
)
async def post_form_raw(
    url: str,
    *,
    data: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> httpx.Response:
    """POST form-encoded data without JSON-decoding the response.

    For an endpoint whose response is a non-JSON file download (e.g. a
    CSV export) rather than a JSON API result — `api_post` always
    JSON-decodes and always sends a JSON body, neither of which fits.
    """
    async with _client_for(url) as client:
        response = await client.post(
            url,
            data=data,
            headers=_request_headers(url, headers, reuse=True),
            timeout=timeout,
        )
    raise_if_cloudflare_challenge(response)
    response.raise_for_status()
    return response


@counted_once
@retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(3),
    wait=_wait_honouring_retry_after,
    before=_note_attempt,
    reraise=True,
)
async def api_post(
    url: str,
    *,
    json_body: Any,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> Any:
    async with _client_for(url) as client:
        response = await client.post(
            url,
            json=json_body,
            headers=_request_headers(url, headers, reuse=True),
            timeout=timeout,
        )
    raise_if_cloudflare_challenge(response)
    response.raise_for_status()
    return decode_json(response, url=url)


@counted_once
@retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(3),
    wait=_wait_honouring_retry_after,
    reraise=True,
)
async def send_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> httpx.Response:
    """Send one request on a module-owned client (see `new_client`) with the
    shared retry rules, request headers and Cloudflare-challenge check.

    For sources that must keep their own client (HEAD with redirects, cookie
    jars) but should not lose what `api_get` gives every other source:
    retries on 429/5xx and transient network errors with backoff that honours
    a Retry-After header, and `Connection: close` on StatCan hosts. Any other
    status (404 included) is returned for the caller to interpret; only the
    retryable ones raise, once the attempts are used up.
    """
    response = await client.request(
        method, url, headers=_request_headers(url, headers), timeout=timeout
    )
    raise_if_cloudflare_challenge(response)
    if response.status_code in _RETRYABLE_STATUSES:
        response.raise_for_status()
    return response
