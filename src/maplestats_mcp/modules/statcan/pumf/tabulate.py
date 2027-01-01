"""Weighted tables from PUMF microdata, computed server-side with DuckDB.

The data file is downloaded once into config.get_pumf_cache_dir() and
extracted from its ZIP; later calls reuse it. A download that outlives
the tool timeout keeps running in the background (asyncio.shield), so a
retry finds it finished rather than starting over.

CSV members are read as text with a header; fixed-width members (.dat,
.txt) are read one line per row and sliced with the codebook's column
positions. Everything is read as VARCHAR and cast explicitly, so a code
like "02" and the number 2 compare correctly. A ZIP with neither has its
SAS, SPSS or Stata file converted once to such a CSV (statfiles.py).

Standard errors come from the survey's own documented method where it has
been checked against the user guide (VARIANCE_METHODS): replicate weights
shipped with the file (Census, EICS, CSWC) or, for the LFS, which ships
none, the calibrated Poisson bootstrap its guide prescribes, generated here.
Other PUMFs get none, and results say so.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import re
import uuid
import zipfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

import httpx

from maplestats_mcp import config
from maplestats_mcp.modules.statcan.lang import say, use_lang
from maplestats_mcp.modules.statcan.pumf import (
    borealis_files,
    client,
    codebooks,
    constants,
    statfiles,
)
from maplestats_mcp.modules.statcan.pumf.schemas import (
    PumfVariable,
    TableCell,
    TableGroup,
    WeightedTable,
)
from maplestats_mcp.shared import duck, remote_zip, upstream_wait
from maplestats_mcp.shared.capped_io import FileTooLarge, check_size, copy_capped
from maplestats_mcp.shared.envelope import make_provenance
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import run_in_pool, run_tabulation
from maplestats_mcp.shared.http import new_client, request_headers
from maplestats_mcp.shared.i18n import fr_number

Statistic = Literal["total", "share", "mean", "median", "quantile"]
_QUANTILES = ("median", "quantile")

_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_DATA_EXT = (".csv", ".dat", ".txt", *statfiles.EXTENSIONS)
_NOT_DATA = ("bsw", "readme", "lisez", "layout", "frq", "codebook", "record", "_i.", "_o.")
_downloads: dict[str, asyncio.Task[Path]] = {}
# Each download takes up to the cache cap on disk and outlives its call, so
# without a limit a caller that lists many ZIPs could fill the disk.
_MAX_DOWNLOADS = 3
# Share of the tool time limit a call waits for one of those slots before saying the server
# is busy: what is left is for its own download, which in any case outlives the call.
_SLOT_WAIT_SHARE = 0.75
_client = new_client(timeout=600.0, follow_redirects=True)
# Every redirect hop is checked like shared/remote_zip.py's range reads of the
# same ZIPs: following any Location let a link hand the download to any host.
_client.event_hooks = {
    "request": _client.event_hooks["request"],
    "response": [*_client.event_hooks["response"], remote_zip.check_redirect_response],
}
_log = logging.getLogger(__name__)


async def _check_borealis_redirect(response: httpx.Response) -> None:
    """Borealis hands each download to its own storage host, a sister domain."""
    if response.is_redirect:
        target = response.request.url.join(response.headers.get("location", ""))
        if target.scheme == "https" and (target.host or "").endswith(".scholarsportal.info"):
            return
    await remote_zip.check_redirect_response(response)


_borealis_client = new_client(timeout=600.0, follow_redirects=True)
_borealis_client.event_hooks = {
    "request": _borealis_client.event_hooks["request"],
    "response": [*_borealis_client.event_hooks["response"], _check_borealis_redirect],
}


def _data_members(members: list[remote_zip.ZipMember]) -> list[remote_zip.ZipMember]:
    """The ZIP's microdata files, in the one format to read them in."""
    candidates = [
        m
        for m in members
        if m.name.lower().endswith(_DATA_EXT)
        and not any(marker in m.name.lower() for marker in _NOT_DATA)
        and m.size > 100_000
    ]
    # CSV first, then fixed-width text; a SAS, SPSS or Stata file only when the
    # ZIP has neither (CCPI 34-25-0001), since it must be converted first.
    csvs = [m for m in candidates if m.name.lower().endswith(".csv")]
    text = [m for m in candidates if not statfiles.is_stat_file(m.name)]
    return csvs or text or candidates


def _pick_members(
    members: list[remote_zip.ZipMember], data_file: str | list[str] | None
) -> list[remote_zip.ZipMember]:
    """One file, or several to pool: a list of names, or "all" of the ZIP's CSV files."""
    if isinstance(data_file, list):
        picked = list(dict.fromkeys(_pick_member(members, name) for name in data_file))
        if not picked:
            return [_pick_member(members, None)]
    elif data_file and data_file.strip().lower() == "all":
        picked = sorted(_data_members(members), key=lambda m: m.name)
    else:
        return [_pick_member(members, data_file)]
    if len(picked) > 1 and not all(m.name.lower().endswith(".csv") for m in picked):
        raise InvalidInput(
            say("Only CSV files can be pooled.", "Seuls des fichiers CSV peuvent être regroupés.")
        )
    total = sum(m.size for m in picked)
    if total > config.get_pumf_cache_max_bytes():
        raise InvalidInput(
            say(
                f"The {len(picked)} files total {total / 1e6:,.0f} MB, more than this server "
                "keeps; pool fewer.",
                f"Les {len(picked)} fichiers totalisent {fr_number(total / 1e6)} Mo, plus que ce que "
                "ce serveur conserve ; regroupez-en moins.",
            )
        )
    return picked


def _pick_member(
    members: list[remote_zip.ZipMember], data_file: str | None
) -> remote_zip.ZipMember:
    files = [m for m in members if not m.name.endswith("/")]
    if data_file:
        wanted = data_file.strip().lower()
        for member in files:
            if member.name.lower() == wanted or member.name.lower().endswith("/" + wanted):
                return member
        raise InvalidInput(
            say(
                f"No file {data_file!r} in the ZIP; see statcan_pumf_list_zip.",
                f"Aucun fichier {data_file!r} dans le ZIP ; voir statcan_pumf_list_zip.",
            )
        )
    pool = _data_members(members)
    if len(pool) == 1:
        return pool[0]
    if not pool:
        raise NotFound(
            say(
                "No microdata file found in the ZIP; pass data_file (see statcan_pumf_list_zip).",
                "Aucun fichier de microdonnées trouvé dans le ZIP ; passez data_file (voir statcan_pumf_list_zip).",
            )
        )
    listing = ", ".join(f"{m.name} ({m.size / 1e6:.0f} MB)" for m in pool[:15])
    raise InvalidInput(
        say(
            f"The ZIP has several data files; pass data_file as one of: {listing}",
            f"Le ZIP contient plusieurs fichiers de données ; passez data_file parmi : {listing}",
        )
    )


def _enforce_cache_cap(root: Path, keep: Path, *also_keep: Path) -> None:
    """Remove the least recently used cached files until the cache fits its cap.

    Never removes `keep` (the file just written) or `also_keep` (other files
    this call is about to read), and never a `.part` file: that is another
    call's download in progress. A file that cannot be removed (Windows
    refuses while a reader has it open) or that vanishes mid-scan is logged
    and skipped, because failing to make room must not fail a call whose own
    data are already on disk.
    """
    protected = {keep, *also_keep}
    entries: list[tuple[float, int, Path]] = []
    for path in root.rglob("*"):
        if path.name.endswith(".part") or not path.is_file():
            continue
        try:
            info = path.stat()
        except OSError:
            continue
        entries.append((info.st_mtime, info.st_size, path))
    entries.sort(key=lambda entry: entry[0])
    total = sum(size for _, size, _ in entries)
    for _, size, path in entries:
        if total <= config.get_pumf_cache_max_bytes():
            break
        if path in protected:
            continue
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            _log.warning("PUMF cache: could not remove %s: %s", path.name, exc)
            continue
        total -= size


async def _download(
    url: str,
    wanted: list[tuple[remote_zip.ZipMember, Path]],
    also_keep: tuple[Path, ...] = (),
) -> Path:
    """Download the ZIP once and extract every (member, target) in `wanted`.

    Returns the first target. The archive is deleted once they are extracted.
    """
    target = wanted[0][1]
    for _, each in wanted:
        each.parent.mkdir(parents=True, exist_ok=True)
    zip_path = target.parent / "archive.zip.part"
    await _fetch(_client, url, zip_path)

    def extract() -> None:
        try:
            _extract(url, zip_path, wanted)
        finally:
            zip_path.unlink(missing_ok=True)
        _enforce_cache_cap(
            config.get_pumf_cache_dir(), target, *(each for _, each in wanted[1:]), *also_keep
        )

    await run_in_pool(extract)
    return target


async def _fetch(http: httpx.AsyncClient, url: str, zip_path: Path) -> None:
    try:
        async with http.stream("GET", url, headers=request_headers(url, None)) as response:
            response.raise_for_status()
            written = 0
            with zip_path.open("wb") as handle:
                async for chunk in response.aiter_bytes(1 << 20):
                    written += len(chunk)
                    check_size(written, config.get_pumf_cache_max_bytes(), url)
                    handle.write(chunk)
    except (FileTooLarge, UpstreamError):
        # UpstreamError: a redirect off the allowed hosts, refused by the hook.
        zip_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        zip_path.unlink(missing_ok=True)
        raise UpstreamUnavailable(
            say(
                f"statcan_pumf: download of {url} failed: {exc}",
                f"statcan_pumf : le téléchargement de {url} a échoué : {exc}",
            )
        ) from exc


