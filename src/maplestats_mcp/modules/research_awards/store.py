"""Disk copies of the councils' CSV files, read one 2 MB window at a time and resumed.

NSERC's yearly files are up to 56.6 MB, past the 40 MB file cap, and its server sends about
330 KB/s per connection, so a year takes about 170 s. Reading several ranges at once made
the NSERC and SSHRC hosts refuse connections (2026-11-28), so a file is read one request at
a time, and it is written to disk as it arrives instead of being held:

- `ensure()` gives the complete copy of the file's current version. One one-byte range
  request (`probe`, at most once an hour per file) says which version that is: its size, ETag
  and Last-Modified. A copy of that version already on disk is used as it is.
- Otherwise the file is downloaded to `<name>.csv.part`, where the name carries the URL, the
  Last-Modified time and a digest of the ETag and Last-Modified, so bytes of two versions
  never mix. Each request is `Range: bytes=<length of the part file>-` for the next
  CHUNK_BYTES, with `If-Match: <ETag>` (or `If-Unmodified-Since` when there is no strong
  ETag): both hosts answer 206 to the right ETag and 412 to a wrong one (checked live
  2026-11-29), and a 412, or a 200 to a ranged request, starts the file again from byte 0
  under its new version. A file with neither validator is refused: without one a partial
  could not be told from another version's, so none is kept or resumed.
- Every wait and request is bounded by what is left of the call's deadline. A call that runs
  out keeps its bytes on disk and says how far it got; the next call resumes from the last
  byte. A dropped connection resumes the same way inside the call, a bounded number of times.
- The host's turn is taken per window: one request is in flight per host, whichever call,
  file or server process it belongs to, and calls take turns between windows. One call at a
  time downloads a given file (a per-file lock), since two writers would corrupt its part
  file. Both locks are an asyncio lock (this process) and an operating-system lock on a file
  in the folder (flock, or msvcrt.locking on Windows): every stdio MCP client starts a server
  of its own, and they all share the folder. The operating system frees such a lock when its
  process dies, so none goes stale.
- A complete file is parsed from disk in blocks, off the event loop (files.py), and is the
  source of the project summaries (a byte span of the file), so no later request is made
  for them and a replaced file is noticed by its name.
- The folder is MAPLE_RESEARCH_AWARDS_CACHE_DIR, or `maplestats-mcp/research_awards` in the
  system temp folder (as tc_cadors and on_fir). It is kept under constants.STORE_MAX_BYTES,
  least recently used files first; a download nobody continued for PART_IDLE_SECONDS goes.
  A hosted deployment should point it at a persistent volume, or every restart reads the
  files again.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import math
import os
import re
import sys
import time
import weakref
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import NoReturn
from urllib.parse import unquote, urlsplit

import httpx

from maplestats_mcp import config
from maplestats_mcp.modules.research_awards import constants
from maplestats_mcp.shared.breaker import CircuitOpen, one_call
from maplestats_mcp.shared.capped_io import check_size
from maplestats_mcp.shared.envelope import raise_localized
from maplestats_mcp.shared.errors import NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.http import (
    new_client,
    raise_if_cloudflare_challenge,
    retry_after_seconds,
)
from maplestats_mcp.shared.i18n import fr_number, normalize_lang
from maplestats_mcp.shared.rate_limiter import TokenBucket, get_limiter

_client = new_client(timeout=60.0, follow_redirects=False)
_TRANSIENT_STATUSES = frozenset({429, 500, 502, 503, 504})
_ERROR_BODY_BYTES = 64 * 1024
_CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")
_NO_STAMP = "00000000T000000"
_STAMP = "%Y%m%dT%H%M%S"
_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]+")
# identity: Content-Range counts the bytes of the file, so a compressed answer would put
# every byte span kept for the summaries in the wrong place.
_BASE_HEADERS = {"Accept-Encoding": "identity"}

# url -> (monotonic time its copy was found current, the copy).
_verified: dict[str, tuple[float, Local]] = {}
# One lock per event loop and key. A Lock that has been waited on belongs to its loop, and
# the tests run each case in a loop of their own; a server has one.
_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = (
    weakref.WeakKeyDictionary()
)


class _Replaced(Exception):
    """The file is not the version this read started with: it starts again from byte 0."""


class _Transient(Exception):
    """A request that failed in a way the next one may not (a 5xx, a short answer)."""

    def __init__(self, why: str, pause: float = 0.0) -> None:
        super().__init__(why)
        self.pause = pause


@dataclass(frozen=True)
class Remote:
    """What the host says about a file: its size and the two validators of its version."""

    size: int
    etag: str | None
    modified: str | None

    @property
    def guard(self) -> tuple[str, str] | None:
        """The request header that makes a range fail with 412 once the file has changed."""
        if self.etag and not self.etag.startswith("W/"):
            return "If-Match", self.etag
        if self.modified:
            return "If-Unmodified-Since", self.modified
        return None

    @property
    def digest(self) -> str:
        return hashlib.sha1(f"{self.etag}|{self.modified}".encode()).hexdigest()[:10]

    @property
    def stamp(self) -> str:
        try:
            when = parsedate_to_datetime(self.modified or "")
        except (TypeError, ValueError):
            return _NO_STAMP
        return (when if when.tzinfo else when.replace(tzinfo=UTC)).astimezone(UTC).strftime(_STAMP)


@dataclass(frozen=True)
class Local:
    """A complete file on disk."""

    path: Path
    size: int
    digest: str
    # Last-Modified as an ISO time (UTC), None when the host sent none.
    modified: str | None


def cache_dir() -> Path:
    return config.get_research_awards_cache_dir()


def reset() -> None:
    """Forget what this process verified (tests)."""
    _verified.clear()


# Time -------------------------------------------------------------------------------


def budget_seconds() -> float:
    """Seconds one call may spend reading files, never within 30 s of the tool timeout."""
    room = max(1.0, config.get_tool_timeout_seconds() - constants.LOAD_MARGIN_SECONDS)
    return min(constants.LOAD_MAX_SECONDS, room)


def new_deadline() -> float:
    return time.monotonic() + budget_seconds()


def left(deadline: float) -> float:
    return deadline - time.monotonic()


def _mb(size: int, lang: str = "en") -> str:
    text = f"{size / 1e6:.1f}"
    return text.replace(".", ",") if normalize_lang(lang) == "fr" else text


def out_of_time(url: str, lang: str, done: int | None = None, total: int | None = None) -> NoReturn:
    """UpstreamUnavailable naming the file: the call's time ran out, its bytes are kept."""
    budget = budget_seconds()
    seconds = f"{budget:.0f}"
    # A 56.6 MB file at about 330 KB/s takes 170 s: three calls of 75 s, two such files five.
    if done is None or not total:
        raise_localized(
            UpstreamUnavailable,
            f"The {seconds} s one call may spend reading files ran out before {url} was ready. "
            "The councils' servers are read one request at a time at about 330 KB/s, so a large "
            f"NSERC year (up to 57 MB) takes about 3 calls of {seconds} s from a cold start, two "
            "such years about 5. What was read is kept: repeat the call to continue. Nothing is "
            "returned from part of a file.",
            f"Les {seconds} s accordées à un appel pour lire des fichiers se sont écoulées avant "
            f"que {url} soit prêt. Les serveurs des conseils sont lus une requête à la fois, à "
            f"environ 330 Ko/s : un gros exercice du CRSNG (jusqu'à 57 Mo) demande environ 3 "
            f"appels de {seconds} s à froid, deux exercices environ 5. Ce qui a été lu est "
            "conservé : répétez l'appel pour continuer. Rien n'est renvoyé d'une partie de "
            "fichier.",
            lang,
        )
    more = max(1, math.ceil((total - done) / (constants.TYPICAL_BYTES_PER_SECOND * budget)))
    raise_localized(
        UpstreamUnavailable,
        f"Read {_mb(done)} of {_mb(total)} MB of {url} in the {seconds} s one call may spend "
        "reading files. The councils' servers are read one request at a time at about 330 KB/s, "
        f"so this file needs about {more} more call{'s' if more != 1 else ''} of that length "
        "(a 56.6 MB file takes about 3 from a cold start, two such files about 5). The bytes "
        "are kept on disk: repeat the call and the read resumes from there. Nothing is "
        "returned from part of a file.",
        f"{_mb(done, lang)} sur {_mb(total, lang)} Mo de {url} lus dans les {seconds} s "
        "accordées à un appel pour lire des fichiers. Les serveurs des conseils sont lus une "
        f"requête à la fois, à environ 330 Ko/s : ce fichier demande encore environ {more} "
        f"appel{'s' if more != 1 else ''} de cette durée (un fichier de 56,6 Mo en demande "
        "environ 3 à froid, deux fichiers de cette taille environ 5). Les octets sont "
        "conservés sur disque : répétez l'appel et la lecture reprend là où elle s'est "
        "arrêtée. Rien n'est renvoyé d'une partie de fichier.",
        lang,
    )


