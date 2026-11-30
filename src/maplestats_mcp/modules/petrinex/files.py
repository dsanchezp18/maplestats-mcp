"""Getting Petrinex's files: is a month there, a validated whole download, the nested zip.

The API (see constants.py for what was confirmed live 2026-11-29) answers every file with
HTTP 200, chunked, no Content-Length, and ignores Range; HEAD is refused (405). So a file is
read whole from the start, one request to the host at a time (host_lock), through
shared/file_download.py (https and the Petrinex host only,
a declared size over the shared 40 MB cap refused unread, a body that outgrows it cut off
mid-stream, the bytes cached inside the shared 96 MB budget), and what is inside is opened
here: a zip holding a `.csv.zip` holding a `.CSV`, inflated as a stream under a byte ceiling.

Every body is validated inside the cached fetch: a web page, a JSON error or an empty answer
served with HTTP 200, a truncated zip, or a file whose header lacks the columns this module
reads raises a typed upstream error and is never cached.
"""

from __future__ import annotations

import asyncio
import csv
import io
import weakref
import zipfile
import zlib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from urllib.parse import quote

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from maplestats_mcp.modules.petrinex import constants
from maplestats_mcp.shared import file_download
from maplestats_mcp.shared.errors import TooLarge, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import run_parse
from maplestats_mcp.shared.fr_typography import call_error
from maplestats_mcp.shared.http import (
    counted_once,
    is_retryable,
    new_client,
    raise_if_cloudflare_challenge,
)
from maplestats_mcp.shared.i18n import fr_number
from maplestats_mcp.shared.rate_limiter import TokenBucket, get_limiter

_LIMITER: TokenBucket = get_limiter(
    constants.SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
# A module-owned client only for the existence probe, which reads a status and the first
# bytes and leaves; whole downloads go through shared/file_download.py's own client.
_client = new_client(timeout=30.0, follow_redirects=False)

# The limiter paces when a request starts (one every two seconds), but a download lasts far
# longer than that, so without this lock two calls in flight (two tool calls, or the two
# provinces read for different callers) would hold two large downloads on the host at once.
# One lock per event loop: an asyncio.Lock binds to the loop that first has to wait on it, and
# a lock shared by the separate loops of the test suite would fail there.
_HOST_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)

# An error answer is only inspected (its status and a Cloudflare page), so a host that
# streams a huge one costs at most this much memory.
_ERROR_BODY_BYTES = 64 * 1024


class CorruptDownload(UpstreamError):
    """A Petrinex zip that failed while it was read: a bad CRC, a broken deflate stream or a
    cut-off archive. The scan header check can pass on a file damaged further in, so a scan
    that raises this must `forget()` the file, or the cache would serve it again for two hours.
    """


def cache_key(url: str) -> str:
    """The key `fetch_file` stores a download under."""
    return f"{constants.SOURCE}:{url}"


def forget(url: str) -> None:
    """Drop a file from the cache (one found damaged after it passed the header check)."""
    file_download.forget(cache_key(url))


def host_lock() -> asyncio.Lock:
    """The lock every request to the Petrinex host holds: the host sees one at a time.

    Files are read one after the other, never in parallel and never by range (the host
    ignores Range). A caller waits its turn; the wait is not part of a request's own timeout.
    """
    loop = asyncio.get_running_loop()
    lock = _HOST_LOCKS.get(loop)
    if lock is None:
        lock = _HOST_LOCKS[loop] = asyncio.Lock()
    return lock


def volume_url(jurisdiction: str, month: str) -> str:
    return f"{constants.API_BASE}/{jurisdiction}/Vol/{month}/CSV"


def infra_url(jurisdiction: str, name: str) -> str:
    return f"{constants.API_BASE}/{jurisdiction}/Infra/{quote(name)}/CSV"


def _allow_host(host: str) -> bool:
    return host == constants.HOST


# --- the nested zip -----------------------------------------------------------------------


