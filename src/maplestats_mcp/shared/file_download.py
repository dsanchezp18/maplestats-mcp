"""Stream a published data file with a hard size cap, a host allow-list and pacing.

`shared/http.py::get_raw` reads the whole response into memory before any
caller can look at its size, and its client does not follow redirects. A
generic file reader needs the opposite on both counts, so this module uses a
module-owned client (`new_client`) and streams:

- the URL and every redirect target must be https and on the caller's
  allow-list of hosts (federal download links answer 302 to a signed Azure
  blob URL, Montreal's to a Google Cloud Storage object, confirmed live
  2026-10-02), so a record that points at, or redirects to, an unexpected
  host is refused before any byte is requested from it;
- a declared Content-Length above the cap is refused without reading the
  body, and a body that grows past the cap without declaring a length is
  aborted mid-stream;
- each hop waits for the token bucket the caller chooses for that host;
- the bytes are cached for a few hours inside a total byte budget (a plain
  TTL cache of 40 MB files would let a few calls hold gigabytes);
- a caller that only needs a summary of a file too large to hold (a station
  list from a growing hourly CSV) passes a `Sink`, which receives the body
  chunk by chunk instead of having it buffered.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from urllib.parse import urljoin, urlparse

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt

from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    TooLarge,
    UpstreamError,
    UpstreamUnavailable,
)
from maplestats_mcp.shared.fr_typography import call_error
from maplestats_mcp.shared.http import (
    counted_once,
    is_recording,
    is_retryable,
    new_client,
    raise_if_cloudflare_challenge,
    wait_honouring_retry_after,
)
from maplestats_mcp.shared.i18n import fr_number
from maplestats_mcp.shared.rate_limiter import TokenBucket

MAX_REDIRECTS = 4
CACHE_BUDGET_BYTES = 96 * 1024 * 1024
# An error answer is only inspected (the status, a Cloudflare challenge page), so
# a server that streams a huge error body costs at most this much memory.
ERROR_BODY_MAX_BYTES = 64 * 1024
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})

_client = new_client(timeout=60.0, follow_redirects=False)


@dataclass
class Downloaded:
    body: bytes
    final_url: str
    content_type: str
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(UTC))


HostCheck = Callable[[str], bool]
LimiterFor = Callable[[str], TokenBucket]


class Sink(Protocol):
    """Receives a streamed body. start() runs before each attempt's first chunk,
    so a retried download must reset whatever feed() accumulated."""

    def start(self) -> None: ...

    def feed(self, chunk: bytes) -> None: ...


async def _read_error_answer(response: httpx.Response) -> httpx.Response:
    """The same answer with at most ERROR_BODY_MAX_BYTES of its body read.

    `response.aread()` would pull a whole error page into memory. The copy keeps
    the status, headers and request (raise_for_status and the Cloudflare check
    read those and the start of the body) and drops the encoding headers, since
    aiter_bytes() already decoded what was read. The headers are copied as the raw
    bytes received: httpx encodes a str value as ASCII, so an accented header value
    raised UnicodeEncodeError in place of the 404 or 503 (as in http._copy_answer).
    """
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body.extend(chunk)
        if len(body) >= ERROR_BODY_MAX_BYTES:
            break
    headers = [
        (name, value)
        for name, value in response.headers.raw
        if name.lower() not in (b"content-encoding", b"content-length", b"transfer-encoding")
    ]
    return httpx.Response(
        response.status_code,
        headers=headers,
        content=bytes(body[:ERROR_BODY_MAX_BYTES]),
        request=response.request,
    )


def _refuse(url: str, context: str) -> InvalidInput:
    host = urlparse(url).hostname or url
    return call_error(
        InvalidInput,
        f"{context}: {host} is not on this portal's list of data hosts, so the file is not "
        f"downloaded. Open {url} in a browser to get it.",
        f"{context} : {host} ne figure pas dans la liste des hôtes de données de ce portail ; "
        f"le fichier n'est donc pas téléchargé. Ouvrez {url} dans un navigateur pour l'obtenir.",
    )


def _https_host(url: str) -> str | None:
    try:
        parsed = urlparse(url)
        if parsed.scheme == "https" and parsed.username is None and parsed.port in (None, 443):
            return parsed.hostname
    except ValueError:
        pass
    return None


def check_url(url: str, allow_host: HostCheck, context: str) -> None:
    """Standard HTTPS and an allowed host, or InvalidInput before any request."""
    host = _https_host(url)
    if host is None:
        raise call_error(
            InvalidInput,
            f"{context}: file links must use HTTPS on port 443 without credentials.",
            f"{context} : les liens doivent utiliser HTTPS sur le port 443 sans identifiants.",
        )
    if not allow_host(host):
        raise _refuse(url, context)


class RedirectRefused(UpstreamError):
    """A redirect hop left the allowed hosts or https; a module may map it (nrcan_minerals
    turns the portal's 302-to-error-page into NotFound) without catching every upstream fault."""


def check_redirect(origin: str, target: str, allow_host: HostCheck, context: str) -> None:
    """The same rule as check_url for a redirect hop, raised as RedirectRefused (an UpstreamError).

    The caller chose `origin`; the publisher chose `target`. A hop to a host this
    reader does not follow (a new CDN, an error page on another domain) is the
    upstream's doing, so it must not read as invalid input, which would send an
    MCP client off to change its arguments.
    """
    host = _https_host(target)
    if host is None or not allow_host(host):
        host = host or "an invalid HTTPS target"
        raise call_error(
            RedirectRefused,
            f"{context}: {origin} redirected to {host}, which this reader does not follow "
            f"(only https links on the portal's data hosts). Open {target} in a browser.",
            f"{context} : {origin} a redirigé vers {host}, que ce lecteur ne suit pas "
            f"(seuls les liens https vers les hôtes de données du portail). "
            f"Ouvrez {target} dans un navigateur.",
        )


@counted_once
@retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(3),
    wait=wait_honouring_retry_after,
    reraise=True,
)
async def _fetch_chain(
    url: str,
    *,
    allow_host: HostCheck,
    limiter_for: LimiterFor,
    max_bytes: int,
    timeout: float,
    context: str,
    sink: Sink | None = None,
) -> Downloaded:
    # The first URL is the caller's (InvalidInput if refused); every hop after it
    # is the publisher's (UpstreamError if refused).
    check_url(url, allow_host, context)
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        await limiter_for(urlparse(current).hostname or "").acquire()
        async with _client.stream("GET", current, timeout=timeout) as response:
            status = response.status_code
            if status in _REDIRECT_STATUSES:
                location = response.headers.get("location")
                if not location:
                    raise call_error(
                        UpstreamError,
                        f"{context}: {current} redirected without a location.",
                        f"{context} : {current} a redirigé sans indiquer d'adresse.",
                    )
                try:
                    target = urljoin(str(response.url), location)
                except ValueError:
                    target = location
                check_redirect(url, target, allow_host, context)
                current = target
                continue
            if status >= 400:
                answer = await _read_error_answer(response)
                raise_if_cloudflare_challenge(answer)
                answer.raise_for_status()
            if status != 200 or "content-range" in response.headers:
                raise call_error(
                    UpstreamError,
                    f"{context}: expected a complete file response, received HTTP {status}.",
                    f"{context} : réponse de fichier complet attendue, HTTP {status} reçu.",
                )
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > max_bytes:
                raise call_error(
                    TooLarge,
                    f"{context}: {current} is {int(declared):,} bytes; this reader stops at "
                    f"{max_bytes:,}. Download it from the portal instead.",
                    f"{context} : {current} fait {fr_number(int(declared))} octets ; ce lecteur "
                    f"s'arrête à {fr_number(max_bytes)}. Téléchargez-le plutôt depuis le portail.",
                )
            chunks: list[bytes] = []
            total = 0
            if sink is not None:
                sink.start()
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise call_error(
                        TooLarge,
                        f"{context}: {current} is larger than {max_bytes:,} bytes (stopped "
                        "reading at the cap). Download it from the portal instead.",
                        f"{context} : {current} dépasse {fr_number(max_bytes)} octets (lecture "
                        "arrêtée à la limite). Téléchargez-le plutôt depuis le portail.",
                    )
                if sink is None:
                    chunks.append(chunk)
                else:
                    sink.feed(chunk)
            # Content-Length describes the wire bytes for an encoded response.
            encoding = response.headers.get("content-encoding", "").strip().lower()
            if encoding in ("", "identity") and declared.isdigit() and total != int(declared):
                raise call_error(
                    UpstreamError,
                    f"{context}: incomplete file download (received {total} of {declared} bytes).",
                    f"{context} : téléchargement incomplet ({total} octets sur {declared}).",
                )
            return Downloaded(
                body=b"".join(chunks),
                final_url=str(response.url),
                content_type=response.headers.get("content-type", ""),
            )
    raise call_error(
        UpstreamError,
        f"{context}: {url} redirected more than {MAX_REDIRECTS} times.",
        f"{context} : {url} a redirigé plus de {MAX_REDIRECTS} fois.",
    )


