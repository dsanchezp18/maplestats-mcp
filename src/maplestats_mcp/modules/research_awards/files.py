"""The file list and the readers: CSV from disk copies, CIHR workbooks sheet by sheet.

An NSERC year is up to 56.6 MB, over the 40 MB file cap (shared/csv_files.py), and its
server sends about 330 KB/s per connection, so a year takes about 170 s to read. store.py
brings each CSV file to disk one 2 MB request at a time (the servers refuse parallel
ranges), resuming across calls; this module parses the complete file from disk in blocks,
off the event loop. A record is cut out, reduced to the compact layouts.Award (no
application summary, which is two thirds of the bytes) and dropped. Each record's byte span
is kept, so a summary is read later from the same file on disk. Nothing over a block and a
record is ever held.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import quote, urlsplit, urlunsplit

import httpx

from maplestats_mcp.modules.research_awards import constants, layouts, records, store, text
from maplestats_mcp.modules.research_awards.layouts import Award, TeamRow
from maplestats_mcp.shared import csv_files, file_download, xlsx_sheets
from maplestats_mcp.shared.cache import cached_fetch, forget
from maplestats_mcp.shared.envelope import raise_localized
from maplestats_mcp.shared.errors import NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import check_deadline, run_parse
from maplestats_mcp.shared.http import api_get
from maplestats_mcp.shared.json_utils import list_or_empty
from maplestats_mcp.shared.rate_limiter import TokenBucket, get_limiter


def _catalogue_limiter() -> TokenBucket:
    return get_limiter(constants.CATALOGUE_LIMITER, 1.0, 3.0)


# Catalogue -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Entry:
    council: str
    fiscal_year: int | None
    kind: str
    name_en: str
    name_fr: str
    url: str
    format: str
    size: int | None
    modified: str | None
    in_year: bool = False
    quarter: int = 0


_YEAR_NAME = re.compile(r"\s*(\d{4})\s+(.+)")
_CIHR_YEAR = re.compile(r"(\d{4})-(\d{2})(?:\s+Q(\d))?")


def normalize_url(url: str) -> str:
    """https, SSHRC's current host, and the path percent-encoded.

    The portal lists some SSHRC links as http and all of them on the old host,
    and one file name has spaces ("Open Data_FY 2015-16_...").
    """
    parts = urlsplit(url.strip())
    host = parts.netloc.lower()
    if host == constants.SSHRC_OLD_HOST:
        host = constants.SSHRC_HOST
    return urlunsplit(("https", host, quote(parts.path, safe="/()%-._~"), "", ""))


def _csv_kind(rest: str) -> str | None:
    folded = text.fold(rest)
    if "co app" in folded:
        return "co_applicants"
    if "partner" in folded:
        return "partners"
    if "award" in folded or "payment" in folded:
        return "awards"
    return None


def _entry(council: str, resource: dict[str, Any]) -> Entry | None:
    name_en = " ".join(str(resource.get("name") or "").split())
    translated = resource.get("name_translated")
    name_fr = name_en
    if isinstance(translated, dict):
        name_en = " ".join(str(translated.get("en") or name_en).split())
        name_fr = " ".join(str(translated.get("fr") or name_en).split())
    raw_url = str(resource.get("url") or "")
    if not raw_url:
        return None
    url = normalize_url(raw_url)
    host = urlsplit(url).netloc
    size = resource.get("size")
    common = {
        "council": council,
        "name_en": name_en,
        "name_fr": name_fr,
        "url": url,
        "format": str(resource.get("format") or "").upper(),
        "size": size if isinstance(size, int) and size > 0 else None,
        "modified": str(resource.get("last_modified") or resource.get("created") or "") or None,
    }
    if council == "cihr":
        if host not in constants.XLSX_HOSTS:
            return None
        folded = text.fold(name_en)
        if "archive" in folded:
            return Entry(fiscal_year=None, kind="archive", **common)
        match = _CIHR_YEAR.search(name_en)
        if match is None:
            return Entry(fiscal_year=None, kind="definitions", **common)
        quarter = int(match.group(3) or 0)
        return Entry(
            fiscal_year=int(match.group(1)),
            kind="workbook",
            in_year=quarter > 0,
            quarter=quarter,
            **common,
        )
    if host not in constants.CSV_HOSTS:
        return None
    match = _YEAR_NAME.match(name_en)
    if match is None:
        return Entry(fiscal_year=None, kind="definitions", **common)
    kind = _csv_kind(match.group(2))
    if kind is None:
        return None
    return Entry(fiscal_year=int(match.group(1)), kind=kind, **common)


async def _package(council: str, lang: str) -> list[Entry]:
    await _catalogue_limiter().acquire()
    url = constants.CKAN_PACKAGE_SHOW
    try:
        payload = await api_get(url, params={"id": constants.DATASET_IDS[council]}, timeout=45.0)
    except httpx.HTTPStatusError as exc:
        raise_localized(
            UpstreamError,
            f"open.canada.ca answered HTTP {exc.response.status_code} for the {council.upper()} "
            "file list.",
            f"open.canada.ca a répondu HTTP {exc.response.status_code} pour la liste des "
            f"fichiers ({council.upper()}).",
            lang,
        )
    except httpx.HTTPError as exc:
        raise_localized(
            UpstreamUnavailable,
            f"open.canada.ca did not answer for the {council.upper()} file list "
            f"({type(exc).__name__}).",
            f"open.canada.ca n'a pas répondu pour la liste des fichiers ({council.upper()}, "
            f"{type(exc).__name__}).",
            lang,
        )
    result = payload.get("result") if isinstance(payload, dict) else None
    resources = list_or_empty(result, "resources") if isinstance(result, dict) else []
    entries = [e for e in (_entry(council, r) for r in resources if isinstance(r, dict)) if e]
    # An error envelope or a record emptied of its files must not be cached as "no files".
    if not (isinstance(payload, dict) and payload.get("success")) or not any(
        e.kind in ("awards", "workbook") for e in entries
    ):
        raise_localized(
            UpstreamError,
            f"open.canada.ca returned no award files for the {council.upper()} record.",
            f"open.canada.ca n'a renvoyé aucun fichier d'octrois pour le jeu ({council.upper()}).",
            lang,
        )
    return entries


async def catalogue(lang: str = "en", deadline: float | None = None) -> tuple[list[Entry], bool]:
    """Every listed file of the three councils, cached six hours, within the call's deadline."""
    deadline = store.new_deadline() if deadline is None else deadline

    async def fetch() -> list[Entry]:
        entries: list[Entry] = []
        for council in constants.COUNCILS:
            entries.extend(await _package(council, lang))
        return entries

    try:
        async with asyncio.timeout(max(store.left(deadline), 0.0)):
            return await cached_fetch("research_awards:catalogue", constants.CATALOGUE_TTL, fetch)
    except TimeoutError:
        raise_localized(
            UpstreamUnavailable,
            "open.canada.ca did not answer with the councils' file list within the "
            f"{store.budget_seconds():.0f} s one call may spend reading files. Repeat the call.",
            "open.canada.ca n'a pas fourni la liste des fichiers des conseils dans les "
            f"{store.budget_seconds():.0f} s accordées à un appel pour lire des fichiers. "
            "Répétez l'appel.",
            lang,
        )