def parse_deadline(deadline: float) -> float:
    """When the parsing of a file must be over: the tool timeout less a margin.

    `deadline` is when the call's reading ends, `budget_seconds()` after it began, and the
    tool timeout ends later: the time between is for parsing and for the answer.
    """
    spare = config.get_tool_timeout_seconds() - budget_seconds()
    return deadline + max(spare - constants.PARSE_MARGIN_SECONDS, 1.0)


# Turns --------------------------------------------------------------------------------


def host_of(url: str) -> str:
    return urlsplit(url).netloc


def limiter(host: str) -> TokenBucket:
    """The host's own bucket: a read of one council's server never waits for another's."""
    return get_limiter(
        f"{constants.FILES_LIMITER}:{host}", constants.FILES_PER_SECOND, constants.FILES_BURST
    )


def _lock(key: str) -> asyncio.Lock:
    return _locks.setdefault(asyncio.get_running_loop(), {}).setdefault(key, asyncio.Lock())


async def _take(lock: asyncio.Lock, seconds: float) -> bool:
    try:
        async with asyncio.timeout(max(seconds, 0.0)):
            await lock.acquire()
    except TimeoutError:
        return False
    return True


# An exclusive lock on one byte of a file, shared by every process that uses the folder and
# freed by the operating system when its holder dies. A second open of the file in one
# process conflicts too, on both platforms, which is how the tests stand in for two servers.
_BUSY = (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK)