async def download(
    url: str,
    *,
    allow_host: HostCheck,
    limiter_for: LimiterFor,
    max_bytes: int,
    context: str,
    timeout: float = 120.0,
    sink: Sink | None = None,
) -> Downloaded:
    """GET `url` into memory under the cap, mapping failures to typed errors.

    With a `sink`, the body goes to it chunk by chunk and the returned body is empty.
    """
    check_url(url, allow_host, context)
    try:
        return await _fetch_chain(
            url,
            allow_host=allow_host,
            limiter_for=limiter_for,
            max_bytes=max_bytes,
            timeout=timeout,
            context=context,
            sink=sink,
        )
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status in (404, 410):
            raise call_error(
                NotFound,
                f"{context}: {url} answered HTTP {status}: no file there.",
                f"{context} : {url} a répondu HTTP {status} : aucun fichier à cette adresse.",
            ) from exc
        if status == 429:
            raise call_error(
                UpstreamUnavailable,
                f"{context}: {url} answered HTTP 429 (too many requests). Try again later.",
                f"{context} : {url} a répondu HTTP 429 (trop de requêtes). Réessayez plus tard.",
            ) from exc
        raise call_error(
            UpstreamError,
            f"{context}: {url} returned HTTP {status}.",
            f"{context} : {url} a renvoyé HTTP {status}.",
        ) from exc
    except httpx.ProxyError as exc:
        raise call_error(
            UpstreamUnavailable,
            f"{context}: the outbound proxy refused or failed to connect to the file host.",
            f"{context} : le proxy sortant a refusé ou n'a pas pu joindre l'hôte du fichier.",
        ) from exc
    except httpx.TimeoutException as exc:
        raise call_error(
            UpstreamUnavailable,
            f"{context}: {url} did not respond in time ({type(exc).__name__}).",
            f"{context} : {url} n'a pas répondu à temps ({type(exc).__name__}).",
        ) from exc
    except httpx.HTTPError as exc:
        raise call_error(
            UpstreamUnavailable,
            f"{context}: the file transfer did not complete ({type(exc).__name__}).",
            f"{context} : le transfert du fichier n'a pas abouti ({type(exc).__name__}).",
        ) from exc