def award_entries(entries: Sequence[Entry]) -> dict[tuple[str, int], Entry]:
    """The file search reads for each council-year: a full year before a quarterly one."""
    chosen: dict[tuple[str, int], Entry] = {}
    for entry in entries:
        if entry.kind not in ("awards", "workbook") or entry.fiscal_year is None:
            continue
        key = (entry.council, entry.fiscal_year)
        current = chosen.get(key)
        if current is None or (entry.in_year, -entry.quarter) < (current.in_year, -current.quarter):
            chosen[key] = entry
    return chosen


# CSV files from disk -----------------------------------------------------------------


@dataclass(slots=True)
class Loaded:
    awards: list[Award]
    url: str
    size: int | None
    last_modified: str | None
    in_year: bool = False
    header: layouts.Header | None = None
    # The complete file on disk the rows were cut from (CSV councils): csv_summary reads a
    # row's bytes from it. The name carries the file's version, so a replaced file is gone.
    path: Path | None = None


def _bad_header(url: str, lang: str) -> NoReturn:
    raise_localized(
        UpstreamError,
        f"{url} does not have the expected columns; the council may have changed the file.",
        f"{url} n'a pas les colonnes attendues ; le conseil a peut-être modifié le fichier.",
        lang,
    )


def _read_file[T](
    path: Path,
    url: str,
    lang: str,
    *,
    row: Callable[[layouts.Header, list[str], int, int], T | None],
    wanted: Callable[[layouts.Header], bool],
) -> tuple[layouts.Header | None, list[T]]:
    """The header and every row of a CSV file on disk (runs in the parsing pool)."""
    header: layouts.Header | None = None
    rows: list[T] = []
    for count, (first, last, raw) in enumerate(records.iter_records(path, url, lang)):
        if count % 500 == 0:
            check_deadline()
        fields = records.parse_record(raw, url, first, lang)
        if header is None:
            header = layouts.Header(fields)
            if not wanted(header):
                _bad_header(url, lang)
        elif (item := row(header, fields, first, last)) is not None:
            rows.append(item)
    return header, rows


