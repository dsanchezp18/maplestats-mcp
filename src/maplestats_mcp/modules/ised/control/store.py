"""A local Parquet copy of Corporations Canada's `expanded` bulk export.

The export is one gzip file of JSON Lines, one corporation report per line
(about 500 MB gzipped, per Patrick Little's 2026-12-13 write-up). Answering a
lookup from it on every call is impossible, so the first lookup downloads it,
DuckDB keeps four fields per corporation in Parquet, and the raw file is
deleted. A snapshot older than MAPLE_ISED_CONTROL_REFRESH_DAYS is still served
while a new one downloads in the background, so one slow refresh never blocks
a lookup. A download that outlives the tool timeout keeps running
(asyncio.shield), as in ised/ip_horizons/store.py.

Fields read (from the explorer's data-model page, not yet seen in a live file):
`corporationNumber`, `corporateName.legalName`, `legislation` and
`controlStatements`. Missing keys become NULL rather than failing the read, so
a conversion that finds no corporation number at all is refused as a changed
shape instead of being cached as an empty register.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from maplestats_mcp import config
from maplestats_mcp.modules.ised.control import constants
from maplestats_mcp.shared import duck
from maplestats_mcp.shared.capped_io import FileTooLarge, check_size
from maplestats_mcp.shared.errors import ModuleUnavailable, UpstreamError, UpstreamUnavailable
from maplestats_mcp.shared.executor import run_in_pool
from maplestats_mcp.shared.fr_typography import call_error
from maplestats_mcp.shared.http import counted_once, new_client
from maplestats_mcp.shared.rate_limiter import get_limiter

_LIMITER = get_limiter(
    constants.RATE_LIMIT_SOURCE,
    rate=constants.RATE_LIMIT_PER_SECOND,
    capacity=constants.RATE_LIMIT_CAPACITY,
)
logger = logging.getLogger("maplestats_mcp.ised_control")
_GZIP_MAGIC = b"\x1f\x8b"
_SNAPSHOT_GLOB = "snapshot_*.parquet"

_client: httpx.AsyncClient | None = None
_refresh: asyncio.Task[Path] | None = None


def _http() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = new_client(timeout=constants.DOWNLOAD_TIMEOUT_SECONDS)
    return _client


def _key_headers(key: str) -> dict[str, str]:
    # The published OpenAPI spec names the header `user-key`; Patrick Little's
    # working curl sends `user_key`. Both are sent until a live call shows
    # which one the gateway reads.
    return {"user-key": key, "user_key": key, "accept": "application/gzip"}


def api_key() -> str:
    key = config.get_ised_api_key()
    if key is None:
        raise call_error(
            ModuleUnavailable,
            "ised_control: this server has no ISED API key. The individuals with "
            "significant control data need a free key from the ISED API Catalogue "
            f"({constants.KEY_SIGNUP_URL}, Public Plan), set as MAPLE_ISED_API_KEY.",
            "ised_control : ce serveur n'a pas de clé d'API d'ISDE. Les données sur les "
            "particuliers ayant un contrôle important exigent une clé gratuite du "
            f"Catalogue d'API d'ISDE ({constants.KEY_SIGNUP_URL}, forfait public), "
            "définie dans MAPLE_ISED_API_KEY.",
        )
    return key


def snapshot_date(path: Path) -> str:
    return path.stem.removeprefix("snapshot_")


def latest_snapshot() -> Path | None:
    files = sorted(config.get_ised_control_cache_dir().glob(_SNAPSHOT_GLOB))
    return files[-1] if files else None


def _is_stale(path: Path) -> bool:
    age = time.time() - path.stat().st_mtime
    return age > config.get_ised_control_refresh_days() * 86400


def convert(raw: Path, target: Path) -> int:
    """Write the fields this module reads as Parquet; return the corporation count."""
    source = str(raw).replace("'", "''")
    columns = (
        "{'corporationNumber': 'VARCHAR', 'corporateName': 'JSON', "
        "'legislation': 'VARCHAR', 'controlStatements': 'JSON'}"
    )
    reader = (
        f"read_json('{source}', format='newline_delimited', columns={columns}, "
        "maximum_object_size=67108864, ignore_errors=false)"
    )
    part = target.with_suffix(".parquet.part")
    sink = str(part).replace("'", "''")
    with duck.connect() as connection:
        connection.execute(
            "COPY (SELECT "
            "NULLIF(ltrim(regexp_replace(corporationNumber, '[^0-9]', '', 'g'), '0'), '') "
            "AS corporation_number, "
            "json_extract_string(corporateName, '$.legalName') AS legal_name, "
            "lower(legislation) AS legislation, "
            "CAST(controlStatements AS VARCHAR) AS control_statements "
            f"FROM {reader}) TO '{sink}' (FORMAT parquet, COMPRESSION zstd)"
        )
        row = connection.execute(
            f"SELECT count(*), count(corporation_number) FROM read_parquet('{sink}')"
        ).fetchone()
    total, numbered = (row or (0, 0))[0], (row or (0, 0))[1]
    if not numbered:
        part.unlink(missing_ok=True)
        raise call_error(
            UpstreamError,
            f"ised_control: the bulk export had {total} lines but no corporationNumber; "
            "its shape has changed.",
            f"ised_control : l'exportation en vrac comptait {total} lignes sans "
            "corporationNumber; sa structure a changé.",
        )
    part.replace(target)
    return int(numbered)


async def _fetch(raw_part: Path, key: str) -> Path:
    """Stream the export to disk; return its path, named for gzip or plain JSON Lines."""
    cap = config.get_ised_control_max_bytes()
    first = b""
    written = 0
    async with _http().stream("GET", constants.BULK_URL, headers=_key_headers(key)) as response:
        if response.status_code in (401, 403):
            raise call_error(
                ModuleUnavailable,
                f"ised_control: the ISED API gateway refused this server's key "
                f"(HTTP {response.status_code}); check MAPLE_ISED_API_KEY and its "
                "Corporations Canada API subscription.",
                f"ised_control : la passerelle d'API d'ISDE a refusé la clé de ce serveur "
                f"(HTTP {response.status_code}); vérifiez MAPLE_ISED_API_KEY et son "
                "abonnement à l'API de Corporations Canada.",
            )
        response.raise_for_status()
        with raw_part.open("wb") as handle:
            async for chunk in response.aiter_bytes(1 << 20):
                if not first:
                    first = chunk[:2]
                written += len(chunk)
                check_size(written, cap, constants.BULK_URL)
                handle.write(chunk)
    # httpx undoes a Content-Encoding: gzip on its own, but not a gzip file sent
    # as the body (accept: application/gzip), so the bytes say which one came.
    final = raw_part.with_name(
        "export.jsonl.gz" if first.startswith(_GZIP_MAGIC) else "export.jsonl"
    )
    raw_part.replace(final)
    return final


@counted_once
async def _download() -> Path:
    key = api_key()
    folder = config.get_ised_control_cache_dir()
    folder.mkdir(parents=True, exist_ok=True)
    raw_part = folder / "export.part"
    await _LIMITER.acquire()
    try:
        raw = await _fetch(raw_part, key)
    except (ModuleUnavailable, FileTooLarge):
        raw_part.unlink(missing_ok=True)
        raise
    except httpx.HTTPStatusError as exc:
        raw_part.unlink(missing_ok=True)
        status = exc.response.status_code
        cls = UpstreamUnavailable if status >= 500 else UpstreamError
        raise call_error(
            cls,
            f"ised_control: the bulk export answered HTTP {status}.",
            f"ised_control : l'exportation en vrac a répondu HTTP {status}.",
        ) from exc
    except httpx.HTTPError as exc:
        raw_part.unlink(missing_ok=True)
        raise call_error(
            UpstreamUnavailable,
            f"ised_control: the bulk export download failed: {exc!r}",
            f"ised_control : le téléchargement de l'exportation en vrac a échoué : {exc!r}",
        ) from exc

    today = datetime.now(UTC).date().isoformat()
    target = folder / f"snapshot_{today}.parquet"

    def build() -> None:
        try:
            convert(raw, target)
        finally:
            raw.unlink(missing_ok=True)
        for old in folder.glob(_SNAPSHOT_GLOB):
            if old != target:
                old.unlink(missing_ok=True)

    await run_in_pool(build)
    return target


def _log_failure(task: asyncio.Task[Path]) -> None:
    # A background refresh has no caller to raise to; log it so it is not lost
    # (and so asyncio does not warn that the exception was never retrieved).
    if not task.cancelled() and (exc := task.exception()) is not None:
        logger.warning("ised_control: bulk snapshot refresh failed: %s", exc)


def _start_download() -> asyncio.Task[Path]:
    global _refresh
    if _refresh is None or _refresh.done():
        _refresh = asyncio.create_task(_download())
        _refresh.add_done_callback(_log_failure)
    return _refresh


async def local_snapshot() -> Path:
    """The newest Parquet snapshot; download one if there is none, refresh if stale."""
    api_key()
    current = latest_snapshot()
    if current is None:
        return await asyncio.shield(_start_download())
    if _is_stale(current):
        _start_download()
    return current


def find(snapshot: Path, corporation_number: str) -> dict[str, Any] | None:
    """The stored row for one corporation number (digits, no leading zeros)."""
    path = str(snapshot).replace("'", "''")
    with duck.connect() as connection:
        row = connection.execute(
            "SELECT corporation_number, legal_name, legislation, control_statements "
            f"FROM read_parquet('{path}') WHERE corporation_number = ? LIMIT 1",
            [corporation_number],
        ).fetchone()
    if row is None:
        return None
    return dict(zip(("corporation_number", "legal_name", "legislation", "statements"), row))