class _CappedStream(io.RawIOBase):
    """A binary stream that fails once more than `limit` bytes have been read from it."""

    def __init__(self, inner: Any, limit: int, context: str) -> None:
        self._inner = inner
        self._limit = limit
        self._context = context
        self._seen = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        data = self._inner.read(len(buffer))
        self._seen += len(data)
        if self._seen > self._limit:
            raise call_error(
                TooLarge,
                f"{self._context}: the file inflates past {self._limit:,} bytes, so it is not "
                "read (a damaged or replaced archive).",
                f"{self._context} : le fichier se décompresse au-delà de "
                f"{fr_number(self._limit)} octets ; il n'est donc pas lu (archive endommagée "
                "ou remplacée).",
            )
        buffer[: len(data)] = data
        return len(data)


def _single_member(archive: zipfile.ZipFile, suffix: str, context: str) -> zipfile.ZipInfo:
    """The one member whose name ends with `suffix` (case-insensitive), or UpstreamError."""
    found = [i for i in archive.infolist() if i.filename.lower().endswith(suffix)]
    if len(found) != 1:
        names = [i.filename for i in archive.infolist()][:5]
        raise call_error(
            UpstreamError,
            f"{context}: expected one {suffix} member in the archive, found {names}; Petrinex "
            "may have changed the file's packaging.",
            f"{context} : un seul membre {suffix} était attendu dans l'archive, trouvé "
            f"{names} ; Petrinex a peut-être modifié l'emballage du fichier.",
        )
    return found[0]


def _inner_zip_bytes(outer: zipfile.ZipFile, info: zipfile.ZipInfo, context: str) -> bytes:
    """The inner zip, read under the file cap (its declared size is not trusted)."""
    limit = constants.FILE_MAX_BYTES
    with outer.open(info) as member:
        data = member.read(limit + 1)
    if len(data) > limit:
        raise call_error(
            TooLarge,
            f"{context}: the inner archive is over {limit:,} bytes, so it is not read.",
            f"{context} : l'archive interne dépasse {fr_number(limit)} octets ; elle n'est donc "
            "pas lue.",
        )
    return data


@contextmanager
def open_csv(body: bytes, context: str) -> Iterator[Iterator[list[str]]]:
    """The rows of a downloaded file as lists of strings, header first.

    Opens download.zip, then the `.csv.zip` inside it, then the `.CSV`, and decodes it as a
    stream (UTF-8, CRLF: neither a BOM nor a stray byte was seen in any file read on
    2026-11-29). A damaged or truncated archive, a member that inflates past the ceiling or
    text that is not UTF-8 raises UpstreamError (TooLarge for the ceiling).
    """
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as outer:
            inner_bytes = _inner_zip_bytes(
                outer, _single_member(outer, ".csv.zip", context), context
            )
        with zipfile.ZipFile(io.BytesIO(inner_bytes)) as inner:
            info = _single_member(inner, ".csv", context)
            with inner.open(info) as raw:
                stream = _CappedStream(raw, constants.MAX_INFLATED_BYTES, context)
                text = io.TextIOWrapper(
                    io.BufferedReader(stream, buffer_size=1024 * 1024),
                    encoding="utf-8-sig",
                    newline="",
                )
                yield csv.reader(text)
    except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise call_error(
            CorruptDownload,
            f"{context}: the download is not a complete Petrinex zip ({type(exc).__name__}: "
            f"{exc}); it may have been cut short, retry.",
            f"{context} : le téléchargement n'est pas un zip Petrinex complet "
            f"({type(exc).__name__} : {exc}) ; il a peut-être été interrompu, réessayez.",
        ) from exc
    except UnicodeDecodeError as exc:
        raise call_error(
            UpstreamError,
            f"{context}: the file is not UTF-8 text ({exc.reason}); Petrinex may have changed "
            "its encoding.",
            f"{context} : le fichier n'est pas du texte UTF-8 ({exc.reason}) ; Petrinex a "
            "peut-être changé d'encodage.",
        ) from exc
    except csv.Error as exc:
        raise call_error(
            UpstreamError,
            f"{context}: the file is not well-formed CSV ({exc}).",
            f"{context} : le fichier n'est pas un CSV bien formé ({exc}).",
        ) from exc