if sys.platform == "win32":
    import msvcrt

    def _try_lock(fd: int) -> bool:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno in _BUSY:
                return False
            raise
        return True

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in _BUSY:
                return False
            raise
        return True

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class _OsLock:
    """One lock file in the folder, taken without waiting."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.fd: int | None = None

    def try_acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            got = _try_lock(fd)
        except BaseException:
            os.close(fd)
            raise
        if not got:
            os.close(fd)
            return False
        self.fd = fd
        return True

    def release(self) -> None:
        if self.fd is not None:
            with contextlib.suppress(OSError):
                _unlock(self.fd)
            os.close(self.fd)
            self.fd = None


async def _wait_os(lock: _OsLock, seconds: float, lang: str) -> bool:
    end = time.monotonic() + max(seconds, 0.0)
    while True:
        try:
            if lock.try_acquire():
                return True
        except OSError as exc:
            raise_localized(
                UpstreamError,
                f"The folder for the council files cannot be locked ({lock.path}: {exc}).",
                f"Le dossier des fichiers des conseils ne peut pas être verrouillé "
                f"({lock.path} : {exc}).",
                lang,
            )
        if time.monotonic() >= end:
            return False
        await asyncio.sleep(constants.LOCK_POLL_SECONDS)


@asynccontextmanager
async def _held(key: str, seconds: float, lang: str) -> AsyncIterator[bool]:
    """Both locks for `key` (this process, then every process), or False when `seconds` pass."""
    end = time.monotonic() + max(seconds, 0.0)
    lock = _lock(key)
    if not await _take(lock, seconds):
        yield False
        return
    try:
        os_lock = _OsLock(cache_dir() / f"{_UNSAFE.sub('_', key)}.lock")
        if not await _wait_os(os_lock, end - time.monotonic(), lang):
            yield False
            return
        try:
            yield True
        finally:
            os_lock.release()
    finally:
        lock.release()


def _in_progress(path: Path) -> bool:
    """Whether a download of this file is under way, in this process or in another."""
    stem = path.name.rsplit("__", 2)[0]
    key = f"file-{stem}"
    if _lock(key).locked():
        return True
    probe_lock = _OsLock(cache_dir() / f"{_UNSAFE.sub('_', key)}.lock")
    try:
        got = probe_lock.try_acquire()
    except OSError:
        return False
    probe_lock.release()
    return not got


@asynccontextmanager
async def host_turn(url: str, deadline: float, lang: str) -> AsyncIterator[None]:
    """One request in flight per host, across calls, files and processes.

    The councils' servers refused connections when several ranges were read at once, so two
    calls must not read one host together either. The turn is taken per request (a window of
    a file), not per file, so calls take turns. The wait ends at HOST_WAIT_SECONDS or the
    call's deadline, whichever is first, and the error says which.
    """
    host = host_of(url)
    remaining = left(deadline)
    wait = min(constants.HOST_WAIT_SECONDS, remaining)
    async with _held(f"host-{host}", wait, lang) as got:
        if not got:
            if remaining <= constants.HOST_WAIT_SECONDS:
                # The call's own time ended the wait, not another call's long hold.
                out_of_time(url, lang)
            raise_localized(
                UpstreamUnavailable,
                f"Another call is still reading {host}; this one waited {wait:.0f} s for its "
                f"turn to read {url} (the council's server is read one request at a time). "
                "Bytes already read are kept: repeat the call in a minute.",
                f"Un autre appel lit encore {host} ; celui-ci a attendu {wait:.0f} s son tour "
                f"pour lire {url} (le serveur du conseil est lu une requête à la fois). Les "
                "octets déjà lus sont conservés : répétez l'appel dans une minute.",
                lang,
            )
        yield


# Requests -----------------------------------------------------------------------------


def _not_csv(url: str, lang: str) -> NoReturn:
    raise_localized(
        UpstreamError,
        f"{url} returned a web page or an empty answer, not a CSV file.",
        f"{url} a renvoyé une page Web ou une réponse vide, pas un fichier CSV.",
        lang,
    )


def _not_ranged(url: str, position: int, lang: str) -> NoReturn:
    raise_localized(
        UpstreamError,
        f"{url} did not honour a range request (from byte {position:,}).",
        f"{url} n'a pas honoré une requête de plage (à partir de l'octet {fr_number(position)}).",
        lang,
    )


def _encoded(url: str, encoding: str, lang: str) -> NoReturn:
    raise_localized(
        UpstreamError,
        f"{url} answered a range request with Content-Encoding {encoding!r}: its byte offsets "
        "are those of a compressed copy, so the answer is not used.",
        f"{url} a répondu à une requête de plage avec Content-Encoding {encoding!r} : ses "
        "positions sont celles d'une copie compressée ; la réponse n'est pas utilisée.",
        lang,
    )


async def _failed_answer(live: httpx.Response) -> httpx.Response:
    """The same answer with at most 64 KB of its body read, for the bot check.

    The headers are copied as the raw bytes received (httpx encodes a str header value as
    ASCII, which an accented value breaks), and the encoding headers are dropped because
    aiter_bytes() has decoded what was read (the same copy shared/http.py makes).
    """
    body = bytearray()
    async for chunk in live.aiter_bytes():
        body.extend(chunk)
        if len(body) >= _ERROR_BODY_BYTES:
            break
    headers = [
        (name, value)
        for name, value in live.headers.raw
        if name.lower() not in (b"content-encoding", b"content-length", b"transfer-encoding")
    ]
    return httpx.Response(
        live.status_code,
        headers=headers,
        content=bytes(body[:_ERROR_BODY_BYTES]),
        request=live.request,
    )


@asynccontextmanager
async def _open(
    url: str, headers: dict[str, str], position: int, deadline: float, lang: str
) -> AsyncIterator[httpx.Response]:
    """One GET after the host's bucket, as the answer when it is a 200 or a 206.

    Any other answer is an error: `_Replaced` for 412 (the guard failed) and for a 416 past
    the start, NotFound for 404, `_Transient` for a 429 or 5xx, UpstreamError otherwise.
    The caller holds the host's turn and bounds the whole request by the deadline.
    """
    remaining = left(deadline)
    if remaining <= 0:
        raise TimeoutError
    await limiter(host_of(url)).acquire()
    remaining = max(left(deadline), 0.1)
    timeout = httpx.Timeout(
        connect=min(constants.CONNECT_TIMEOUT_SECONDS, remaining),
        read=min(constants.READ_TIMEOUT_SECONDS, remaining),
        write=constants.CONNECT_TIMEOUT_SECONDS,
        pool=constants.CONNECT_TIMEOUT_SECONDS,
    )
    try:
        async with _client.stream(
            "GET", url, headers={**_BASE_HEADERS, **headers}, timeout=timeout
        ) as live:
            status = live.status_code
            if status not in (200, 206):
                if status in (403, 429, 503):
                    raise_if_cloudflare_challenge(await _failed_answer(live))
                if status == 412 or (status == 416 and position > 0):
                    raise _Replaced
                if status in (404, 410):
                    raise_localized(
                        NotFound,
                        f"{url} answered HTTP {status}: the portal lists this file but it is "
                        "not there.",
                        f"{url} a répondu HTTP {status} : le portail liste ce fichier, mais "
                        "il est absent.",
                        lang,
                    )
                if status == 416:
                    _not_csv(url, lang)
                if status in _TRANSIENT_STATUSES:
                    asked = retry_after_seconds(live.headers.get("retry-after", ""))
                    pause = min(asked, 30.0) if asked is not None else 0.0
                    raise _Transient(f"HTTP {status}", pause)
                raise_localized(
                    UpstreamError,
                    f"{url} returned HTTP {status}.",
                    f"{url} a renvoyé HTTP {status}.",
                    lang,
                )
            yield live
    except CircuitOpen as exc:
        raise_localized(
            UpstreamUnavailable,
            f"{url} was not requested: {exc}",
            f"{url} n'a pas été demandé : {exc}",
            lang,
        )


def _remote(url: str, live: httpx.Response, lang: str) -> Remote:
    encoding = live.headers.get("content-encoding", "").strip().lower()
    if encoding and encoding != "identity":
        _encoded(url, encoding, lang)
    if live.status_code == 206:
        found = _CONTENT_RANGE.fullmatch(live.headers.get("content-range", "").strip())
        if found is None:
            _not_ranged(url, 0, lang)
        size = int(found[3])
    else:
        declared = live.headers.get("content-length", "")
        if not declared.isdigit():
            _not_ranged(url, 0, lang)
        size = int(declared)
    return Remote(size, live.headers.get("etag"), live.headers.get("last-modified"))


async def probe(url: str, deadline: float, lang: str) -> Remote:
    """Size, ETag and Last-Modified of a file from a one-byte range request.

    SSHRC's host answers 404 to HEAD, so a GET for the first byte serves both councils. It
    takes the host's turn like any request, and is tried again a few times on a dropped
    connection or a busy host.
    """
    failures = 0
    while True:
        try:
            async with (
                host_turn(url, deadline, lang),
                asyncio.timeout(max(left(deadline), 0.0)),
                _open(url, {"Range": "bytes=0-0"}, 0, deadline, lang) as live,
            ):
                return _remote(url, live, lang)
        except TimeoutError:
            out_of_time(url, lang)
        except (httpx.TransportError, _Transient) as exc:
            failures += 1
            if failures > 2:
                why = str(exc) if isinstance(exc, _Transient) else type(exc).__name__
                raise_localized(
                    UpstreamUnavailable,
                    f"{url} did not answer a one-byte range request ({why}).",
                    f"{url} n'a pas répondu à une requête d'un octet ({why}).",
                    lang,
                )
            pause = exc.pause if isinstance(exc, _Transient) else 0.0
            await asyncio.sleep(min(max(pause, constants.RESUME_PAUSE_SECONDS), left(deadline)))


# Files on disk ---------------------------------------------------------------------------


def _stem(url: str) -> str:
    base = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    return f"{_UNSAFE.sub('_', base)[:60]}-{hashlib.sha1(url.encode()).hexdigest()[:8]}"


def _name(url: str, remote: Remote) -> str:
    return f"{_stem(url)}__{remote.stamp}__{remote.digest}"


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _complete(url: str, remote: Remote) -> Local | None:
    path = cache_dir() / f"{_name(url, remote)}.csv"
    if _size(path) != remote.size:
        return None
    modified = None
    if remote.stamp != _NO_STAMP:
        modified = datetime.strptime(remote.stamp, _STAMP).replace(tzinfo=UTC).isoformat()
    return Local(path, remote.size, remote.digest, modified)


def touch(path: Path) -> None:
    """Last use: the least recently used files go first when the folder is over its cap."""
    with contextlib.suppress(OSError):
        os.utime(path)


def _remove(path: Path) -> None:
    # A file a reader still holds cannot be removed on Windows: it stays for the next prune.
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return time.time()


def _prune(keep: Path) -> None:
    """Remove idle downloads, then least recently used files until the folder fits its cap.

    Neither `keep` nor a download another call or process is writing (its file lock is held)
    is removed.
    """
    try:
        entries = [p for p in cache_dir().iterdir() if p.name.endswith((".csv", ".csv.part"))]
    except OSError:
        return
    idle_before = time.time() - constants.PART_IDLE_SECONDS
    kept: list[Path] = []
    for path in entries:
        idle = path.name.endswith(".part") and path != keep and _mtime(path) < idle_before
        if idle and not _in_progress(path):
            _remove(path)
            continue
        kept.append(path)
    total = sum(_size(path) for path in kept)
    for path in sorted(kept, key=_mtime):
        if total <= constants.STORE_MAX_BYTES:
            break
        if path != keep and not (path.name.endswith(".part") and _in_progress(path)):
            total -= _size(path)
            _remove(path)


def read_span(path: Path, first: int, last: int) -> bytes:
    """The bytes first..last (inclusive) of a file on disk, for one record."""
    with path.open("rb") as handle:
        handle.seek(first)
        return handle.read(last - first + 1)


# Download --------------------------------------------------------------------------------


async def _write(
    live: httpx.Response,
    url: str,
    part: Path,
    have: int,
    remote: Remote,
    wanted: int,
    lang: str,
) -> None:
    """Check the answer is the range asked for, then append it to `part` as it arrives."""
    encoding = live.headers.get("content-encoding", "").strip().lower()
    if encoding and encoding != "identity":
        _encoded(url, encoding, lang)
    # The guard header should have made a changed file answer 412; a server that ignores it
    # shows itself by another ETag or Last-Modified, and its bytes are not joined to ours.
    seen = (live.headers.get("etag"), live.headers.get("last-modified"))
    if any(
        known and got and known != got
        for known, got in zip((remote.etag, remote.modified), seen, strict=True)
    ):
        raise _Replaced
    if live.status_code == 206:
        found = _CONTENT_RANGE.fullmatch(live.headers.get("content-range", "").strip())
        if found is None or int(found[1]) != have:
            _not_ranged(url, have, lang)
        first, last, total = (int(piece) for piece in found.groups())
        if total != remote.size:
            raise _Replaced
        # A range of other bytes than the ones asked for is not stitched in.
        if last < first or last - first + 1 > wanted:
            _not_ranged(url, have, lang)
        expected = last - first + 1
    else:
        # A 200 to a ranged request is the whole file: the server ignored the range (and the
        # guard). Past byte 0 it cannot continue the part file: that is not a changed file.
        if have > 0:
            _not_ranged(url, have, lang)
        declared = live.headers.get("content-length", "")
        if not declared.isdigit() or int(declared) != remote.size:
            raise _Replaced
        if remote.size > constants.CHUNK_BYTES:
            _not_ranged(url, have, lang)
        expected = remote.size
    if _size(part) != have:
        # Another writer appended since this window was asked for (the lock should rule it
        # out): the window is asked for again from where the file really ends.
        raise _Transient("the part file changed under this read")
    received = 0
    with part.open("wb" if have == 0 else "ab") as handle:
        async for chunk in live.aiter_bytes():
            chunk = chunk[: expected - received]
            if not chunk:
                continue
            if (
                have == 0
                and received == 0
                and chunk[:512].lstrip(b"\xef\xbb\xbf \r\n\t")[:1] == b"<"
            ):
                # An outage or error page in the file's place is not kept.
                handle.close()
                _remove(part)
                _not_csv(url, lang)
            received += len(chunk)
            check_size(have + received, constants.FILE_MAX_BYTES, url)
            handle.write(chunk)


async def _download(
    url: str, remote: Remote, guard: tuple[str, str], deadline: float, lang: str
) -> Local:
    """Fill `<name>.csv.part` window by window and return the complete file."""
    root = cache_dir()
    root.mkdir(parents=True, exist_ok=True)
    name = _name(url, remote)
    part = root / f"{name}.csv.part"
    async with _held(f"file-{_stem(url)}", left(deadline), lang) as got:
        if not got:
            out_of_time(url, lang, _size(part), remote.size)
        done = _complete(url, remote)
        if done is not None:
            return done
        # Bytes of another version of this file are never continued.
        for stale in root.glob(f"{_stem(url)}__*.csv.part"):
            if stale != part:
                _remove(stale)
        failures = 0
        while True:
            have = _size(part)
            if have > remote.size:
                _remove(part)
                have = 0
            if have == remote.size:
                break
            if left(deadline) <= 0:
                out_of_time(url, lang, have, remote.size)
            end = min(have + constants.CHUNK_BYTES, remote.size) - 1
            headers = {"Range": f"bytes={have}-{end}", guard[0]: guard[1]}
            failure: Exception | None = None
            try:
                async with (
                    host_turn(url, deadline, lang),
                    asyncio.timeout(max(left(deadline), 0.0)),
                    _open(url, headers, have, deadline, lang) as live,
                ):
                    await _write(live, url, part, have, remote, end - have + 1, lang)
            except TimeoutError:
                out_of_time(url, lang, _size(part), remote.size)
            except (httpx.TransportError, _Transient) as exc:
                failure = exc
            # A dropped connection or a busy host asks again from the last byte written.
            # Only attempts that gained nothing count, so a link that drops every few MB
            # still finishes within the call's time.
            if _size(part) > have:
                failures = 0
            else:
                failures += 1
                failure = failure or _Transient("an empty answer")
            if failure is None:
                continue
            if failures > constants.MAX_RESUMES:
                why = str(failure) if isinstance(failure, _Transient) else type(failure).__name__
                raise_localized(
                    UpstreamUnavailable,
                    f"The read of {url} broke off at {_mb(_size(part))} of {_mb(remote.size)} MB "
                    f"and could not be resumed ({why}). The bytes are kept: repeat the call "
                    "later. Nothing is returned from part of a file.",
                    f"La lecture de {url} s'est interrompue à {_mb(_size(part), lang)} sur "
                    f"{_mb(remote.size, lang)} Mo et n'a pas pu reprendre ({why}). Les octets sont "
                    "conservés : répétez l'appel plus tard. Rien n'est renvoyé d'une partie "
                    "de fichier.",
                    lang,
                )
            pause = failure.pause if isinstance(failure, _Transient) else 0.0
            await asyncio.sleep(
                min(max(pause, constants.RESUME_PAUSE_SECONDS), max(left(deadline), 0.0))
            )
        target = part.with_suffix("")
        try:
            part.replace(target)
        except OSError:
            # On Windows the target cannot be replaced while a reader holds it open; the
            # name carries the version, so what is there is this file.
            existing = _complete(url, remote)
            if existing is None:
                raise_localized(
                    UpstreamError,
                    f"{url} was read to the end but could not be put in its place in {root}.",
                    f"{url} a été lu jusqu'au bout mais n'a pas pu être mis en place dans {root}.",
                    lang,
                )
            _remove(part)
            return existing
        # Earlier versions of the file are superseded.
        for older in root.glob(f"{_stem(url)}__*.csv"):
            if older != target:
                _remove(older)
        complete = _complete(url, remote)
        if complete is None:
            raise_localized(
                UpstreamError,
                f"{url} was not written completely.",
                f"{url} n'a pas été écrit en entier.",
                lang,
            )
        return complete


async def ensure(url: str, deadline: float, lang: str) -> Local:
    """The complete copy of the file's current version on disk, downloading what is missing.

    Raises UpstreamUnavailable naming the file when the download cannot finish within the
    deadline (the next call resumes it), and never returns part of a file.
    """
    seen = _verified.get(url)
    if (
        seen is not None
        and time.monotonic() - seen[0] < constants.RECHECK_SECONDS
        and seen[1].path.exists()
    ):
        touch(seen[1].path)
        return seen[1]
    # One failure at most counts against the host's circuit breaker for all the requests of
    # this read, as for any call with retries (shared/http.py).
    with one_call():
        for _ in range(constants.MAX_ROUNDS):
            remote = await probe(url, deadline, lang)
            guard = remote.guard
            if guard is None:
                raise_localized(
                    UpstreamError,
                    f"{url} did not state an ETag or a Last-Modified time, so it cannot be read "
                    "in resumable pieces (a partial could not be told from another version's).",
                    f"{url} n'indique ni ETag ni date de modification ; il ne peut pas être lu "
                    "en reprise (une partie ne pourrait pas être distinguée d'une autre version).",
                    lang,
                )
            if remote.size == 0:
                _not_csv(url, lang)
            check_size(remote.size, constants.FILE_MAX_BYTES, url)
            local = _complete(url, remote)
            if local is None:
                try:
                    local = await _download(url, remote, guard, deadline, lang)
                except _Replaced:
                    continue
            _verified[url] = (time.monotonic(), local)
            touch(local.path)
            _prune(local.path)
            return local
    raise_localized(
        UpstreamUnavailable,
        f"{url} changed {constants.MAX_ROUNDS} times while it was being read. Nothing is "
        "returned; repeat the call in a few minutes.",
        f"{url} a changé {constants.MAX_ROUNDS} fois pendant sa lecture. Rien n'est renvoyé ; "
        "répétez l'appel dans quelques minutes.",
        lang,
    )