def parse_csv_awards(local: store.Local, entry: Entry, lang: str) -> Loaded:
    """One NSERC or SSHRC year's payment rows, from the complete file on disk."""
    build = layouts.nserc_award if entry.council == "nserc" else layouts.sshrc_award
    required = layouts.NSERC_AWARD_KEYS if entry.council == "nserc" else layouts.SSHRC_AWARD_KEYS

    def award_row(header: layouts.Header, fields: list[str], first: int, last: int) -> Award | None:
        award = build(header, fields, entry.fiscal_year or 0)
        if award is not None:
            award.locator = (first, last)
        return award

    header, rows = _read_file(
        local.path,
        entry.url,
        lang,
        row=award_row,
        wanted=lambda found: all(found.has(key) for key in required),
    )
    if not rows:
        _bad_header(entry.url, lang)
    return Loaded(rows, entry.url, local.size, local.modified, header=header, path=local.path)


def parse_csv_team(local: store.Local, url: str, lang: str) -> list[TeamRow]:
    """Every row of a co-applicant or partner file, from the complete file on disk."""
    _, rows = _read_file(
        local.path,
        url,
        lang,
        row=lambda header, fields, _first, _last: layouts.team_row(header, fields),
        wanted=lambda header: header.has("applicationid", "cle"),
    )
    return rows


def _awards_key(url: str) -> str:
    return f"research_awards:awards:{url}"


async def parse_within[T](
    deadline: float, url: str, lang: str, func: Callable[..., T], *args: Any
) -> T:
    """Run a parser in the parsing pool, within the time left before the tool timeout.

    run_parse has a budget of its own (MAPLE_PARSE_TIMEOUT_SECONDS) that knows nothing of the
    call's: a parse that starts late would run past the tool timeout, which then reports a
    timeout that blames the request instead of the file. The worker thread cannot be stopped
    here; it ends at run_parse's own budget.
    """
    limit = store.parse_deadline(deadline) - time.monotonic()
    try:
        async with asyncio.timeout(max(limit, 0.0)):
            return await run_parse(func, *args)
    except TimeoutError:
        raise_localized(
            UpstreamUnavailable,
            f"Reading the rows of {url} was still under way when the time left before the tool "
            "timeout ran out. The file is kept on disk: repeat the call (it is read again from "
            "disk, without a new download).",
            f"La lecture des lignes de {url} n'était pas terminée quand le temps restant avant "
            "le délai de l'outil s'est écoulé. Le fichier est conservé sur disque : répétez "
            "l'appel (il est relu depuis le disque, sans nouveau téléchargement).",
            lang,
        )


async def csv_summary(loaded: Loaded, award: Award, lang: str) -> str | None:
    """The application summary of one NSERC row, read from its bytes in the file on disk."""
    if loaded.header is None or loaded.path is None or not isinstance(award.locator, tuple):
        return None
    if not loaded.header.has("applicationsummary"):
        return None
    start, end = award.locator

    def changed() -> NoReturn:
        # The rows' byte spans belong to a file that is gone: the next search reads it again.
        forget(_awards_key(loaded.url))
        raise_localized(
            UpstreamError,
            f"{loaded.url} changed since it was read; repeat the search.",
            f"{loaded.url} a changé depuis sa lecture ; relancez la recherche.",
            lang,
        )

    try:
        raw = store.read_span(loaded.path, start, end)
        # The summaries are being used: the file is not one to remove first.
        store.touch(loaded.path)
    except OSError:
        # The file was replaced and removed, or the folder was cleared.
        changed()
    fields = records.parse_record(raw, loaded.url, start, lang)
    if loaded.header.get(fields, "applicationid") != award.award_id:
        changed()
    return loaded.header.get(fields, "applicationsummary") or None


