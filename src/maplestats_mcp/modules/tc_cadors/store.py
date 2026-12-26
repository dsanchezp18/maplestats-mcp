"""Local Parquet copies of the five CADORS CSV files, rebuilt once per daily build.

The files are 99, 92, 34, 31 and 13 MB, none is ordered by date (live 2026-11-28: every
year is spread through the occurrence file), so a result needs a whole file. Holding them
in memory, even compressed, set a module-local ceiling five times the shared 40 MB file
cap and made every query inflate and parse 99 MB again. They now follow on_fir/store.py:

- The host rewrites all five files about 12:54 UTC each day, every one with a new ETag
  even when its content is unchanged, so a "build" is the set of five ETags of one day.
  A call HEADs the files it needs (at most once an hour per file, constants.RECHECK_SECONDS)
  and downloads only a file whose ETag differs from the Parquet copy on disk.
- A file is streamed to disk under a capped_io cap (nothing is held whole in memory),
  one file at a time under one lock for the host and through the shared rate limiter. A
  dropped connection resumes from the last byte written with `Range: bytes=N-` and
  `If-Match: <etag>`: the host answers 206 to the right ETag and 412 to a wrong one
  (checked live 2026-11-29), and a 412 starts the file again from byte 0 with the new
  ETag. Every request is bounded by what is left of the call's time budget; a download
  that runs out of it keeps its bytes and the next call resumes.
- The finished CSV is converted by DuckDB to a Parquet file holding only the columns the
  tools read, named `<file>__<Last-Modified>__<ETag digest>.parquet` (the name is the
  build's identity, as on_fir's carries the year's update date), and the CSV is removed.
  Queries read the Parquet files (client.py). Nothing here uses the shared 96 MB
  download cache.
- The files one call uses are the same build: their Last-Modified times must lie within
  constants.VINTAGE_WINDOW_SECONDS. A file replaced while another was being fetched is
  fetched again; files the host holds from two builds while a rewrite may be under way
  (the newest is under SETTLE_SECONDS old) are never joined. Once the newest is older than
  that, the older file is one the host failed to replace, and the files are joined as
  published with both dates stated.
- A complete build already on disk answers, with a note, when a newer one cannot be had:
  the host cannot be checked (a failed check stands for FAILED_CHECK_SECONDS, so the
  next calls do not each wait for a timeout), the host is mid-rewrite, or a download runs
  out of time or cannot resume (its part is kept and the next call resumes it). With no
  complete build on disk the call raises UpstreamUnavailable.
- A conversion runs alone (every query slot held, one DuckDB thread: memory_limit is per
  connection, so one connection at a time bounds the sum), and a call cancelled during
  one leaves it running with the host lock held until it ends.
- The load runs in its own task, so reproduce_code's `recording()` neither collects the
  bulk requests nor starts a second download: concurrent calls share the one lock.

The lock is per process. Two servers sharing a folder do not append to one file: each
fills a part file named with a random token of its own (a process id would repeat between
containers on one volume), and a converted file is written whole to a sink of its own and
then renamed.

The folder is config.get_tc_cadors_cache_dir(): MAPLE_TC_CADORS_CACHE_DIR, or
`maplestats-mcp/tc_cadors` in the system temp folder. A hosted deployment should point it
at a persistent volume, or every restart downloads the files again.
"""

from __future__ import annotations

import asyncio
import contextlib
import csv
import hashlib
import os
import re
import time
import uuid
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from maplestats_mcp import config
from maplestats_mcp.modules.tc_cadors import constants
from maplestats_mcp.modules.tc_cadors.constants import CadorsFile
from maplestats_mcp.shared import duck, upstream_wait
from maplestats_mcp.shared.capped_io import FileTooLarge, check_size
from maplestats_mcp.shared.errors import UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import run_in_pool
from maplestats_mcp.shared.fr_typography import fr_or_en, lang_error
from maplestats_mcp.shared.http import (
    counted_once,
    is_retryable,
    new_client,
    recording,
    request_headers,
)
from maplestats_mcp.shared.i18n import fr_number
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
_client = new_client(timeout=60.0)
_RETRYABLE = frozenset({429, 500, 502, 503, 504})
_NAME = re.compile(r"^(?P<key>[a-z_]+)__(?P<stamp>\d{8}T\d{6})__(?P<digest>[0-9a-f]{10})\.parquet$")
_STAMP = "%Y%m%dT%H%M%S"

# Tests replace these two to move the clocks.
_now = time.monotonic


def _wall() -> datetime:
    return datetime.now(UTC)