def check_download(body: bytes, context: str, required: Sequence[str]) -> None:
    """Raise UpstreamError unless `body` is a Petrinex file whose header has `required`.

    Reads the header only. An empty body, a web page or a JSON message served with HTTP 200
    is not a zip and fails in `open_csv`; a zip with the wrong layout fails on the columns.
    """
    if not body:
        raise call_error(
            UpstreamError,
            f"{context}: Petrinex answered with an empty file.",
            f"{context} : Petrinex a répondu par un fichier vide.",
        )
    with open_csv(body, context) as rows:
        header = [name.strip() for name in next(rows, [])]
    if not header:
        raise call_error(
            UpstreamError,
            f"{context}: the file has no header row.",
            f"{context} : le fichier n'a pas de ligne d'en-tête.",
        )
    missing = [name for name in required if name not in header]
    if missing:
        raise call_error(
            UpstreamError,
            f"{context}: the file has no column {missing[:4]} (it has {len(header)} columns); "
            "Petrinex may have changed the layout.",
            f"{context} : le fichier n'a pas la colonne {missing[:4]} ({len(header)} colonnes) ; "
            "Petrinex a peut-être modifié la structure.",
        )


async def fetch_file(
    url: str, required: Sequence[str], *, context: str, timeout: float = 120.0
) -> tuple[bytes, bool]:
    """A file's bytes (a validated Petrinex zip) and whether they came from the cache.

    The validation runs inside the cached fetch, so a bad answer is never stored.
    """

    async def fetch() -> file_download.Downloaded:
        async with host_lock():
            downloaded = await file_download.download(
                url,
                allow_host=_allow_host,
                limiter_for=lambda _host: _LIMITER,
                max_bytes=constants.FILE_MAX_BYTES,
                context=context,
                timeout=timeout,
            )
        await run_parse(check_download, downloaded.body, context, tuple(required))
        return downloaded

    downloaded, cached = await file_download.cached_download(
        cache_key(url), constants.FILE_TTL_SECONDS, fetch
    )
    return downloaded.body, cached


# --- does a month exist -------------------------------------------------------------------


@counted_once
@retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    reraise=True,
)
async def _probe_once(url: str) -> bool:
    # The lock is taken inside the retry, so a backoff wait does not hold it.
    async with host_lock():
        await _LIMITER.acquire()
        async with _client.stream("GET", url) as response:
            status = response.status_code
            if status in (404, 410):
                return False
            if status >= 400:
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) >= _ERROR_BODY_BYTES:
                        break
                answer = httpx.Response(status, content=bytes(body), request=response.request)
                raise_if_cloudflare_challenge(answer)
                response.raise_for_status()
            # Only the start of the body is read: a real file begins with the zip signature,
            # and a web page or a JSON message served with HTTP 200 does not.
            first = b""
            async for chunk in response.aiter_bytes():
                first = chunk
                break
            if not first.startswith(b"PK"):
                raise call_error(
                    UpstreamError,
                    f"petrinex: {url} answered HTTP 200 with something that is not a zip "
                    "file (a web page or a message); Petrinex may be down or have changed "
                    "its API.",
                    f"petrinex : {url} a répondu HTTP 200 avec autre chose qu'un fichier zip "
                    "(une page Web ou un message) ; Petrinex est peut-être en panne ou a "
                    "modifié son API.",
                )
            return True


async def month_exists(jurisdiction: str, month: str, *, context: str) -> bool:
    """Whether the volumetric file for `month` exists, from the status and first bytes only.

    Leaves the connection after the first chunk, so the file itself is not downloaded.
    A 404 is "no such month"; a 200 whose body is not a zip is an upstream fault.
    """
    url = volume_url(jurisdiction, month)
    try:
        return await _probe_once(url)
    except httpx.HTTPStatusError as exc:
        raise call_error(
            UpstreamError,
            f"{context}: {url} returned HTTP {exc.response.status_code}.",
            f"{context} : {url} a renvoyé HTTP {exc.response.status_code}.",
        ) from exc
    except httpx.HTTPError as exc:
        raise call_error(
            UpstreamUnavailable,
            f"{context}: {url} did not respond in time ({type(exc).__name__}).",
            f"{context} : {url} n'a pas répondu à temps ({type(exc).__name__}).",
        ) from exc