class _ByteCache:
    """Downloaded bodies, evicted oldest-first once the byte budget is exceeded."""

    def __init__(self, budget: int) -> None:
        self._budget = budget
        self._items: OrderedDict[str, tuple[float, Downloaded]] = OrderedDict()
        # key -> (lock, number of callers holding or waiting on it). An entry
        # is dropped when its last user leaves, so one-off keys (every
        # distinct URL ever downloaded) do not accumulate for the life of
        # the process.
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    def clear(self) -> None:
        self._items.clear()
        self._locks.clear()

    def get(self, key: str) -> Downloaded | None:
        entry = self._items.get(key)
        if entry is None:
            return None
        if entry[0] < time.monotonic():
            del self._items[key]
            return None
        self._items.move_to_end(key)
        return entry[1]

    def put(self, key: str, ttl: float, value: Downloaded) -> None:
        if len(value.body) > self._budget:
            return
        self._items[key] = (time.monotonic() + ttl, value)
        self._items.move_to_end(key)
        while sum(len(v.body) for _, v in self._items.values()) > self._budget:
            self._items.popitem(last=False)

    def pop(self, key: str) -> None:
        self._items.pop(key, None)

    def lock(self, key: str) -> asyncio.Lock:
        """The lock for `key`; every call must be paired with release_lock()."""
        lock, users = self._locks.get(key, (asyncio.Lock(), 0))
        self._locks[key] = (lock, users + 1)
        return lock

    def release_lock(self, key: str) -> None:
        entry = self._locks.get(key)
        if entry is None:  # clear() ran while this caller held the lock
            return
        lock, users = entry
        if users <= 1:
            del self._locks[key]
        else:
            self._locks[key] = (lock, users - 1)

    def lock_count(self) -> int:
        return len(self._locks)


_CACHE = _ByteCache(CACHE_BUDGET_BYTES)


def clear_cache() -> None:
    _CACHE.clear()


def forget(key: str) -> None:
    """Drop one stored file, for a reader that finds the shared copy is not what the
    URL should serve (another module stored it without that reader's check)."""
    _CACHE.pop(key)


def cache_key(url: str) -> str:
    """The cache key for a downloaded file: the URL alone, so every module reading
    the same file (ckan_read_resource and ab_opendata both read open.alberta.ca)
    shares one copy in the byte budget."""
    return f"file:{url}"


async def cached_download(
    key: str, ttl: float, fetch: Callable[[], Awaitable[Downloaded]]
) -> tuple[Downloaded, bool]:
    """(download, was_cached). Concurrent calls for one key share a single fetch."""
    if is_recording():
        # reproduce_code records upstream requests; a cache hit would hide them.
        return await fetch(), False
    hit = _CACHE.get(key)
    if hit is not None:
        return hit, True
    lock = _CACHE.lock(key)
    try:
        async with lock:
            hit = _CACHE.get(key)
            if hit is not None:
                return hit, True
            value = await fetch()
            _CACHE.put(key, ttl, value)
            return value, False
    finally:
        _CACHE.release_lock(key)