# Names this process's part files. A process id would collide between containers that
# share a volume (each is pid 1); a random token does not.
_TOKEN = uuid.uuid4().hex[:8]


class PerLoop[T]:
    """One lock or semaphore per running event loop.

    A module-level `asyncio.Lock` binds to the first loop that has to wait on it and then
    refuses every other (each test has its own loop); a server has one loop and this is
    the same lock for it.
    """

    def __init__(self, make: Callable[[], T]) -> None:
        self._make = make
        self._held: tuple[asyncio.AbstractEventLoop, T] | None = None

    def get(self) -> T:
        loop = asyncio.get_running_loop()
        if self._held is None or self._held[0] is not loop:
            self._held = (loop, self._make())
        return self._held[1]


# One download of the host at a time, whichever call or file asks.
_HOST_LOCK = PerLoop(asyncio.Lock)
# DuckDB's memory limit is per connection, so what bounds the sum is how many connections
# run: up to MAX_CONCURRENT_SCANS queries together, or one conversion alone.
_SLOTS = PerLoop(lambda: asyncio.Semaphore(constants.MAX_CONCURRENT_SCANS))
# key -> (monotonic time the Parquet copy was last found current, its ETag digest).
_verified: dict[str, tuple[float, str]] = {}
# (monotonic time until which a failed check stands, why): set when the host could not be
# asked and a build on disk answered, so the next calls do not each wait for a timeout.
_unchecked: tuple[float, str] | None = None


@dataclass(frozen=True)
class Remote:
    """What a HEAD says about a file."""

    etag: str
    size: int
    modified: datetime

    @property
    def digest(self) -> str:
        return hashlib.sha1(self.etag.encode()).hexdigest()[:10]


@dataclass(frozen=True)
class Local:
    """A converted file on disk."""

    path: Path
    digest: str
    modified: datetime


@dataclass(frozen=True)
class Store:
    """The Parquet files one call reads, all of one build."""

    paths: dict[str, Path]
    modified: dict[str, datetime]
    cached: bool
    note: str | None = None


class _Replaced(Exception):
    """The host answered 412: the file changed since the ETag this call holds."""


class _Mixed(UpstreamUnavailable):
    """The host holds files of the call from two builds."""


def reset() -> None:
    """Forget what this process verified (tests)."""
    global _unchecked
    _verified.clear()
    _unchecked = None


def cache_dir() -> Path:
    return config.get_tc_cadors_cache_dir()


@asynccontextmanager
async def scan() -> AsyncIterator[None]:
    """A slot for one query; up to MAX_CONCURRENT_SCANS run together."""
    async with _SLOTS.get():
        yield


@asynccontextmanager
async def exclusive() -> AsyncIterator[None]:
    """Every slot: no query runs while a file is being converted."""
    slots = _SLOTS.get()
    taken = 0
    try:
        for _ in range(constants.MAX_CONCURRENT_SCANS):
            await slots.acquire()
            taken += 1
        yield
    finally:
        for _ in range(taken):
            slots.release()


def budget_seconds() -> float:
    """Seconds one call may spend loading files, never within 30 s of the tool timeout."""
    room = config.get_tool_timeout_seconds() - constants.LOAD_TIMEOUT_MARGIN_SECONDS
    return max(1.0, min(constants.LOAD_MAX_SECONDS, room))


def new_deadline() -> float:
    return _now() + budget_seconds()


def sql_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def _mb(size: int) -> int:
    return size // 2**20


# --- what is on disk -------------------------------------------------------------------


def _locals(key: str) -> list[Local]:
    """The Parquet copies of one file, oldest build first."""
    found: list[Local] = []
    for path in cache_dir().glob(f"{key}__*.parquet"):
        name = _NAME.match(path.name)
        if name is None or name["key"] != key:
            continue
        modified = datetime.strptime(name["stamp"], _STAMP).replace(tzinfo=UTC)
        found.append(Local(path, name["digest"], modified))
    return sorted(found, key=lambda local: local.modified)


def _matching(key: str, digest: str) -> Local | None:
    return next((local for local in _locals(key) if local.digest == digest), None)


def _fresh(key: str) -> Local | None:
    """The copy found current within the last hour, if it is still on disk."""
    seen = _verified.get(key)
    if seen is None or _now() - seen[0] > constants.RECHECK_SECONDS:
        return None
    return _matching(key, seen[1])


def _spread(times: Iterable[datetime]) -> float:
    stamps = list(times)
    return (max(stamps) - min(stamps)).total_seconds() if len(stamps) > 1 else 0.0