# CIHR workbooks --------------------------------------------------------------------


async def workbook_bytes(entry: Entry, lang: str, deadline: float) -> bytes:
    """A CIHR workbook (3 to 12.6 MB, one GET under the 40 MB cap), one request at a time.

    The portal answers 302 to a signed blob URL, which the shared downloader follows within
    its host allow-list, so the workbook is not read by range: a dropped connection repeats
    the GET from byte 0 (its three attempts), as for every downloaded file, which costs
    seconds at the blob host's speed (12 MB in 13 s, live 2026-11-29). It takes the host's
    turn and is bounded by the call's deadline like every other request.
    """

    async def fetch() -> file_download.Downloaded:
        async with store.host_turn(entry.url, deadline, lang):
            downloaded = await file_download.download(
                entry.url,
                allow_host=lambda host: host in constants.XLSX_HOSTS,
                limiter_for=store.limiter,
                max_bytes=csv_files.MAX_FILE_BYTES,
                context="research_awards",
            )
        # An XLSX file is a ZIP archive; a web page served with HTTP 200 is not kept.
        if not downloaded.body.startswith(b"PK"):
            raise_localized(
                UpstreamError,
                f"{entry.url} did not return an Excel workbook.",
                f"{entry.url} n'a pas renvoyé de classeur Excel.",
                lang,
            )
        return downloaded

    try:
        async with asyncio.timeout(max(store.left(deadline), 0.0)):
            downloaded, _ = await file_download.cached_download(
                file_download.cache_key(entry.url), constants.XLSX_BYTES_TTL, fetch
            )
    except TimeoutError:
        store.out_of_time(entry.url, lang)
    return downloaded.body


def _sheets(body: bytes) -> list[tuple[layouts.CihrHeader, Any]]:
    workbook = xlsx_sheets.open_workbook(body)
    found = []
    for sheet in workbook.worksheets:
        first = next(sheet.iter_rows(values_only=True, max_row=1), None)
        if first:
            found.append((layouts.CihrHeader(first), sheet))
    return found


def _data_rows(sheet: Any) -> Any:
    for number, row in enumerate(sheet.iter_rows(values_only=True, min_row=2), start=2):
        if number % 500 == 0:
            check_deadline()
        yield number, row


def parse_cihr_awards(body: bytes, file_year: int) -> list[Award]:
    sheets = _sheets(body)
    institutions: dict[str, tuple[layouts.Pair, str | None]] = {}
    for header, sheet in sheets:
        if header.has("institutioncode") and header.has("institutionprovinceabbrev"):
            for _, row in _data_rows(sheet):
                found = layouts.cihr_institution(header, row)
                if found:
                    institutions[found[0]] = found[1]
    awards: list[Award] = []
    for header, sheet in sheets:
        if all(header.has(key) for key in layouts.CIHR_AWARD_KEYS):
            for number, row in _data_rows(sheet):
                award = layouts.cihr_award(header, row, file_year, number, institutions)
                if award is not None:
                    awards.append(award)
    return awards


def parse_cihr_team(body: bytes) -> tuple[list[TeamRow], list[TeamRow]]:
    members: list[TeamRow] = []
    partners: list[TeamRow] = []
    for header, sheet in _sheets(body):
        if header.has("rolecode") and header.has("fundingreferencenumber"):
            members.extend(
                r for _, row in _data_rows(sheet) if (r := layouts.cihr_team(header, row))
            )
        elif header.has("partnerinstitutioncode"):
            partners.extend(
                r for _, row in _data_rows(sheet) if (r := layouts.cihr_partner(header, row))
            )
    return members, partners


def parse_cihr_abstracts(body: bytes, wanted: dict[int, str]) -> dict[int, str]:
    """Abstracts of the given worksheet rows (row number -> expected award id)."""
    found: dict[int, str] = {}
    last = max(wanted, default=0)
    for header, sheet in _sheets(body):
        if not all(header.has(key) for key in layouts.CIHR_AWARD_KEYS):
            continue
        for number, row in _data_rows(sheet):
            if number > last:
                break
            if wanted.get(number) == header.get(row, "fundingreferencenumber"):
                found[number] = header.get(row, "applicationabstract")
    return found