def _extract(url: str, zip_path: Path, wanted: list[tuple[remote_zip.ZipMember, Path]]) -> None:
    try:
        with zipfile.ZipFile(zip_path) as archive:
            for member, each in wanted:
                # A name of its own: two calls may extract one member from a kept archive.
                part = each.with_name(f"{each.name}.{uuid.uuid4().hex[:8]}.part")
                try:
                    source = remote_zip.open_local_member(zip_path, archive, member.name)
                    with source, part.open("wb") as sink:
                        copy_capped(
                            source,
                            sink,
                            config.get_pumf_cache_max_bytes(),
                            f"{member.name} in {url}",
                        )
                    part.replace(each)
                finally:
                    part.unlink(missing_ok=True)
    except FileTooLarge:
        raise
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        raise UpstreamError(
            say(
                f"statcan_pumf: {url} could not be unpacked: {exc}",
                f"statcan_pumf : {url} n'a pas pu être décompressé : {exc}",
            )
        ) from exc


def _cache_slot(url: str, member: remote_zip.ZipMember) -> tuple[str, Path]:
    key = hashlib.sha1(f"{url}|{member.name}".encode()).hexdigest()[:16]
    return key, config.get_pumf_cache_dir() / key / Path(member.name).name


async def local_data_file(
    url: str,
    member: remote_zip.ZipMember,
    *,
    also_keep: tuple[Path, ...] = (),
    also_extract: tuple[remote_zip.ZipMember, ...] = (),
) -> Path:
    """The extracted member's path, downloading it first when it is not cached.

    `also_keep` names files the same call has already found and still needs,
    so making room for this download cannot evict them. `also_extract` names
    other members of the same ZIP the call will ask for next (EICS and CSWC
    bootstrap weights): when this member has to be downloaded, they are
    extracted from the same download, so the archive (hundreds of MB) is
    fetched once rather than once per member; the later call finds them cached.
    """
    key, target = _cache_slot(url, member)
    if target.exists():
        target.touch()
        return target
    if borealis_files.canonical_url(url):
        archive = await borealis_archive(url)
        target.parent.mkdir(parents=True, exist_ok=True)
        await run_in_pool(_extract, url, archive, [(member, target)])
        _enforce_cache_cap(config.get_pumf_cache_dir(), target, archive, *also_keep)
        return target
    task = await _download_slot(key)
    # Another call may have finished this very file while this one waited.
    if target.exists():
        return target
    if task is None:
        wanted = [(member, target)]
        extra_keys = []
        for extra in also_extract:
            extra_key, extra_target = _cache_slot(url, extra)
            running = _downloads.get(extra_key)
            # A member another download is already writing is left to it: two
            # tasks extracting to the same .part file would corrupt it.
            if extra_target.exists() or (running is not None and not running.done()):
                continue
            wanted.append((extra, extra_target))
            extra_keys.append(extra_key)
        task = asyncio.create_task(_download(url, wanted, also_keep))
        # Registered under every member it writes, so a concurrent call for
        # any of them joins this download instead of starting another.
        for each_key in (key, *extra_keys):
            _downloads[each_key] = task
    # shield: if the tool call times out, the download still finishes for a retry.
    # The task returns its first member; a call that joined it for another
    # member it writes wants its own target.
    await upstream_wait.shared(task)
    return target


async def _download_slot(key: str) -> asyncio.Task[Path] | None:
    """The running download of `key`, or None once there is room to start one.

    Waits for a slot rather than failing: a year of monthly files sent in parallel gave 21
    errors in one turn (issue #563).
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _SLOT_WAIT_SHARE * config.get_tool_timeout_seconds()
    while True:
        task = _downloads.get(key)
        if task is not None and not task.done():
            return task
        running = {each for each in _downloads.values() if not each.done()}
        if len(running) < _MAX_DOWNLOADS:
            return None
        left = deadline - loop.time()
        if left <= 0:
            raise UpstreamUnavailable(
                say(
                    f"statcan_pumf: server busy: {len(running)} other microdata files are still "
                    "downloading (the source is not down). Fix: make the same call again in "
                    'about a minute, or pool files in one call with data_file="all".',
                    f"statcan_pumf : serveur occupé : {len(running)} autres fichiers de "
                    "microdonnées sont en cours de téléchargement (la source n'est pas en "
                    "panne). Solution : refaites le même appel dans environ une minute, ou "
                    'regroupez les fichiers en un seul appel avec data_file="all".',
                )
            )
        waiting = asyncio.ensure_future(
            asyncio.wait(running, timeout=left, return_when=asyncio.FIRST_COMPLETED)
        )
        await upstream_wait.shared(waiting)


async def borealis_archive(url: str) -> Path:
    """A Borealis ZIP, downloaded once and kept, after its terms are checked."""
    await borealis_files.check(url)
    key = hashlib.sha1(url.encode()).hexdigest()[:16]
    target = config.get_pumf_cache_dir() / key / "archive.zip"
    if target.exists():
        target.touch()
        return target

    async def download() -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name("archive.zip.part")
        await _fetch(_borealis_client, url, part)
        part.replace(target)
        _enforce_cache_cap(config.get_pumf_cache_dir(), target)
        return target

    task = await _download_slot(key)
    if target.exists():
        return target
    if task is None:
        task = _downloads[key] = asyncio.create_task(download())
    return await upstream_wait.shared(task)


async def borealis_members(url: str) -> tuple[list[remote_zip.ZipMember], int, bool]:
    archive = await borealis_archive(url)

    def read() -> list[remote_zip.ZipMember]:
        try:
            with zipfile.ZipFile(archive) as opened:
                return [
                    remote_zip.ZipMember(
                        i.filename, i.compress_size, i.file_size, i.compress_type, i.header_offset
                    )
                    for i in opened.infolist()
                ]
        except (zipfile.BadZipFile, OSError) as exc:
            raise UpstreamError(
                say(
                    f"statcan_pumf: {url} is not a readable ZIP: {exc}",
                    f"statcan_pumf : {url} n'est pas un ZIP lisible : {exc}",
                )
            ) from exc

    return await run_in_pool(read), archive.stat().st_size, False


async def borealis_member(url: str, member: remote_zip.ZipMember) -> bytes:
    """A codebook file out of a kept Borealis ZIP, under remote_zip.read_member's 20 MB."""
    archive = await borealis_archive(url)

    def read() -> bytes:
        with (
            zipfile.ZipFile(archive) as opened,
            remote_zip.open_local_member(archive, opened, member.name) as source,
        ):
            data = source.read(20_000_001)
        check_size(len(data), 20_000_000, member.name)
        return data

    return await run_in_pool(read)


# Labels StatCan codebooks give the reserve codes of a numeric variable
# (9999996 "Valid skip", 99999999 "Not stated"). Seen in the LFS, CCHS and
# Census PUMF codebooks; a mean that kept them came out orders of magnitude
# too high, and filters (inclusion only) could not drop them. "Not available" (88888888 for
# an income) was missed until 2026-12-24.
_RESERVE_LABEL = re.compile(
    r"valid skip|not stated|not applicable|not available|unknown|don'?t know|do not know|refus|missing|"
    r"enchaînement valide|non déclaré|non indiqué|sans objet|non disponible|inconnue?|ne sait pas|refus|manquant",
    re.IGNORECASE,
)


def reserve_codes(variable: PumfVariable) -> list[float]:
    """Numeric codes the codebook labels as valid skip, not stated and the like."""
    codes: list[float] = []
    for value in variable.values:
        if not _RESERVE_LABEL.search(value.label or ""):
            continue
        try:
            codes.append(float(value.code))
        except ValueError:
            continue
    return codes


def unlabelled_reserve_codes(variable: PumfVariable) -> list[float]:
    """All 8s and all 9s across a wide field whose codebook labels no reserve code.

    The 2021 Census individuals file has 88888888 (not available) and 99999999 (not
    applicable: everyone under 15) in 20 income and dwelling value variables. Only its PDF
    guide says so, not the command files the codebook is read from, so mean total income
    came out near $20 million until 2026-12-25. Six columns or more: no real amount fills
    those with one digit in a file whose top values are masked.
    """
    if any(_RESERVE_LABEL.search(value.label or "") for value in variable.values):
        return []
    width = variable.width or 0
    return [float("8" * width), float("9" * width)] if 6 <= width <= 12 else []


def _fmt_code(code: float) -> str:
    return str(int(code)) if code.is_integer() else str(code)


def _labels(variable: PumfVariable) -> dict[str, str]:
    labels: dict[str, str] = {}
    for value in variable.values:
        labels[value.code] = value.label
        canon = _canon(value.code)
        if canon != value.code:
            labels.setdefault(canon, value.label)
    return labels


def _canon(code: str) -> str:
    """ "01" and "1.0" as "1"; anything else (text, "1.5") unchanged."""
    try:
        number = float(code)
    except ValueError:
        return code
    return str(int(number)) if math.isfinite(number) and number.is_integer() else code