def _joinable(stamps: Iterable[datetime]) -> bool:
    """One build, or files the host left from two builds long enough ago that no rewrite
    is under way (one it failed to replace, not one it is about to)."""
    times = list(stamps)
    if _spread(times) <= constants.VINTAGE_WINDOW_SECONDS:
        return True
    return (_wall() - max(times)).total_seconds() > constants.SETTLE_SECONDS


def _mixed_note(modified: dict[str, datetime], lang: str) -> str:
    dates = ", ".join(f"{key} {when:%Y-%m-%d %H:%M} UTC" for key, when in sorted(modified.items()))
    return fr_or_en(
        lang,
        f"These files are not of one daily build ({dates}): Transport Canada has not replaced "
        "the older ones, so the result joins the files as published.",
        f"Ces fichiers ne sont pas d'une même version quotidienne ({dates}) : Transports "
        "Canada n'a pas remplacé les plus anciens ; le résultat joint les fichiers tels que "
        "publiés.",
    )


def _store(locals_: dict[str, Local], cached: bool, lang: str, note: str | None = None) -> Store:
    for local in locals_.values():
        # Last use: a superseded copy is removed only once idle (PRUNE_GRACE_SECONDS).
        with contextlib.suppress(OSError):
            os.utime(local.path)
    modified = {key: local.modified for key, local in locals_.items()}
    if _spread(modified.values()) > constants.VINTAGE_WINDOW_SECONDS:
        note = " ".join(part for part in (note, _mixed_note(modified, lang)) if part)
    return Store(
        paths={key: local.path for key, local in locals_.items()},
        modified=modified,
        cached=cached,
        note=note,
    )


def _from_fresh(files: list[CadorsFile], lang: str) -> Store | None:
    """A store with no request at all: every copy checked within the hour, one build."""
    found: dict[str, Local] = {}
    for file in files:
        local = _fresh(file.key)
        if local is None:
            return None
        found[file.key] = local
    if not _joinable(local.modified for local in found.values()):
        return None
    return _store(found, cached=True, lang=lang)


def _held(files: list[CadorsFile], lang: str, why: str | None) -> Store | None:
    """A complete build already on disk, for when a newer one cannot be had just now.

    The newest copy of every file when together they can be joined; otherwise the newest
    earlier build that every file still has a copy of. `why` is the reason the host could
    not be checked; None means a newer build is being downloaded.
    """
    copies = {file.key: _locals(file.key) for file in files}
    if not all(copies.values()):
        return None
    chosen = {key: found[-1] for key, found in copies.items()}
    if not _joinable(local.modified for local in chosen.values()):
        chosen = {}
        anchors = sorted({local.modified for found in copies.values() for local in found})
        for anchor in reversed(anchors):
            for key, found in copies.items():
                fit = [
                    local
                    for local in found
                    if 0
                    <= (anchor - local.modified).total_seconds()
                    <= constants.VINTAGE_WINDOW_SECONDS
                ]
                if not fit:
                    chosen = {}
                    break
                chosen[key] = fit[-1]
            if chosen:
                break
        if not chosen:
            return None
    day = max(local.modified for local in chosen.values()).strftime("%Y-%m-%d %H:%M UTC")
    if why is None:
        note = fr_or_en(
            lang,
            "A newer build of Transport Canada's files is still being downloaded; this answer "
            f"is from the last complete build on this server, dated {day}. The download is "
            "kept and the next call resumes it.",
            "Une version plus récente des fichiers de Transports Canada est encore en cours "
            "de téléchargement ; cette réponse vient de la dernière version complète conservée "
            f"sur ce serveur, datée du {day}. Le téléchargement est conservé et le prochain "
            "appel le reprend.",
        )
    else:
        note = fr_or_en(
            lang,
            f"Transport Canada's files could not be checked for a newer build just now ({why}); "
            f"this answer is from the last complete build on this server, dated {day}.",
            f"Les fichiers de Transports Canada n'ont pas pu être comparés à une version plus "
            f"récente à l'instant ({why}) ; cette réponse vient de la dernière version complète "
            f"conservée sur ce serveur, datée du {day}.",
        )
    return _store(chosen, cached=True, lang=lang, note=note)


def _idle(path: Path, before: float) -> bool:
    try:
        return path.stat().st_mtime <= before
    except OSError:
        return False