# Cached loads ----------------------------------------------------------------------


async def load_awards(
    entry: Entry, lang: str = "en", deadline: float | None = None
) -> tuple[Loaded, bool]:
    """One council-year's payment rows, cached twelve hours; a failed or empty read is not.

    The file is brought to disk by store.ensure and parsed from there, so a result dropped
    from the cache is rebuilt from the disk copy without a request but the one-byte check.
    """
    deadline = store.new_deadline() if deadline is None else deadline

    async def fetch() -> Loaded:
        if entry.council != "cihr":
            local = await store.ensure(entry.url, deadline, lang)
            return await parse_within(
                deadline, entry.url, lang, parse_csv_awards, local, entry, lang
            )
        body = await workbook_bytes(entry, lang, deadline)
        awards = await parse_within(
            deadline, entry.url, lang, parse_cihr_awards, body, entry.fiscal_year or 0
        )
        if not awards:
            _bad_header(entry.url, lang)
        return Loaded(awards, entry.url, len(body), entry.modified, in_year=entry.in_year)

    return await cached_fetch(_awards_key(entry.url), constants.FILE_TTL, fetch)


Team = tuple[dict[str, list[TeamRow]], dict[str, list[TeamRow]], list[str]]


def _by_key(rows: list[TeamRow]) -> dict[str, list[TeamRow]]:
    grouped: dict[str, list[TeamRow]] = {}
    for row in rows:
        grouped.setdefault(row.link_key, []).append(row)
    return grouped


async def load_team(
    council: str,
    fiscal_year: int,
    entries: Sequence[Entry],
    lang: str = "en",
    deadline: float | None = None,
) -> Team:
    """(co-applicants by key, partners by key, kinds with no file) for one council-year."""
    deadline = store.new_deadline() if deadline is None else deadline
    if council == "cihr":

        async def fetch_workbook() -> tuple[dict[str, list[TeamRow]], dict[str, list[TeamRow]]]:
            entry = award_entries(entries).get((council, fiscal_year))
            if entry is None:
                raise_localized(
                    NotFound,
                    f"No CIHR workbook is listed for {text.fiscal_label(fiscal_year)}.",
                    f"Aucun classeur des IRSC n'est listé pour {text.fiscal_label(fiscal_year)}.",
                    lang,
                )
            body = await workbook_bytes(entry, lang, deadline)
            members, partners = await parse_within(deadline, entry.url, lang, parse_cihr_team, body)
            return _by_key(members), _by_key(partners)

        (members, partners), _ = await cached_fetch(
            f"research_awards:team:cihr:{fiscal_year}", constants.FILE_TTL, fetch_workbook
        )
        return members, partners, []
    missing: list[str] = []
    loaded: dict[str, dict[str, list[TeamRow]]] = {"co_applicants": {}, "partners": {}}
    for kind in loaded:
        entry = next(
            (
                e
                for e in entries
                if e.council == council and e.fiscal_year == fiscal_year and e.kind == kind
            ),
            None,
        )
        if entry is None:
            missing.append(kind)
            continue

        async def fetch_file(url: str = entry.url) -> dict[str, list[TeamRow]]:
            local = await store.ensure(url, deadline, lang)
            rows = await parse_within(deadline, url, lang, parse_csv_team, local, url, lang)
            return _by_key(rows)

        try:
            # Each file is cached on its own: an answer of 404 raises here, so it is never
            # kept for twelve hours as "no file" (NSERC's 1992 co-applicant file does answer
            # 404 and is asked about again with each call, one one-byte request).
            loaded[kind], _ = await cached_fetch(
                f"research_awards:team:{entry.url}", constants.FILE_TTL, fetch_file
            )
        except NotFound:
            missing.append(kind)
    return loaded["co_applicants"], loaded["partners"], missing


async def probe(
    url: str, lang: str = "en", deadline: float | None = None
) -> tuple[int | None, str | None]:
    """(size, Last-Modified) of a CSV file from a one-byte range request, cached six hours."""
    deadline = store.new_deadline() if deadline is None else deadline

    async def fetch() -> tuple[int | None, str | None]:
        remote = await store.probe(url, deadline, lang)
        return remote.size, remote.modified

    data, _ = await cached_fetch(f"research_awards:probe:{url}", constants.CATALOGUE_TTL, fetch)
    return data