@dataclass(frozen=True)
class DataSource:
    """One file to read: a CSV with a header, or fixed-width lines."""

    path: Path
    fixed_width: bool
    columns: dict[str, PumfVariable]
    # Further CSV files with the same header, pooled with `path`.
    extra: tuple[Path, ...] = ()

    @property
    def files(self) -> int:
        return 1 + len(self.extra)

    def weight(self, name: str) -> str:
        """A weight column as a number; over pooled files, its share of their average."""
        cast = f"TRY_CAST({name} AS DOUBLE)"
        return f"{cast} / {self.files}" if self.extra else cast

    def relation(self) -> str:
        literals = ["'" + str(p).replace("'", "''") + "'" for p in (self.path, *self.extra)]
        literal = f"[{', '.join(literals)}]" if self.extra else literals[0]
        if self.fixed_width:
            # One VARCHAR column per line: \x01 never occurs in StatCan's text files.
            return (
                f"read_csv({literal}, header = false, columns = {{'line': 'VARCHAR'}}, "
                "delim = '\x01', quote = '', escape = '', auto_detect = false)"
            )
        return f"read_csv({literal}, header = true, all_varchar = true, sample_size = -1)"

    def column(self, name: str) -> str:
        if self.fixed_width:
            var = self.columns[name]
            return f"TRIM(SUBSTR(line, {int(var.position or 0)}, {int(var.width or 0)}))"
        return f'TRIM("{name}")'

    def select(self, names: list[str], *, relation: str | None = None) -> str:
        columns = ", ".join(f'{self.column(n)} AS "{n}"' for n in names)
        return f"SELECT {columns} FROM {relation or self.relation()}"


_BLANK = ("", "blank")


def _conditions(
    col: Callable[[str], str],
    filters: dict[str, list[str]],
    statistic: Statistic,
    value_variable: str | None,
    exclude_values: list[float] | None,
) -> tuple[list[str], list[Any], str | None]:
    """WHERE clauses with their parameters, and the value expression of a mean or a sum."""
    where: list[str] = []
    params: list[Any] = []
    for name, codes in filters.items():
        # The LFS codebook writes an empty field as the code "blank" (not applicable).
        given = [c.strip() for c in codes if c.strip().lower() not in _BLANK]
        numeric = all(re.fullmatch(r"-?\d+(\.\d+)?", c) for c in given)
        placeholders = ", ".join("?" for _ in given)
        either: list[str] = []
        if given and numeric:
            either.append(f"TRY_CAST({col(name)} AS DOUBLE) IN ({placeholders})")
            params.extend(float(c) for c in given)
        elif given:
            either.append(f"{col(name)} IN ({placeholders})")
            params.extend(given)
        if len(given) < len(codes):
            either.append(f"COALESCE({col(name)}, '') = ''")
        where.append(f"({' OR '.join(either)})" if either else "FALSE")
    value_expr = None
    if statistic != "share" and value_variable:
        value_expr = f"TRY_CAST({col(value_variable)} AS DOUBLE)"
        where.append(f"{value_expr} IS NOT NULL")
        if exclude_values:
            placeholders = ", ".join("?" for _ in exclude_values)
            where.append(f"{value_expr} NOT IN ({placeholders})")
            params.extend(exclude_values)
    return where, params, value_expr


def _is_range(code: str) -> bool:
    """ "001-240" (months): the codebook's way to say which numbers a field holds."""
    return "-" in code[1:]


async def _unmatched_codes(
    source: DataSource, filters: dict[str, list[str]], by_name: dict[str, PumfVariable]
) -> list[str]:
    """Notes on filter codes that are in neither the codebook nor the file.

    Raises InvalidInput when the variable has a list of codes: PROV = "AB" gave an empty
    table with weighted_total 0, and "99" beside "48" was dropped without a word, until
    2026-12-26. The file is asked too, as codebooks do not list every code it holds.
    """
    asked: list[tuple[str, str]] = []
    for name, codes in filters.items():
        known = {_canon(v.code) for v in by_name[name].values if not _is_range(v.code)}
        given = dict.fromkeys(c.strip() for c in codes if c.strip().lower() not in _BLANK)
        asked += [(name, code) for code in given if _canon(code) not in known]
    if not asked:
        return []

    def col(name: str) -> str:
        return f'"{name}"'

    counts: list[str] = []
    params: list[Any] = []
    for name, code in asked:
        where, values, _ = _conditions(col, {name: [code]}, "share", None, None)
        counts.append(f"COUNT(*) FILTER (WHERE {where[0]})")
        params += values
    sql = f"SELECT {', '.join(counts)} FROM ({source.select(list(dict(asked)))})"
    found = await run_tabulation(_execute, lambda c: c.execute(sql, params).fetchone())
    notes: list[str] = []
    for (name, code), records in zip(asked, found, strict=True):
        if records:
            continue
        values = by_name[name].values
        coded = [
            v
            for v in values
            if v.code.strip().lower() not in _BLANK and not _RESERVE_LABEL.search(v.label or "")
        ]
        if coded and not any(_is_range(v.code) for v in coded):
            listing = "; ".join(f"{v.code} = {v.label}" for v in values)
            raise InvalidInput(
                say(
                    f"{code!r} is not a code of {name}, and no record of the file has it. "
                    f"Codes: {listing}.",
                    f"{code!r} n'est pas un code de {name}, et aucun enregistrement du fichier "
                    f"ne le contient. Codes : {listing}.",
                )
            )
        notes.append(
            say(
                f"No record of the file has {name} = {code}.",
                f"Aucun enregistrement du fichier n'a {name} = {code}.",
            )
        )
    return notes


def _execute[T](run: Callable[[Any], T]) -> T:
    """Run queries on a fresh DuckDB connection; a DuckDB error is the file's fault."""
    # DuckDB draws a terminal progress bar on long queries, on by default
    # (seen 2026-09-24 on the 1,000-replicate joins); over the stdio transport
    # anything printed to stdout corrupts the MCP stream and drops the client.
    # Imported on first use: duckdb takes ~0.5 s to import and only this tool
    # needs it, so server startup stays faster (2026-09-24).
    import duckdb

    try:
        with duck.connect() as connection:
            connection.execute("SET enable_progress_bar = false")
            # Each thread holds its own CSV buffers. Measured 2026-11-07 on 20 cores
            # with MAPLE_DUCKDB_MEMORY_LIMIT=384MB: the default threads ran out of
            # memory on the Census 2021 individuals file (16 replicate weights) and
            # the EICS 2024 bootstrap join; two threads finished both, at about
            # +400 MB and +215 MB of process memory, in about 80 s and 40 s (one
            # thread: 88 s and 74 s). The default ran out at 512MB too, on EICS.
            connection.execute("SET threads=2")
            return run(connection)
    except duckdb.Error as exc:
        # A ragged CSV row, a column the file does not have, or a bad join key
        # is a fault in the file, not in the caller's arguments.
        raise UpstreamError(
            say(
                f"statcan_pumf: the data file could not be tabulated: {exc}",
                f"statcan_pumf : le fichier de données n'a pas pu être tabulé : {exc}",
            )
        ) from exc


def _quantile_sql(source: str, groups: list[str], weight: str, q: float) -> str:
    """Per group, the smallest x whose cumulative weight reaches q of the group's total.

    `source` has one row per group and value. DuckDB's quantile functions take no weights.
    """
    by = f"PARTITION BY {', '.join(groups)} " if groups else ""
    listed = "".join(f"{g}, " for g in groups)
    over_total = f"PARTITION BY {', '.join(groups)}" if groups else ""
    return (
        f"SELECT {listed}MIN(x) FILTER (WHERE cum >= {q!r} * total * (1 - 1e-12)), MAX(total) "
        f"FROM (SELECT {listed}x, SUM({weight}) OVER ({by}ORDER BY x) AS cum, "
        f"SUM({weight}) OVER ({over_total}) AS total FROM {source}) AS ordered "
        f"WHERE total > 0" + (f" GROUP BY {', '.join(groups)}" if groups else "")
    )