def _remove(path: Path) -> bool:
    """Unlink one file; a file another process or a reader holds (Windows) stays."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        return False
    return True


_PART = re.compile(r"^(?P<key>[a-z_]+)__(?P<digest>[0-9a-f]{10})\.(?P<token>[0-9a-f]+)\.csv\.part$")


def _prune(keep: Iterable[Path] = (), current: dict[str, str] | None = None) -> None:
    """Remove superseded and idle files, and keep the converted ones under STORE_MAX_BYTES.

    `current` is the ETag digest the host holds for each file this call asked about. A
    paused download of that ETag is kept however long it has stood idle, so that the next
    call resumes it; this process's part of another ETag is obsolete and goes at once, and
    any other part goes once idle for PART_GRACE_SECONDS. Each file is removed on its own:
    one that cannot be (Windows holds it open) never stops the rest.
    """
    root = cache_dir()
    wanted = current or {}
    now = time.time()
    idle_before = now - constants.PRUNE_GRACE_SECONDS
    part_idle_before = now - constants.PART_GRACE_SECONDS
    newest: set[Path] = set(keep)
    for file in constants.ALL_FILES:
        copies = _locals(file.key)
        if copies:
            newest.add(copies[-1].path)
    for part in root.glob("*.csv.part"):
        info = _PART.match(part.name)
        digest = wanted.get(info["key"]) if info else None
        if info and digest == info["digest"]:
            continue
        own_and_obsolete = info is not None and digest is not None and info["token"] == _TOKEN
        if own_and_obsolete or _idle(part, part_idle_before):
            _remove(part)
    # A conversion killed with its process leaves its sink behind.
    for sink in root.glob("*.parquet.*.part"):
        if _idle(sink, idle_before):
            _remove(sink)
    entries: list[tuple[float, int, Path]] = []
    for path in root.glob("*.parquet"):
        try:
            info_stat = path.stat()
        except OSError:
            continue
        entries.append((info_stat.st_mtime, info_stat.st_size, path))
    entries.sort()
    total = sum(size for _, size, _ in entries)
    for modified, size, path in entries:
        superseded = path not in newest or total > constants.STORE_MAX_BYTES
        if modified <= idle_before and superseded and _remove(path):
            total -= size


# --- what the host says ----------------------------------------------------------------


def _out_of_time(
    file: CadorsFile, lang: str, done: int | None = None, total: int | None = None
) -> UpstreamUnavailable:
    seconds = f"{budget_seconds():.0f}"
    if done is None or total is None:
        return lang_error(
            UpstreamUnavailable,
            lang,
            f"tc_cadors: the {seconds} s one call may spend loading Transport Canada's files "
            f"ran out before {file.url} was ready. What is downloaded is kept: call again with "
            "the same arguments and the download resumes where it stopped.",
            f"tc_cadors : les {seconds} s accordées à un appel pour charger les fichiers de "
            f"Transports Canada se sont écoulées avant que {file.url} soit prêt. Ce qui est "
            "téléchargé est conservé : relancez l'appel avec les mêmes arguments et le "
            "téléchargement reprend là où il s'est arrêté.",
        )
    return lang_error(
        UpstreamUnavailable,
        lang,
        f"tc_cadors: downloaded {_mb(done)} of {_mb(total)} MB of {file.url} in the {seconds} s "
        "a call may spend. These files are not in date order, so a result needs each one "
        "whole and no narrower filter shortens the download. Call again with the same "
        "arguments: the download resumes where it stopped.",
        f"tc_cadors : {_mb(done)} Mo sur {_mb(total)} de {file.url} téléchargés dans les "
        f"{seconds} s accordées à un appel. Ces fichiers ne sont pas classés par date : un "
        "résultat exige chaque fichier en entier et aucun filtre plus étroit ne raccourcit "
        "le téléchargement. Relancez l'appel avec les mêmes arguments : le téléchargement "
        "reprend là où il s'est arrêté.",
    )


@retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
async def _head_once(url: str, timeout: float) -> httpx.Response:
    response = await _client.head(url, headers=request_headers(url, None), timeout=timeout)
    response.raise_for_status()
    return response


async def _head(file: CadorsFile, deadline: float, lang: str) -> Remote:
    url = file.url
    remaining = deadline - _now()
    if remaining <= 0:
        raise _out_of_time(file, lang)
    await _LIMITER.acquire()
    try:
        async with asyncio.timeout(max(deadline - _now(), 0.0)):
            response = await _head_once(url, min(constants.HEAD_TIMEOUT_SECONDS, remaining))
    except TimeoutError:
        raise _out_of_time(file, lang) from None
    except httpx.HTTPStatusError as exc:
        raise lang_error(
            UpstreamError,
            lang,
            f"tc_cadors: {url} returned HTTP {exc.response.status_code}.",
            f"tc_cadors : {url} a répondu HTTP {exc.response.status_code}.",
        ) from exc
    except httpx.HTTPError as exc:
        raise lang_error(
            UpstreamUnavailable,
            lang,
            f"tc_cadors: {url} could not be reached.",
            f"tc_cadors : {url} est injoignable.",
        ) from exc
    headers = response.headers
    length = headers.get("content-length", "")
    etag = headers.get("etag", "")
    try:
        modified = parsedate_to_datetime(headers.get("last-modified", ""))
    except (TypeError, ValueError):
        modified = None
    if not length.isdigit() or int(length) == 0 or not etag or modified is None:
        # The size, ETag and Last-Modified are what resumes, identifies and dates a build.
        raise lang_error(
            UpstreamError,
            lang,
            f"tc_cadors: {url} did not state its size, ETag and Last-Modified, so it cannot "
            "be downloaded in resumable pieces.",
            f"tc_cadors : {url} n'indique pas sa taille, son ETag et sa date de modification ; "
            "il ne peut pas être téléchargé en reprise.",
        )
    check_size(int(length), constants.FILE_MAX_BYTES, url)
    return Remote(etag, int(length), modified.astimezone(UTC))


# --- download and conversion -----------------------------------------------------------


async def _write(
    response: httpx.Response, part: Path, have: int, remote: Remote, deadline: float, url: str
) -> None:
    """Append the body to `part` chunk by chunk; return at the end or at the deadline."""
    # A 200 to a ranged request is the whole file from byte 0: the host ignored the range.
    whole = response.status_code == 200
    written = 0 if whole else have
    with part.open("wb" if whole or have == 0 else "ab") as handle:
        async for chunk in response.aiter_bytes(constants.STREAM_CHUNK_BYTES):
            written += len(chunk)
            check_size(written, constants.FILE_MAX_BYTES, url)
            if written > remote.size:
                raise UpstreamError(
                    f"tc_cadors: {url} sent more than the {remote.size:,} bytes it declared."
                )
            handle.write(chunk)
            if _now() >= deadline:
                return


_CONTENT_RANGE = re.compile(r"^bytes (\d+)-\d+/")


def _check_range(
    response: httpx.Response, have: int, file: CadorsFile, part: Path, lang: str
) -> None:
    """A 206 must start at the byte this request asked for: appended anywhere else it
    would corrupt the file, so the part is dropped and the next call starts again."""
    found = _CONTENT_RANGE.match(response.headers.get("content-range", ""))
    if found is not None and int(found[1]) == have:
        return
    part.unlink(missing_ok=True)
    start = found[1] if found else response.headers.get("content-range", "none")
    raise lang_error(
        UpstreamError,
        lang,
        f"tc_cadors: {file.url} answered a range starting at {start}, not at byte {have}; "
        "what was downloaded is dropped and the next call starts the file again.",
        f"tc_cadors : {file.url} a répondu par une plage commençant à {start} et non à "
        f"l'octet {have} ; ce qui était téléchargé est écarté et le prochain appel reprend "
        "le fichier au début.",
    )


async def _download(
    file: CadorsFile, remote: Remote, part: Path, deadline: float, lang: str
) -> None:
    """Stream the file into `part`, resuming it from its last byte after a dropped read."""
    url = file.url
    failures = 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        if have > remote.size:
            part.unlink()
            have = 0
        if have == remote.size:
            return
        remaining = deadline - _now()
        if remaining <= 0:
            raise _out_of_time(file, lang, have, remote.size)
        await _LIMITER.acquire()
        headers = request_headers(
            url,
            {
                "Range": f"bytes={have}-",
                "If-Match": remote.etag,
                # Byte offsets must be those of the file, never of a compressed copy.
                "Accept-Encoding": "identity",
            },
        )
        timeout = httpx.Timeout(
            connect=min(constants.HEAD_TIMEOUT_SECONDS, remaining),
            read=min(constants.READ_TIMEOUT_SECONDS, remaining),
            write=constants.HEAD_TIMEOUT_SECONDS,
            pool=constants.HEAD_TIMEOUT_SECONDS,
        )
        failure: Exception | None = None
        try:
            async with asyncio.timeout(max(deadline - _now(), 0.0)):
                async with _client.stream("GET", url, headers=headers, timeout=timeout) as response:
                    if response.status_code == 412:
                        raise _Replaced
                    response.raise_for_status()
                    if response.status_code == 206:
                        _check_range(response, have, file, part, lang)
                    await _write(response, part, have, remote, deadline, url)
        except TimeoutError:
            size = part.stat().st_size if part.exists() else 0
            raise _out_of_time(file, lang, size, remote.size) from None
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status not in _RETRYABLE:
                raise lang_error(
                    UpstreamError,
                    lang,
                    f"tc_cadors: {url} returned HTTP {status}.",
                    f"tc_cadors : {url} a répondu HTTP {status}.",
                ) from exc
            failure = exc
        except httpx.HTTPError as exc:
            failure = exc
        # A dropped connection or a busy host asks again from the last byte written. Only
        # attempts that gained nothing count against MAX_RESUMES, so a link that drops
        # every few MB still finishes, within the call's time budget.
        gained = part.exists() and part.stat().st_size > have
        if gained:
            failures = 0
        else:
            failures += 1
            failure = failure or UpstreamError("an empty answer")
        if failure is None:
            continue
        if failures > constants.MAX_RESUMES:
            raise lang_error(
                UpstreamUnavailable,
                lang,
                f"tc_cadors: the download of {url} broke off at {_mb(have)} of "
                f"{_mb(remote.size)} MB and could not be resumed ({type(failure).__name__}). "
                "Call again with the same arguments: the download resumes where it stopped.",
                f"tc_cadors : le téléchargement de {url} s'est interrompu à {_mb(have)} Mo sur "
                f"{_mb(remote.size)} et n'a pas pu reprendre ({type(failure).__name__}). "
                "Relancez l'appel avec les mêmes arguments : le téléchargement reprend là où "
                "il s'est arrêté.",
            ) from failure
        await asyncio.sleep(min(constants.RESUME_WAIT_SECONDS, max(deadline - _now(), 0.0)))


# The columns a tool does not read as published. Everything else is the trimmed text of
# its column, NULL when blank.
_DATE = 'TRY_CAST(NULLIF(trim("occurrencedate"), \'\') AS DATE) AS "occurrencedate"'
_MARK = "regexp_replace(upper(coalesce(\"{column}\", '')), '[^A-Z0-9]', '', 'g') AS \"{name}\""
_SPECIAL = {"occurrencedate": _DATE}
# The registration filter compares letters and digits only (client._mark does the same).
_DERIVED = {
    "aircraft": [
        _MARK.format(column="aircraftregistration", name="canadian_mark"),
        _MARK.format(column="foreignaircraftregistration", name="foreign_mark"),
    ]
}
_READER = (
    "read_csv('{path}', header=true, all_varchar=true, delim=',', quote='\"', "
    "escape='\"', strict_mode=false)"
)


def _convert_sql(file: CadorsFile, csv_path: Path, sink: Path) -> str:
    select = [
        _SPECIAL.get(name, f'NULLIF(trim("{name}"), \'\') AS "{name}"') for name in file.columns
    ]
    select.extend(_DERIVED.get(file.key, []))
    return (
        f"COPY (SELECT {', '.join(select)} FROM {_READER.format(path=sql_path(csv_path))}) "
        f"TO '{sql_path(sink)}' (FORMAT parquet, COMPRESSION zstd)"
    )


def _check_header(csv_path: Path, file: CadorsFile, lang: str) -> None:
    """The first line must hold every column the tools read.

    An outage or error page served in the file's place fails here, before anything is
    kept.
    """
    with csv_path.open("rb") as handle:
        first = handle.readline(1 << 16)
    try:
        names = next(csv.reader([first.decode("utf-8-sig").strip()]), [])
    except UnicodeDecodeError:
        names = []
    have = {name.strip().lower() for name in names}
    missing = [name for name in file.columns if name not in have]
    if missing:
        shown = first[:80].decode("utf-8", errors="replace")
        raise lang_error(
            UpstreamError,
            lang,
            f"tc_cadors: {file.url} is not the expected CSV (missing column "
            f"{missing[0]!r}; its first line starts {shown!r}).",
            f"tc_cadors : {file.url} n'est pas le CSV attendu (colonne {missing[0]!r} "
            f"absente ; sa première ligne commence par {shown!r}).",
        )


def _convert(file: CadorsFile, csv_path: Path, target: Path, lang: str) -> None:
    """CSV to Parquet, then the CSV is removed. Runs in a pool thread, which finishes
    and cleans up even when the call that started it was cancelled."""
    sink = target.with_name(f"{target.name}.{uuid.uuid4().hex[:8]}.part")
    try:
        _check_header(csv_path, file, lang)
        with duck.connect() as connection:
            # One thread: the host has one vCPU. Measured 2026-11-29 on the 99 MB occurrence
            # file under a 256 MB memory limit: one thread 1.6 s and +180 MB of peak memory,
            # two threads 1.8 to 2.7 s and +197 MB.
            connection.execute("SET threads=1")
            connection.execute(_convert_sql(file, csv_path, sink))
        sink.replace(target)
    except UpstreamError:
        raise
    except Exception as exc:
        raise lang_error(
            UpstreamUnavailable,
            lang,
            f"tc_cadors: {file.url} was downloaded but could not be converted to Parquet "
            f"({exc}). Nothing of it was kept: call again and it is downloaded and converted "
            "again.",
            f"tc_cadors : {file.url} a été téléchargé mais n'a pas pu être converti en Parquet "
            f"({exc}). Rien n'en a été conservé : relancez l'appel et il sera téléchargé et "
            "converti de nouveau.",
        ) from exc
    finally:
        csv_path.unlink(missing_ok=True)
        sink.unlink(missing_ok=True)


async def _convert_alone(file: CadorsFile, part: Path, target: Path, lang: str) -> None:
    """The conversion in a pool thread, with every query slot held while it runs."""
    async with exclusive():
        await run_in_pool(_convert, file, part, target, lang)


def _consume(future: asyncio.Future[None]) -> None:
    # A conversion whose caller was cancelled still ends here; its error is not unseen.
    if not future.cancelled():
        future.exception()


async def _build(
    file: CadorsFile,
    remote: Remote,
    deadline: float,
    lang: str,
    pending: list[asyncio.Future[None]],
) -> Local:
    root = cache_dir()
    # A part file belongs to the process that fills it, named by a random token: two
    # servers sharing a folder (two desktop clients, two containers on one volume) never
    # append to one file. Resuming works within a process.
    part = root / f"{file.key}__{remote.digest}.{_TOKEN}.csv.part"
    target = root / f"{file.key}__{remote.modified.strftime(_STAMP)}__{remote.digest}.parquet"
    try:
        root.mkdir(parents=True, exist_ok=True)
        for stale in root.glob(f"{file.key}__*.csv.part"):
            # Bytes of an earlier ETag belong to a file the host no longer serves. Only
            # this process's own are removed here; another's is its owner's to finish.
            info = _PART.match(stale.name)
            if stale != part and info is not None and info["token"] == _TOKEN:
                _remove(stale)
        await _download(file, remote, part, deadline, lang)
        if part.stat().st_size != remote.size:
            # Nothing but this process writes the part, so a size that is not the file's
            # means it was touched: converting it would build a wrong file.
            part.unlink(missing_ok=True)
            raise lang_error(
                UpstreamUnavailable,
                lang,
                f"tc_cadors: the downloaded part of {file.url} is not {remote.size:,} bytes; "
                "it is dropped. Call again and the file is downloaded again.",
                f"tc_cadors : la partie téléchargée de {file.url} ne fait pas "
                f"{fr_number(remote.size)} octets ; elle est écartée. Relancez l'appel et le "
                "fichier sera téléchargé de nouveau.",
            )
        # The conversion's thread cannot be cancelled, so the conversion is not either: a
        # cancelled call leaves it running, and `pending` lets _fetch keep the host lock
        # until it ends (a second conversion of the file would double the memory and race
        # on the CSV).
        conversion = asyncio.ensure_future(_convert_alone(file, part, target, lang))
        conversion.add_done_callback(_consume)
        pending.append(conversion)
        await upstream_wait.shared(conversion)
    except OSError as exc:
        raise lang_error(
            UpstreamUnavailable,
            lang,
            f"tc_cadors: the store folder {root} could not be written while loading "
            f"{file.url} ({exc}).",
            f"tc_cadors : le dossier {root} n'a pas pu être écrit pendant le chargement de "
            f"{file.url} ({exc}).",
        ) from exc
    return Local(target, remote.digest, remote.modified)


def _release_when_done(lock: asyncio.Lock, pending: list[asyncio.Future[None]]) -> None:
    """Release the host lock now, or when the conversion a cancelled call left ends."""
    running = [future for future in pending if not future.done()]
    if running:
        running[0].add_done_callback(lambda _: lock.release())
    else:
        lock.release()


async def _fetch(file: CadorsFile, remote: Remote, deadline: float, lang: str) -> Local | None:
    """Build one file under the host lock; None when the host replaced it meanwhile."""
    lock = _HOST_LOCK.get()
    try:
        async with asyncio.timeout(max(deadline - _now(), 0.0)):
            await lock.acquire()
    except TimeoutError:
        raise _out_of_time(file, lang) from None
    pending: list[asyncio.Future[None]] = []
    try:
        # Another call may have built it while this one waited for the lock.
        built = _matching(file.key, remote.digest)
        if built is not None:
            return built
        try:
            return await _build(file, remote, deadline, lang, pending)
        except _Replaced:
            return None
    finally:
        _release_when_done(lock, pending)


# --- one call's view of the host -------------------------------------------------------


async def _remote_state(
    files: list[CadorsFile], deadline: float, lang: str, *, force: bool
) -> tuple[dict[str, Remote], dict[str, Local]]:
    """The host's answer for each file, except the copies found current within the hour."""
    remote: dict[str, Remote] = {}
    fresh: dict[str, Local] = {}
    for file in files:
        local = None if force else _fresh(file.key)
        if local is None:
            remote[file.key] = await _head(file, deadline, lang)
        else:
            fresh[file.key] = local
    stamps = [item.modified for item in remote.values()]
    stamps.extend(local.modified for local in fresh.values())
    if fresh and not _joinable(stamps):
        # A copy taken on trust is from another build than a file the host just
        # described: it may be the stale one, so the host is asked about it too.
        for file in files:
            if file.key in fresh:
                remote[file.key] = await _head(file, deadline, lang)
        fresh = {}
        stamps = [item.modified for item in remote.values()]
    if not _joinable(stamps):
        names = ", ".join(file.key for file in files)
        raise lang_error(
            _Mixed,
            lang,
            f"tc_cadors: Transport Canada is replacing its files (the {names} files are not "
            "from one daily build yet). Call again in a few minutes.",
            f"tc_cadors : Transports Canada remplace ses fichiers (les fichiers {names} ne "
            "sont pas encore de la même version quotidienne). Relancez l'appel dans quelques "
            "minutes.",
        )
    return remote, fresh


@counted_once
async def _load(files: list[CadorsFile], deadline: float, lang: str) -> Store:
    global _unchecked
    # The requests of a load are not what reproduce_code is asking about: a throwaway
    # list takes them in place of the caller's, whose script reads the file URL.
    with recording():
        if _unchecked is not None and _now() < _unchecked[0]:
            # The host could not be asked a moment ago: do not wait for it again.
            held = _held(files, lang, _unchecked[1])
            if held is not None:
                return held
        downloaded = False
        for attempt in range(constants.MAX_ROUNDS):
            try:
                remote, fresh = await _remote_state(files, deadline, lang, force=attempt > 0)
            except FileTooLarge:
                raise
            except (UpstreamError, UpstreamUnavailable) as exc:
                held = _held(files, lang, str(exc))
                if held is None:
                    raise
                if not isinstance(exc, _Mixed):
                    _unchecked = (_now() + constants.FAILED_CHECK_SECONDS, str(exc))
                return held
            _unchecked = None
            found: dict[str, Local] = dict(fresh)
            replaced = False
            for file in files:
                if file.key in found:
                    continue
                local = _matching(file.key, remote[file.key].digest)
                if local is None:
                    try:
                        local = await _fetch(file, remote[file.key], deadline, lang)
                    except UpstreamUnavailable:
                        # Out of time, or the download cannot resume: what is downloaded
                        # is kept for the next call, and a complete earlier build answers.
                        held = _held(files, lang, None)
                        if held is None:
                            raise
                        return held
                    if local is None:
                        replaced = True
                        break
                    downloaded = True
                found[file.key] = local
            if replaced:
                continue
            now = _now()
            for key in remote:
                _verified[key] = (now, found[key].digest)
            _prune(
                (local.path for local in found.values()),
                {key: local.digest for key, local in found.items()},
            )
            return _store(
                {file.key: found[file.key] for file in files}, cached=not downloaded, lang=lang
            )
        names = ", ".join(file.key for file in files)
        raise lang_error(
            UpstreamUnavailable,
            lang,
            f"tc_cadors: Transport Canada replaced its files {constants.MAX_ROUNDS} times while "
            f"the {names} files were being loaded. Call again in a few minutes.",
            f"tc_cadors : Transports Canada a remplacé ses fichiers {constants.MAX_ROUNDS} fois "
            f"pendant le chargement des fichiers {names}. Relancez l'appel dans quelques minutes.",
        )


async def load(files: list[CadorsFile], deadline: float, lang: str = "en") -> Store:
    """The Parquet copies of `files`, all of one build, downloading what is missing.

    Raises UpstreamUnavailable naming the file when the download cannot finish within
    the deadline and no complete earlier build is on disk to answer (the next call
    resumes the download), and never returns part of a file.
    """
    store = _from_fresh(files, lang)
    if store is not None:
        return store
    # A task of its own: it shares nothing with the caller's recording() and ends with
    # the caller if the caller is cancelled (awaiting a task forwards the cancel).
    return await asyncio.create_task(_load(files, deadline, lang))