def _run_query(
    main: DataSource,
    group_by: list[str],
    weights: list[str],
    statistic: Statistic,
    value_variable: str | None,
    filters: dict[str, list[str]],
    replicates: DataSource | None = None,
    id_variable: str | None = None,
    exclude_values: list[float] | None = None,
    quantile: float | None = None,
) -> tuple[list[tuple[Any, ...]], int, float]:
    """Rows of (group codes..., n, then numerator and denominator per weight).

    With `quantile`, the numerator is that weighted quantile of the value variable.

    The numerator is SUM(w * x) with a value variable (means, and totals of an
    amount), else SUM(w);
    the denominator is SUM(w) (used by means). weights[0] is the main
    weight; the rest are replicates, read from `replicates` (a separate
    bootstrap file joined on id_variable) when they are not in `main`.
    """
    from_main = [w for w in weights if w in main.columns or not replicates]
    from_replicates = [w for w in weights if w not in from_main]
    needed = list(
        dict.fromkeys(
            [*group_by, *filters, *([value_variable] if value_variable else []), *from_main]
        )
    )
    relation = (
        f"({main.select(needed + ([id_variable] if from_replicates and id_variable else []))}) AS m"
    )
    bootstrap_scan = None
    if from_replicates and replicates is not None and id_variable:
        bootstrap_scan = replicates.relation() if replicates.fixed_width else None
        projection = replicates.select(
            [id_variable, *from_replicates], relation="bootstrap_lines" if bootstrap_scan else None
        )
        relation += f' JOIN ({projection}) AS r ON m."{id_variable}" = r."{id_variable}"'

    def col(name: str) -> str:
        return f'"{name}"' if name not in (id_variable,) else f'm."{name}"'

    where, params, value_expr = _conditions(col, filters, statistic, value_variable, exclude_values)
    groups = [f"{col(name)} AS g{i}" for i, name in enumerate(group_by)]
    sums: list[str] = []
    for weight in weights:
        weight_expr = main.weight(col(weight))
        sums.append(f"SUM({weight_expr} * {value_expr})" if value_expr else f"SUM({weight_expr})")
        sums.append(f"SUM({weight_expr})")
    weight_expr = main.weight(col(weights[0]))
    group_list = ", ".join(f"g{i}" for i in range(len(group_by)))
    condition = f"WHERE {' AND '.join(where)} " if where else ""
    sql = f"SELECT {', '.join([*groups, 'COUNT(*) AS n', *sums])} FROM {relation} {condition}" + (
        f"GROUP BY {group_list} ORDER BY {group_list}" if group_by else ""
    )
    totals_sql = f"SELECT COUNT(*), SUM({weight_expr}) FROM {relation} {condition}"

    def quantiles(connection: Any) -> list[tuple[Any, ...]]:
        names = [f"g{i}" for i in range(len(group_by))]
        by_value = "".join(f"{g}, " for g in names)
        # One row per group and value, so each weight's window runs over a small table.
        weighted = ", ".join(f"SUM({main.weight(col(w))}) AS w{i}" for i, w in enumerate(weights))
        connection.execute(
            f"CREATE TEMP TABLE vals AS SELECT {''.join(g + ', ' for g in groups)}"
            f"{value_expr} AS x, COUNT(*) AS n, {weighted} FROM {relation} {condition}"
            f"GROUP BY {by_value}x",
            params,
        )
        counts = connection.execute(
            f"SELECT {by_value}SUM(n) FROM vals"
            + (f" GROUP BY {group_list} ORDER BY {group_list}" if group_by else "")
        ).fetchall()
        width = len(group_by)
        found: list[dict[tuple[Any, ...], tuple[Any, Any]]] = []
        for i in range(len(weights)):
            answer = connection.execute(_quantile_sql("vals", names, f"w{i}", quantile or 0.0))
            found.append({tuple(r[:width]): (r[width], r[width + 1]) for r in answer.fetchall()})
        return [
            (
                *row[:width],
                row[width] or 0,
                *(v for each in found for v in each.get(tuple(row[:width]), (None, None))),
            )
            for row in counts
        ]

    def run(connection: Any) -> tuple[list[tuple[Any, ...]], int, float]:
        if bootstrap_scan:
            # Scan the wide text file once. DuckDB can use the stored string statistics
            # when slicing each line at 1,000 different bootstrap-weight positions.
            connection.execute(
                f"CREATE TEMP TABLE bootstrap_lines AS SELECT * FROM {bootstrap_scan}"
            )
        if quantile is None:
            rows = connection.execute(sql, params).fetchall()
        else:
            rows = quantiles(connection)
        total_n, total_weight = connection.execute(totals_sql, params).fetchone() or (0, 0.0)
        return rows, int(total_n or 0), float(total_weight or 0.0)

    return _execute(run)


# Any fixed value: the replicates then come out the same on every call, so a
# retried or repeated table reports the same standard errors.
_POISSON_SEED = 123


def _poisson_sign(record: str, replicate: str) -> str:
    """+1 or -1 with probability 1/2, independently per record and replicate.

    The top bit of DuckDB's hash: its lowest bit is not independent across
    consecutive replicate numbers (correlation -0.21 between replicate b and
    b + 1 for the same record, measured 2026-11-08 on 2 million pairs); the
    top bit's correlations were all under 0.002 in absolute value.
    """
    return f"(CASE WHEN (hash({record}, {replicate}, {_POISSON_SEED}) >> 63) = 0 THEN 1.0 ELSE -1.0 END)"


def lfs_calibration_domain(col: Callable[[str], str]) -> str:
    """LFS PUMF User Guide 2025, Appendix B: province x age group x gender, 220 domains.

    Age groups as the guide's sample code builds them (Appendix D): AGE_6
    codes 1 and 2 (15-16, 17-19) on their own, AGE_12 codes 5-6 (35-44) and
    7-8 (45-54) merged, every other AGE_12 code as is (2 is 20-24).
    """

    def code(name: str) -> str:
        return f"TRY_CAST({col(name)} AS INTEGER)"

    age = (
        f"CASE WHEN {code('AGE_6')} IN (1, 2) THEN 'a' || {code('AGE_6')} "
        f"WHEN {code('AGE_12')} IN (5, 6) THEN '5' "
        f"WHEN {code('AGE_12')} IN (7, 8) THEN '7' "
        f"ELSE CAST({code('AGE_12')} AS VARCHAR) END"
    )
    return f"concat_ws('|', {code('PROV')}, {code('GENDER')}, {age})"


def _run_poisson_query(
    main: DataSource,
    group_by: list[str],
    weight: str,
    statistic: Statistic,
    value_variable: str | None,
    filters: dict[str, list[str]],
    method: VarianceMethod,
    exclude_values: list[float] | None = None,
    quantile: float | None = None,
) -> tuple[list[tuple[Any, ...]], int, float]:
    """Like _run_query, with replicate weights generated per the LFS PUMF guide.

    LFS PUMF User Guide 2025, section 6.1 and Appendix A1: for each record k
    and replicate b, a_bk = 1 + z_bk * sqrt(1 - 1/w_k) with z_bk = +1 or -1 at
    random (eq. 1), w_bk = a_bk * w_k (eq. 2), then w*_bk = w_bk * (sum of w
    in the record's calibration domain / sum of w_b in it) (eq. 3). The
    weights are calibrated on the whole file, before any filter, as the
    guide's sample code does. The rows come back in _run_query's layout, the
    replicates after the main weight, for VarianceMethod.standard_error.
    """
    replicates = method.generated_replicates
    id_variable = method.id_variable or ""
    domain_of = method.calibration_domain
    assert domain_of is not None and replicates > 0

    def col(name: str) -> str:
        return f'"{name}"'

    where, params, value_expr = _conditions(col, filters, statistic, value_variable, exclude_values)
    listed: list[str] = [
        *group_by,
        *filters,
        *([value_variable] if value_variable else []),
        weight,
        id_variable,
        *method.calibration_variables,
    ]
    needed = list(dict.fromkeys(listed))
    groups = [f"{col(name)} AS g{i}" for i, name in enumerate(group_by)]
    keep = " AND ".join(where) if where else "TRUE"
    base_sql = (
        f"CREATE TEMP TABLE base AS SELECT {''.join(g + ', ' for g in groups)}"
        f"TRY_CAST({col(id_variable)} AS BIGINT) AS rid, "
        f"TRY_CAST({col(weight)} AS DOUBLE) AS w, "
        f"{domain_of(col)} AS dom, "
        f"{value_expr or 'NULL'} AS x, ({keep}) AS keep "
        f"FROM ({main.select(needed)})"
    )
    # sqrt(1 - 1/w) is the guide's adjustment; GREATEST keeps a weight under 1
    # (none in the LFS) from making it NaN.
    boot = f"base.w * (1 + {_poisson_sign('base.rid', 'r.b')} * sqrt(GREATEST(0, 1 - 1 / base.w)))"
    replicates_sql = f"range(1, {replicates + 1}) AS r(b)"
    factor_sql = (
        "CREATE TEMP TABLE factor AS "
        f"WITH boot AS (SELECT base.dom, r.b, SUM({boot}) AS wb FROM base, {replicates_sql} "
        "GROUP BY base.dom, r.b), "
        "full_sample AS (SELECT dom, SUM(w) AS wd FROM base GROUP BY dom) "
        "SELECT boot.dom, boot.b, full_sample.wd / boot.wb AS f "
        "FROM boot JOIN full_sample ON boot.dom = full_sample.dom"
    )
    group_cols = [f"g{i}" for i in range(len(group_by))]
    group_list = ", ".join(group_cols)
    numerator = "x * w" if value_expr else "w"
    main_sql = (
        f"SELECT {', '.join([*group_cols, 'COUNT(*)', f'SUM({numerator})', 'SUM(w)'])} "
        "FROM base WHERE keep"
        + (f" GROUP BY {group_list} ORDER BY {group_list}" if group_by else "")
    )
    calibrated = f"{boot} * factor.f"
    replicate_numerator = f"base.x * {calibrated}" if value_expr else calibrated
    replicate_sql = (
        f"SELECT {', '.join([*(f'base.{g}' for g in group_cols), 'r.b'])}, "
        f"SUM({replicate_numerator}), SUM({calibrated}) "
        f"FROM base, {replicates_sql}, factor "
        "WHERE base.keep AND factor.dom = base.dom AND factor.b = r.b "
        f"GROUP BY {', '.join([*(f'base.{g}' for g in group_cols), 'r.b'])}"
    )
    totals_sql = "SELECT COUNT(*), SUM(w) FROM base WHERE keep"
    width = len(group_by)

    def replicate_quantiles(connection: Any) -> list[tuple[Any, ...]]:
        # 100 replicates at a time: all 1,000 by group and value would not fit in memory.
        columns = [f"base.{g}" for g in group_cols]
        out: list[tuple[Any, ...]] = []
        for low in range(1, replicates + 1, 100):
            batch = (
                f"(SELECT {''.join(c + ', ' for c in columns)}r.b AS b, base.x AS x, "
                f"SUM({calibrated}) AS wt "
                f"FROM base, range({low}, {min(low + 100, replicates + 1)}) AS r(b), factor "
                "WHERE base.keep AND factor.dom = base.dom AND factor.b = r.b "
                f"GROUP BY {''.join(c + ', ' for c in columns)}r.b, base.x) AS cells"
            )
            sql = _quantile_sql(batch, [*group_cols, "b"], "wt", quantile or 0.0)
            out += connection.execute(sql).fetchall()
        return out

    def run(connection: Any) -> tuple[list[tuple[Any, ...]], int, float]:
        connection.execute(base_sql, params)
        connection.execute(factor_sql)
        rows = connection.execute(main_sql).fetchall()
        if quantile is not None:
            cells = (
                f"(SELECT {''.join(g + ', ' for g in group_cols)}x, SUM(w) AS wt FROM base "
                f"WHERE keep GROUP BY {''.join(g + ', ' for g in group_cols)}x) AS cells"
            )
            answer = connection.execute(_quantile_sql(cells, group_cols, "wt", quantile))
            found = {tuple(r[:width]): (r[width], r[width + 1]) for r in answer.fetchall()}
            rows = [(*r[: width + 1], *found.get(tuple(r[:width]), (None, None))) for r in rows]
        by_group: dict[tuple[Any, ...], list[Any]] = {}
        for row in rows:
            by_group[tuple(row[:width])] = [None, None] * replicates

        def answers() -> Iterator[tuple[Any, ...]]:
            if quantile is not None:
                yield from replicate_quantiles(connection)
                return
            # In batches: 2,000 wage values x 1,000 replicates is millions of rows.
            cursor = connection.execute(replicate_sql)
            while batch := cursor.fetchmany(50_000):
                yield from batch

        for *codes, b, numerator_b, denominator_b in answers():
            slots = by_group.get(tuple(codes))
            if slots is not None:
                slots[2 * (b - 1)] = numerator_b
                slots[2 * (b - 1) + 1] = denominator_b
        total_n, total_weight = connection.execute(totals_sql).fetchone() or (0, 0.0)
        wide = [(*row, *by_group[tuple(row[:width])]) for row in rows]
        return wide, int(total_n or 0), float(total_weight or 0.0)

    return _execute(run)


Quality = Literal["acceptable", "marginal", "unacceptable"]


@dataclass(frozen=True)
class ReleaseRule:
    """A user guide's quality bands: respondents in the cell and CV (SE / estimate)."""

    min_respondents: int
    acceptable_below: float  # CV under this is acceptable
    marginal_up_to: float  # CV from acceptable_below up to this is marginal
    citation: str

    def quality(self, respondents: int, cv: float | None) -> Quality | None:
        if respondents < self.min_respondents:
            return "unacceptable"
        if cv is None:
            return None
        if cv < self.acceptable_below:
            return "acceptable"
        return "marginal" if cv <= self.marginal_up_to else "unacceptable"


@dataclass(frozen=True)
class VarianceMethod:
    """A survey's documented replicate-weight variance formula."""

    url_marker: str
    main_weight: str
    replicates: tuple[str, ...]
    divisor: float
    # "mean": deviations from the replicates' mean (Census random groups);
    # "estimate": from the full-sample estimate (StatCan bootstrap guides).
    centre: Literal["mean", "estimate"]
    description: str
    description_fr: str
    replicate_file: str | None = None  # substring of the separate bootstrap file's name
    id_variable: str | None = None
    # Replicates this server generates when the PUMF ships none (LFS), with the
    # variables and domains the guide calibrates them on.
    generated_replicates: int = 0
    calibration_variables: tuple[str, ...] = ()
    # (variable the guide names, the name earlier files give it, same codes).
    earlier_names: tuple[tuple[str, str], ...] = ()
    calibration_domain: Callable[[Callable[[str], str]], str] | None = None
    release: ReleaseRule | None = None

    @property
    def replicate_count(self) -> int:
        return self.generated_replicates or len(self.replicates)

    def standard_error(
        self, estimate: float | None, replicate_estimates: Sequence[float | None]
    ) -> float | None:
        values = [v for v in replicate_estimates if v is not None]
        if len(values) != self.replicate_count or estimate is None:
            return None
        centre = sum(values) / len(values) if self.centre == "mean" else estimate
        return math.sqrt(sum((v - centre) ** 2 for v in values) / self.divisor)


_BOOTSTRAP_NOTE = (
    "The PUMF bootstrap weights are perturbed for confidentiality, so the standard error "
    "is comparable to, not the same as, StatCan's official one."
)
_BOOTSTRAP_NOTE_FR = (
    "Les poids bootstrap du FMGD sont perturbés pour des raisons de confidentialité : l'erreur "
    "type est donc comparable à celle, officielle, de Statistique Canada, sans être la même."
)

# Each entry is copied from the survey's own user guide; add a PUMF only
# after checking its guide, never by analogy with another survey.
VARIANCE_METHODS: tuple[VarianceMethod, ...] = (
    VarianceMethod(
        url_marker="cen21_ind_",
        main_weight="WEIGHT",
        replicates=tuple(f"WT{i}" for i in range(1, 17)),
        # "Divide the number obtained in (3) by 35": (240/35) * (1/240), a
        # Fay adjustment over 16 groups x 15 (2021 Census Individuals PUMF
        # User Guide, chapter 3, section C.2, checked 2026-09-24).
        divisor=35.0,
        centre="mean",
        description=(
            "dependent random groups with Fay adjustment (2021 Census Individuals PUMF User "
            "Guide, ch. 3, C.2): the estimate under each of WT1-WT16, then "
            "sqrt(sum of squared deviations from their mean / 35). StatCan notes it "
            "overestimates the error for small estimates."
        ),
        description_fr=(
            "groupes aléatoires dépendants avec ajustement de Fay (2021 Census Individuals PUMF "
            "User Guide, ch. 3, C.2) : l'estimation sous chacun des poids WT1 à WT16, puis la "
            "racine carrée de (somme des carrés des écarts à leur moyenne / 35). Statistique "
            "Canada précise que cette méthode surestime l'erreur des petites estimations."
        ),
    ),
    VarianceMethod(
        # EICS 2024 User Guide, section 10.1, equation (1), checked 2026-09-24.
        url_marker="/89m0025x/2022001/2024.zip",
        main_weight="WTPM",
        replicates=tuple(f"WRPM{i}" for i in range(1, 1001)),
        divisor=1000.0,
        centre="estimate",
        description=(
            "bootstrap (EICS 2024 User Guide, s. 10.1, eq. 1): the estimate under each of "
            "WRPM1-WRPM1000, then sqrt(sum of squared deviations from the full-sample "
            f"estimate / 1000). {_BOOTSTRAP_NOTE}"
        ),
        description_fr=(
            "bootstrap (EICS 2024 User Guide, s. 10.1, éq. 1) : l'estimation sous chacun des "
            "poids WRPM1 à WRPM1000, puis la racine carrée de (somme des carrés des écarts à "
            f"l'estimation de l'échantillon complet / 1000). {_BOOTSTRAP_NOTE_FR}"
        ),
        replicate_file="pumf_bsw.txt",
        id_variable="PUMFID",
    ),
    VarianceMethod(
        # CSWC 2024-2025 User Guide, section 10.1, equation (1), checked 2026-09-24.
        url_marker="/14-25-0001/2026001/2024-2025.zip",
        main_weight="CSWCWT",
        replicates=tuple(f"BSW{i}" for i in range(1, 1001)),
        divisor=1000.0,
        centre="estimate",
        description=(
            "bootstrap (CSWC 2024-2025 User Guide, s. 10.1, eq. 1): the estimate under each "
            "of BSW1-BSW1000, then sqrt(sum of squared deviations from the full-sample "
            f"estimate / 1000). {_BOOTSTRAP_NOTE}"
        ),
        description_fr=(
            "bootstrap (CSWC 2024-2025 User Guide, s. 10.1, éq. 1) : l'estimation sous chacun "
            "des poids BSW1 à BSW1000, puis la racine carrée de (somme des carrés des écarts à "
            f"l'estimation de l'échantillon complet / 1000). {_BOOTSTRAP_NOTE_FR}"
        ),
        replicate_file="pumf_bsw.txt",
        id_variable="PUMFID",
    ),
    VarianceMethod(
        # LFS PUMF User Guide 2025 (UserGuide_LFS_PUMF_2025_ENG.pdf in every
        # 71M0001X ZIP, monthly and historical, checked 2026-11-08): the PUMF has
        # no bootstrap weights; section 6.0 says to approximate the variance with
        # a calibrated Poisson bootstrap, built per 6.1 and Appendix A1 (equations
        # 1-3), calibrated on the Appendix B domains, with the variance of 6.2 and
        # A2 (sum of squared deviations from the FINALWT estimate / 1000), and the
        # Table 5 quality bands of section 5.2. The guide gives no CV lookup table.
        url_marker="/71m0001x/",
        main_weight="FINALWT",
        replicates=(),
        divisor=1000.0,
        centre="estimate",
        description=(
            "calibrated Poisson bootstrap (LFS PUMF User Guide 2025, s. 6.1-6.2 and "
            "Appendix A): 1,000 replicate weights FINALWT x (1 +/- sqrt(1 - 1/FINALWT)), "
            "each calibrated to the FINALWT totals of the 220 province x age group x gender "
            "domains of Appendix B, then sqrt(sum of squared deviations from the "
            "full-sample estimate / 1000). The replicates are generated by this server with "
            "a fixed seed, so the standard error approximates StatCan's (the guide says so "
            "of the method itself) and repeats exactly from call to call."
        ),
        description_fr=(
            "bootstrap de Poisson calé (LFS PUMF User Guide 2025, s. 6.1-6.2 et annexe A) : "
            "1\u00a0000 poids de réplique FINALWT x (1 +/- racine carrée de (1 - 1/FINALWT)), "
            "chacun calé sur les totaux de FINALWT des 220 domaines province x groupe d'âge x "
            "genre de l'annexe B, puis la racine carrée de (somme des carrés des écarts à "
            "l'estimation de l'échantillon complet / 1000). Ce serveur génère les répliques avec "
            "un germe fixe : l'erreur type est donc une approximation de celle de Statistique "
            "Canada (le guide le dit de la méthode elle-même) et se répète à l'identique d'un "
            "appel à l'autre."
        ),
        id_variable="REC_NUM",
        generated_replicates=1000,
        calibration_variables=("PROV", "GENDER", "AGE_6", "AGE_12"),
        # SEX (1 male, 2 female) in the 2006 and 2010 files, GENDER in those of 2017 on.
        earlier_names=(("GENDER", "SEX"),),
        calibration_domain=lfs_calibration_domain,
        release=ReleaseRule(
            min_respondents=5,
            acceptable_below=0.15,
            marginal_up_to=0.35,
            citation="LFS PUMF User Guide 2025, s. 5.2, Table 5",
        ),
    ),
)


def _replicate_member(
    members: list[remote_zip.ZipMember], file_marker: str
) -> remote_zip.ZipMember | None:
    return next((m for m in members if m.name.lower().endswith(file_marker)), None)


async def _replicate_source(
    url: str, members: list[remote_zip.ZipMember], file_marker: str, main_path: Path
) -> DataSource:
    """The separate bootstrap-weight file, with its layout from its own .dct."""
    data = _replicate_member(members, file_marker)
    layout = next(
        (m for m in members if "bsw" in m.name.lower() and m.name.lower().endswith(".dct")), None
    )
    if data is None or layout is None:
        raise NotFound(
            say(
                f"The bootstrap weight file ({file_marker}) or its layout is not in the ZIP.",
                f"Le fichier des poids bootstrap ({file_marker}) ou sa disposition ne se trouve pas dans le ZIP.",
            )
        )
    dct = await remote_zip.read_member(url, layout)
    columns = codebooks.parse_stata_dct(dct.decode("cp1252", errors="replace"))
    path = await local_data_file(url, data, also_keep=(main_path,))
    return DataSource(path, fixed_width=True, columns=columns)


def _check_same_columns(paths: list[Path], members: list[remote_zip.ZipMember]) -> None:
    """Pooled files must have one layout: the same header line."""
    headers = []
    for path in paths:
        with path.open("rb") as handle:
            headers.append(handle.readline().strip().upper())
    different = [m.name for m, h in zip(members, headers, strict=True) if h != headers[0]]
    if different:
        raise InvalidInput(
            say(
                f"These files do not have the columns of {members[0].name}, so they are not "
                f"pooled: {', '.join(different[:10])}. Pass data_file as a list of files that do.",
                f"Ces fichiers n'ont pas les colonnes de {members[0].name} et ne sont pas "
                f"regroupés : {', '.join(different[:10])}. Passez dans data_file une liste de "
                "fichiers qui les ont.",
            )
        )


def variance_method(url: str) -> VarianceMethod | None:
    return next((m for m in VARIANCE_METHODS if m.url_marker in url), None)


def _with_file_names(method: VarianceMethod, by_name: dict[str, PumfVariable]) -> VarianceMethod:
    """`method` with the names an earlier file gives its calibration variables."""
    used = {
        now: then for now, then in method.earlier_names if now not in by_name and then in by_name
    }
    domain_of = method.calibration_domain
    if not used or domain_of is None:
        return method
    return replace(
        method,
        calibration_variables=tuple(used.get(n, n) for n in method.calibration_variables),
        calibration_domain=lambda col: domain_of(lambda name: col(used.get(name, name))),
        description=method.description
        + "".join(f" This file has {then} in place of {now}." for now, then in used.items()),
        description_fr=method.description_fr
        + "".join(f" Ce fichier a {then} à la place de {now}." for now, then in used.items()),
    )


def _estimates(
    row: tuple[Any, ...], width: int, weight_count: int, statistic: Statistic
) -> list[float | None]:
    """One estimate per weight: totals and share numerators, or ratio means."""
    values: list[float | None] = []
    for i in range(weight_count):
        numerator, denominator = row[width + 1 + 2 * i], row[width + 2 + 2 * i]
        if numerator is None:
            values.append(None)
        elif statistic == "mean":
            values.append(float(numerator) / float(denominator) if denominator else None)
        else:
            values.append(float(numerator))
    return values


def _to_shares(
    rows: list[tuple[Any, ...]], estimates: list[list[float | None]], width: int
) -> list[list[float | None]]:
    """Percent within each combination of all but the last grouping variable, per weight."""
    parents: dict[tuple[Any, ...], list[float]] = {}
    for row, values in zip(rows, estimates, strict=True):
        totals = parents.setdefault(tuple(row[: width - 1]), [0.0] * len(values))
        for i, value in enumerate(values):
            totals[i] += value or 0.0
    shares: list[list[float | None]] = []
    for row, values in zip(rows, estimates, strict=True):
        totals = parents[tuple(row[: width - 1])]
        shares.append(
            [
                100 * v / t if v is not None and t else None
                for v, t in zip(values, totals, strict=True)
            ]
        )
    return shares


def _code_order(rows: list[tuple[Any, ...]], width: int) -> list[int]:
    """Row indices sorted by the group codes, as numbers where a column's codes all are.

    SQL sorts the text codes (1000, 10000, 1013), so the 500-row cut kept the wrong wages
    (issue #566). Blank codes go last.
    """

    def number(code: Any) -> float | None:
        try:
            return float(code)
        except (TypeError, ValueError):
            return None

    numeric = [
        all(number(row[i]) is not None for row in rows if row[i] not in (None, ""))
        for i in range(width)
    ]

    def key(index: int) -> list[tuple[bool, float, str]]:
        return [
            (False, number(code) or 0.0, "")
            if numeric[i] and code not in (None, "")
            else (code in (None, ""), 0.0, str(code or ""))
            for i, code in enumerate(rows[index][:width])
        ]

    return sorted(range(len(rows)), key=key)


def _release_notes(release: ReleaseRule | None, statistic: Statistic) -> list[str]:
    if release is None:
        return []
    acceptable, marginal = (
        round(100 * release.acceptable_below),
        round(100 * release.marginal_up_to),
    )
    notes = [
        say(
            f"quality follows {release.citation}: acceptable with {release.min_respondents} or more "
            f"respondents and a CV under {acceptable}%; marginal (publish with a warning on "
            f"quality) at a CV of {acceptable}% to {marginal}%; unacceptable under "
            f"{release.min_respondents} respondents or above {marginal}%, which Statistics "
            "Canada recommends not releasing. Cells are flagged, not suppressed.",
            f"quality suit {release.citation} : acceptable si au moins {release.min_respondents} "
            f"répondants et un CV inférieur à {acceptable} % ; marginale (à publier avec une mise "
            f"en garde sur la qualité) pour un CV de {acceptable} % à {marginal} % ; "
            f"inacceptable sous {release.min_respondents} répondants ou au-delà de {marginal} %, "
            "et Statistique Canada recommande alors de ne pas diffuser. Les cellules sont "
            "signalées, pas supprimées.",
        )
    ]
    if statistic in ("share", "mean"):
        notes.append(
            say(
                "For small ratios such as an unemployment rate the guide warns that the CV can be "
                "misleadingly large; a confidence interval (estimate +/- 2 standard errors at 95%) "
                "describes them better.",
                "Pour de petits ratios comme un taux de chômage, le guide prévient que le CV peut "
                "être trompeusement élevé ; un intervalle de confiance (estimation +/- 2 erreurs "
                "types à 95 %) les décrit mieux.",
            )
        )
    return notes


_STATISTIC_FR = {
    "total": "le total",
    "share": "la part",
    "mean": "la moyenne",
    "median": "la médiane",
    "quantile": "le quantile",
}


def _value_notes(
    name: str, decimals: int, unlabelled: list[float] | None, statistic: Statistic = "mean"
) -> list[str]:
    """What was done to the value variable's values; `unlabelled` None: there is none."""
    if unlabelled is None:
        return []
    notes: list[str] = []
    total = statistic == "total"
    if total:
        notes.append(
            say(
                f"Each estimate is the weighted sum of {name}, not a number of people; "
                "unweighted_n and weighted_total count the people with a value.",
                f"Chaque estimation est la somme pondérée de {name}, et non un nombre de "
                "personnes ; unweighted_n et weighted_total comptent les personnes qui ont une "
                "valeur.",
            )
        )
    the_en = statistic
    the_fr = _STATISTIC_FR[statistic]
    if unlabelled:
        codes = _fmt_code(unlabelled[0]), _fmt_code(unlabelled[1])
        notes.append(
            say(
                f"The codebook labels no special code for {name}, so {codes[0]} and {codes[1]}, "
                "which fill the whole field, were read as not available and not applicable (as "
                "the 2021 Census user guide says of its income variables; there, people with "
                f"no income of that kind have them too, so the {the_en} is among recipients).",
                f"Le dictionnaire de données n'étiquette aucun code spécial pour {name} ; "
                f"{codes[0]} et {codes[1]}, qui remplissent tout le champ, ont donc été lus comme "
                "« non disponible » et « sans objet » (comme l'indique le guide du Recensement de "
                "2021 pour ses variables de revenu ; les personnes sans revenu de ce type les ont "
                f"aussi, donc {the_fr} porte sur les bénéficiaires).",
            )
        )
    if decimals:
        notes.append(
            say(
                f"The file stores {name} with {decimals} implied decimal(s); the {the_en} and its "
                f"standard error are already divided by {10**decimals}. Filters on {name} use the "
                "file's own numbers.",
                f"Le fichier contient {name} avec {decimals} décimale(s) implicite(s) ; {the_fr} "
                f"et son erreur type sont déjà divisés par {10**decimals}. Les filtres sur {name} "
                "utilisent les nombres du fichier.",
            )
        )
    else:
        notes.append(
            say(
                f"Some files store a variable with implied decimals; if the {the_en} looks 10 or 100 "
                "times too large, check the user guide.",
                f"Certains fichiers contiennent des variables à décimales implicites ; si {the_fr} "
                "paraît 10 ou 100 fois trop grand, consultez le guide de l'utilisateur.",
            )
        )
    return notes


# Dwelling amounts repeated on the record of every member of the household, in the Census
# individuals file (2021 codebook, read 2026-12-26).
_HOUSEHOLD_AMOUNTS = ("VALUE", "SHELCO")


def _household_notes(
    name: str, by_name: dict[str, PumfVariable], filters: dict[str, list[str]]
) -> list[str]:
    """A dwelling's amount averaged over people counts a household once per member."""
    if name not in _HOUSEHOLD_AMOUNTS or "PRIHM" not in by_name:
        return []
    if [_canon(c.strip()) for c in filters.get("PRIHM", [])] == ["1"]:
        return []
    return [
        say(
            f"{name} describes the dwelling, but the file has one record per person: this "
            "estimate counts each household once per member, so large households weigh more. "
            'For one record per household, add the filter {"PRIHM": ["1"]} (primary household '
            "maintainer).",
            f"{name} décrit le logement, mais le fichier a un enregistrement par personne : "
            "cette estimation compte chaque ménage une fois par membre, et les grands ménages "
            'pèsent donc plus. Pour un enregistrement par ménage, ajoutez le filtre {"PRIHM": '
            '["1"]} (principal soutien du ménage).',
        )
    ]


async def tabulate(
    url: str,
    *,
    rows: list[str],
    statistic: Statistic = "total",
    value_variable: str | None = None,
    filters: dict[str, list[str]] | None = None,
    weight: str | None = None,
    data_file: str | list[str] | None = None,
    min_count: int = 30,
    lang: str = "en",
    quantile: float | None = None,
    row_offset: int = 0,
) -> WeightedTable:
    use_lang(lang)
    if len(rows) > 3:
        raise InvalidInput(
            say("Group by at most 3 variables.", "Regroupez selon au plus 3 variables.")
        )
    if statistic in ("mean", *_QUANTILES) and not value_variable:
        raise InvalidInput(
            say(
                f"statistic {statistic!r} needs value_variable.",
                f"La statistique « {statistic} » exige value_variable.",
            )
        )
    if (statistic == "quantile") != (quantile is not None) or (
        quantile is not None and not 0 < quantile < 1
    ):
        raise InvalidInput(
            say(
                "quantile goes with statistic 'quantile' only, as a number between 0 and 1.",
                "quantile ne va qu'avec la statistique « quantile », entre 0 et 1.",
            )
        )
    if row_offset < 0:
        raise InvalidInput(say("row_offset must be 0 or more.", "row_offset doit être 0 ou plus."))
    q = 0.5 if statistic == "median" else quantile
    if statistic == "share" and value_variable:
        raise InvalidInput(
            say(
                "statistic 'share' gives percentages of people and takes no value_variable. "
                "For the share of an amount, ask for statistic 'total' with value_variable and "
                "divide.",
                "La statistique « share » donne des pourcentages de personnes et n'accepte pas "
                "value_variable. Pour la part d'un montant, demandez la statistique « total » "
                "avec value_variable et divisez.",
            )
        )
    url = client.zip_url(url)
    members, _, _ = await client._members(url)
    picked = _pick_members(members, data_file)
    member = picked[0]
    pooled = len(picked) > 1
    stat_file = statfiles.is_stat_file(member.name)
    # A SAS, SPSS or Stata file names its own variables when the ZIP has no
    # codebook the parsers read (CCPI); load_codebook then downloads it.
    variables, codebook_files, _ = await client.load_codebook(
        url, lang, data_member=member.name if stat_file else None
    )
    by_name = {v.name: v for v in variables}
    weights = client.weight_names(variables)
    chosen_weight = (weight or client.main_weight(variables) or "").upper()
    if not chosen_weight:
        raise InvalidInput(
            say(
                f"No weight variable found; pass weight (candidates: {weights}).",
                f"Aucune variable de pondération trouvée ; passez weight (candidates : {weights}).",
            )
        )
    wanted = [*rows, chosen_weight, *(filters or {}), *([value_variable] if value_variable else [])]
    for name in wanted:
        if not _NAME.match(name) or name.upper() not in by_name:
            raise InvalidInput(
                say(
                    f"{name!r} is not a variable in this PUMF's codebook.",
                    f"{name!r} n'est pas une variable du dictionnaire de données de ce FMGD.",
                )
            )
    upper_rows = [r.upper() for r in rows]
    upper_filters = {k.upper(): [str(c) for c in v] for k, v in (filters or {}).items()}

    fixed_width = not member.name.lower().endswith(".csv") and not stat_file
    if fixed_width:
        missing = [
            n for n in wanted if not by_name[n.upper()].position or not by_name[n.upper()].width
        ]
        if missing:
            raise UpstreamError(
                say(
                    f"The codebook gives no column positions for {missing}.",
                    f"Le dictionnaire de données ne donne aucune position de colonne pour {missing}.",
                )
            )
    method = variance_method(url)
    # Why a method read in the user guide cannot run on this call.
    no_method: str | None = None
    if method and chosen_weight != method.main_weight:
        no_method = say(
            f"the user guide's method is for the weight {method.main_weight}, not {chosen_weight}",
            f"la méthode du guide de l'utilisateur vaut pour le poids {method.main_weight}, et "
            f"non {chosen_weight}",
        )
        method = None
    if method and pooled:
        no_method = say(
            "several files are pooled, and the user guide's method is for one file (LFS months "
            "also share households, which it would not count)",
            "plusieurs fichiers sont regroupés, et la méthode du guide vaut pour un seul "
            "fichier (les mois de l'EPA ont aussi des ménages en commun, qu'elle ne compterait "
            "pas)",
        )
        method = None
    if method and method.generated_replicates:
        # Generated replicates need the record id and the calibration variables,
        # by name (CSV) or by position (fixed width).
        method = _with_file_names(method, by_name)
        needed = [method.id_variable or "", *method.calibration_variables]
        lacking = [
            n for n in needed if n not in by_name or (fixed_width and not by_name[n].position)
        ]
        if lacking:
            names = ", ".join(lacking)
            no_method = say(
                f"the user guide's method needs {names}, which this file's codebook does not have",
                f"la méthode du guide de l'utilisateur exige {names}, que le dictionnaire de "
                "données de ce fichier n'a pas",
            )
            method = None
    # The bootstrap weights sit in the same ZIP as the data: extracting them
    # from the data file's download spares a second download of the archive
    # when _replicate_source asks for them below.
    replicate_member = (
        _replicate_member(members, method.replicate_file)
        if method and method.replicate_file
        else None
    )
    others = (*picked[1:], *((replicate_member,) if replicate_member else ()))
    path = await local_data_file(url, member, also_extract=others)
    extra_paths: list[Path] = []
    for other in picked[1:]:
        extra_paths.append(await local_data_file(url, other, also_keep=(path, *extra_paths)))
    if pooled:
        _check_same_columns([path, *extra_paths], picked)
    if stat_file:
        path = await run_tabulation(statfiles.to_csv, path)

    all_weights = [chosen_weight, *(method.replicates if method else [])]
    replicate_source = None
    if method and method.replicate_file:
        replicate_source = await _replicate_source(url, members, method.replicate_file, path)
    known = {**by_name, **(replicate_source.columns if replicate_source else {})}
    missing_replicates = [w for w in all_weights if w not in known]
    if missing_replicates:
        raise UpstreamError(
            say(
                f"Replicate weights {missing_replicates[:3]} are not in the codebook.",
                f"Les poids répliqués {missing_replicates[:3]} ne sont pas dans le dictionnaire de données.",
            )
        )
    if method and method.id_variable and replicate_source is not None:
        # The replicate join reads the record id from both files by position
        # (fixed width) or by name; without it in the layout the query would
        # fail on a bare KeyError instead of saying which variable is missing.
        id_name = method.id_variable
        absent = [
            (en, fr)
            for en, fr, present in (
                (
                    "the main codebook",
                    "le dictionnaire principal",
                    id_name in by_name or not fixed_width,
                ),
                (
                    "the bootstrap weight layout",
                    "la disposition des poids bootstrap",
                    id_name in replicate_source.columns,
                ),
            )
            if not present
        ]
        if absent:
            raise InvalidInput(
                say(
                    f"The record id variable {id_name!r}, needed to join the bootstrap weights, "
                    f"is not in {' or '.join(en for en, _ in absent)}.",
                    f"La variable d'identifiant {id_name!r}, nécessaire pour joindre les poids "
                    f"bootstrap, ne figure pas dans {' ni '.join(fr for _, fr in absent)}.",
                )
            )

    value_name = value_variable.upper() if value_variable else ""
    averaged = by_name[value_name] if value_variable else None
    reserved = reserve_codes(averaged) if averaged else []
    unlabelled = unlabelled_reserve_codes(averaged) if averaged else []
    reserved += unlabelled
    decimals = averaged.implied_decimals if averaged else 0
    source = DataSource(path, fixed_width, by_name, tuple(extra_paths))
    filter_notes = await _unmatched_codes(source, upper_filters, by_name)
    if method and method.generated_replicates:
        result_rows, total_n, total_weight = await run_tabulation(
            _run_poisson_query,
            source,
            upper_rows,
            chosen_weight,
            statistic,
            value_name or None,
            upper_filters,
            method,
            reserved,
            q,
        )
    else:
        result_rows, total_n, total_weight = await run_tabulation(
            _run_query,
            source,
            upper_rows,
            all_weights,
            statistic,
            value_name or None,
            upper_filters,
            replicate_source,
            method.id_variable if method else None,
            reserved,
            q,
        )
    weight_count = 1 + (method.replicate_count if method else 0)
    width = len(upper_rows)
    labels = {name: _labels(by_name[name]) for name in upper_rows}
    estimates = [_estimates(row, width, weight_count, statistic) for row in result_rows]
    if decimals:
        estimates = [
            [value / 10**decimals if value is not None else None for value in values]
            for values in estimates
        ]
    if statistic == "share":
        estimates = _to_shares(result_rows, estimates, width)
    release = method.release if method else None
    cells: list[TableCell] = []
    order = _code_order(result_rows, width)
    for index in order[row_offset : row_offset + constants.TABLE_ROWS_MAX]:
        row, per_weight = result_rows[index], estimates[index]
        codes = [str(c) if c is not None else "" for c in row[:width]]
        estimate = per_weight[0]
        standard_error = method.standard_error(estimate, per_weight[1:]) if method else None
        cv = abs(standard_error / estimate) if standard_error is not None and estimate else None
        respondents = int(row[width])
        cells.append(
            TableCell(
                groups=[
                    TableGroup(
                        variable=name,
                        code=code,
                        label=labels[name].get(code)
                        or labels[name].get(_canon(code))
                        or (None if code else labels[name].get("blank")),
                    )
                    for name, code in zip(upper_rows, codes, strict=True)
                ],
                estimate=estimate,
                standard_error=standard_error,
                cv=cv,
                quality=release.quality(respondents, cv) if release else None,
                weighted_count=None if row[width + 2] is None else float(row[width + 2]),
                unweighted_n=respondents,
                low_count=respondents < min_count,
            )
        )
    table_notes: list[str] = []
    if len(cells) < len(result_rows):
        shown = sum(c.weighted_count or 0.0 for c in cells)
        missing_share = 100 * max(0.0, 1 - shown / total_weight) if total_weight else 0.0
        table_notes.append(
            say(
                f"{len(result_rows) - len(cells):,} of {len(result_rows):,} rows are not shown; "
                f"they hold {missing_share:.1f}% of the weighted count. Page with row_offset "
                f"(at most {constants.TABLE_ROWS_MAX} rows per call).",
                f"{fr_number(len(result_rows) - len(cells))} lignes sur "
                f"{fr_number(len(result_rows))} ne sont pas "
                f"affichées ; elles représentent {fr_number(missing_share, 1)} % de l'effectif pondéré. "
                f"Paginez avec row_offset (au plus {constants.TABLE_ROWS_MAX} lignes par appel).",
            )
        )
    if pooled:
        table_notes.append(
            say(
                f"{len(picked)} files are pooled and each weight is divided by {len(picked)}: "
                "totals and weighted counts are averages over the files (for a year of monthly "
                "LFS files, the annual average). unweighted_n counts records, and the same "
                "person can be in several files.",
                f"{len(picked)} fichiers sont regroupés et chaque poids est divisé par "
                f"{len(picked)} : les totaux et effectifs pondérés sont des moyennes sur les "
                "fichiers (pour un an de fichiers mensuels de l'EPA, la moyenne annuelle). "
                "unweighted_n compte des enregistrements ; une même personne peut être dans "
                "plusieurs fichiers.",
            )
        )
    if q is not None:
        table_notes.append(
            say(
                f"Weighted quantile {q:g}: the smallest value at which the cumulative weight "
                f"reaches {q:g} of the cell's total (no interpolation). Reported amounts bunch "
                "at round values, so it can jump, or not move, between periods.",
                f"Quantile pondéré {q:g} : la plus petite valeur à laquelle le poids cumulé "
                f"atteint {q:g} du total de la cellule (sans interpolation). Les montants "
                "déclarés se concentrent sur des valeurs rondes : il peut donc sauter, ou ne "
                "pas bouger, d'une période à l'autre.",
            )
        )
    licence = None
    if borealis_files.canonical_url(url):
        deposit = await borealis_files.check(url)
        licence = f"{deposit.licence} (https://doi.org/{deposit.doi.removeprefix('doi:')})"
        table_notes.append(
            say(
                f"Read from Borealis: {deposit.name}, {deposit.title}, under the {licence}. "
                f"Codebook: {', '.join(codebook_files)}.",
                f"Lu sur Borealis : {deposit.name}, {deposit.title}, sous {licence}. "
                f"Dictionnaire : {', '.join(codebook_files)}.",
            )
        )
    replicates = [w for w in weights if w != chosen_weight]
    bootstrap_files = [
        m.name
        for m in members
        if "bsw" in m.name.lower()
        and m.name.lower().endswith(".txt")
        and "layout" not in m.name.lower()
    ]
    shown_replicates = ", ".join(replicates[:5])
    variance = say(method.description, method.description_fr) if method else None
    variance_note = (
        say(f"Standard errors: {variance}", f"Erreurs types : {variance}")
        if variance
        else say(
            f"Standard errors are not computed: {no_method}.",
            f"Les erreurs types ne sont pas calculées : {no_method}.",
        )
        if no_method
        else say(
            "Standard errors are not computed for this PUMF: its variance method has not been "
            "verified from its user guide"
            + (f"; replicate weights: {shown_replicates}..." if replicates else "")
            + (
                f"; bootstrap weights ship in {bootstrap_files[0]} (joined on the record id)"
                if bootstrap_files
                else ""
            )
            + ".",
            "Les erreurs types ne sont pas calculées pour ce FMGD : sa méthode d'estimation "
            "de la variance n'a pas été vérifiée dans son guide de l'utilisateur"
            + (f" ; poids répliqués : {shown_replicates}..." if replicates else "")
            + (
                f" ; les poids bootstrap sont dans {bootstrap_files[0]} (joints sur "
                "l'identifiant d'enregistrement)"
                if bootstrap_files
                else ""
            )
            + ".",
        )
    )
    if upper_filters and not total_n:
        filter_notes.append(
            say(
                "No record of the file passes the filters: there is nothing to estimate, which "
                "is not an estimate of zero.",
                "Aucun enregistrement du fichier ne passe les filtres : il n'y a rien à estimer, "
                "ce qui n'est pas une estimation de zéro.",
            )
        )
    return WeightedTable(
        url=url,
        data_file=", ".join(m.name for m in picked),
        statistic=statistic,
        weight=chosen_weight,
        value_variable=value_variable.upper() if value_variable else None,
        filters=upper_filters,
        cells=cells,
        truncated=len(result_rows) > row_offset + len(cells),
        unweighted_n=total_n,
        weighted_total=total_weight,
        variance_method=variance,
        notes=[
            *filter_notes,
            *table_notes,
            *_household_notes(value_name, by_name, upper_filters),
            variance_note,
            *_release_notes(release, statistic),
            *(
                [
                    say(
                        f"{member.name} was converted to text once (pyreadstat) and read like a "
                        "CSV; variable names are upper case, other characters replaced by '_'.",
                        f"{member.name} a été converti une fois en texte (pyreadstat) et lu comme "
                        "un CSV ; les noms de variables sont en majuscules, les autres caractères "
                        "remplacés par « _ ».",
                    )
                ]
                if stat_file
                else []
            ),
            say(
                f"Cells with fewer than {min_count} respondents are flagged low_count; StatCan "
                "guidelines usually suppress or qualify them.",
                f"Les cellules de moins de {min_count} répondants sont marquées low_count ; les "
                "lignes directrices de Statistique Canada les suppriment ou les nuancent "
                "habituellement.",
            ),
            say(
                "Special codes (valid skip, don't know, not stated) are included unless filtered "
                "out"
                + (
                    f"; the {statistic} leaves out {value_name}'s reserve codes "
                    f"{', '.join(_fmt_code(c) for c in reserved)}."
                    if reserved
                    else "."
                ),
                "Les codes spéciaux (enchaînement valide, ne sait pas, non déclaré) sont inclus "
                "sauf s'ils sont filtrés"
                + (
                    f" ; {_STATISTIC_FR[statistic]} exclut les codes "
                    f"réservés de {value_name} "
                    f"{', '.join(_fmt_code(c) for c in reserved)}."
                    if reserved
                    else "."
                ),
            ),
            *_value_notes(value_name, decimals, unlabelled if averaged else None, statistic),
        ],
        provenance=make_provenance(
            source=constants.RATE_LIMIT_SOURCE,
            url=url,
            cached=False,
            schema_name="statcan_pumf.WeightedTable",
            limits=say(
                "computed from the PUMF microdata by this server with DuckDB",
                "calculé par ce serveur avec DuckDB à partir des microdonnées du FMGD",
            ),
            licence=licence,
            lang=lang,
        ),
    )
