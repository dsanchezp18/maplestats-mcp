"""Large CSV tables parsed once into Parquet, then paged with DuckDB.

Paging a CSV with file_tables.scan parses the whole file on every call. On
the hosted server (1 vCPU, 2 GiB) Ottawa's two 311 files (343,658 and
372,070 rows) took 6 s and 14 s a page from cache, and two parses at once
held Python's GIL so long that an unrelated StatCan call went from under a
second to 12.7 s (local load test of the hosted image, 2026-12-04).

Here a table is parsed once, by file_tables' own CSV reader so that rows,
header detection and cell text stay exactly what scan_rows sees, and written
as Parquet: one row per CSV record with its raw cells, the cells in
file_tables.normal form (for filters) and casefolded (for `contains`). The
parse runs in a child process at lower priority, so it neither holds the
server's GIL nor takes the CPU from requests already running. Each page is
then a DuckDB query, which releases the GIL.

A table is stored under the SHA-256 of its bytes, so a re-published file is
a new entry and an unchanged re-download reuses the old one. The folder
keeps its total under a budget, dropping the least recently used tables.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import anyio

from maplestats_mcp.shared import duck, file_tables, upstream_wait
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError
from maplestats_mcp.shared.executor import run_in_pool
from maplestats_mcp.shared.fr_typography import call_error

# A JSON line holds a record's cells three times. DuckDB's JSON reader allocates
# buffers of twice this size, so it sets most of the conversion's memory: 64 MiB
# peaked at 455 MiB on Ottawa's 55 MB current-year 311 file.
_MAX_JSON_LINE = 16 * 1024 * 1024
# Measured in the hosted image (2026-12-04): Ottawa's 55 and 59 MB 311 files peak
# at about 365 MiB of child process with 256MB, 305 MiB with 192MB (fails at 128MB).
_CONVERT_MEMORY = "256MB"
_COLUMNS = "{n: 'BIGINT', f: 'BOOLEAN', raw: 'VARCHAR[]', norm: 'VARCHAR[]', fold: 'VARCHAR[]'}"

_conversions: dict[str, asyncio.Task[Path]] = {}
# One conversion at a time per server: each child process holds a few hundred MiB.
_CONVERSION_SLOT = anyio.CapacityLimiter(1)


def _sql_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def convert(source: Path, target: Path, strict: bool) -> None:
    """Write every record of the CSV at `source` to `target` as Parquet.

    `n` numbers the records from 0 and `f` says whether any cell is filled:
    scan_rows skips empty records but counts them when it looks for the header.
    """
    staged = target.with_name(target.name + ".jsonl.part")
    part = target.with_name(target.name + ".part")
    try:
        body = source.read_bytes()
        with staged.open("w", encoding="utf-8", newline="\n") as out:
            for n, row in enumerate(file_tables.csv_rows(body, strict=strict)):
                record = {
                    "n": n,
                    "f": any(row),
                    "raw": row,
                    "norm": [file_tables.normal(cell) for cell in row],
                    "fold": [cell.casefold() for cell in row],
                }
                out.write(json.dumps(record, ensure_ascii=False))
                out.write("\n")
        del body
        with duck.connect() as connection:
            # One thread, and no insertion order to keep (every query sorts on n):
            # DuckDB then streams the JSON to Parquet instead of buffering it.
            connection.execute("SET threads=1")
            connection.execute("SET preserve_insertion_order=false")
            connection.execute(f"SET memory_limit='{_CONVERT_MEMORY}'")
            connection.execute(
                f"COPY (SELECT * FROM read_json('{_sql_path(staged)}', "
                f"format='newline_delimited', columns={_COLUMNS}, "
                f"maximum_object_size={_MAX_JSON_LINE})) "
                f"TO '{_sql_path(part)}' (FORMAT parquet, COMPRESSION zstd)"
            )
        part.replace(target)
    except (InvalidInput, UpstreamError):
        raise
    except Exception as exc:
        # The same message file_tables.scan gives for a file it cannot read.
        raise call_error(
            UpstreamError,
            f"could not read the file: {exc}",
            f"impossible de lire le fichier : {exc}",
        ) from exc
    finally:
        staged.unlink(missing_ok=True)
        part.unlink(missing_ok=True)


def _convert_in_child(source: str, target: str, strict: bool) -> None:
    # Lower priority than the server, so requests already running keep the CPU.
    if sys.platform != "win32":
        os.nice(10)
    convert(Path(source), Path(target), strict)


async def _convert_elsewhere(source: Path, target: Path, strict: bool) -> None:
    pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
    try:
        await asyncio.get_running_loop().run_in_executor(
            pool, _convert_in_child, str(source), str(target), strict
        )
    except BrokenProcessPool as exc:
        # The system kills the child when memory runs out.
        raise call_error(
            UpstreamError,
            "the server stopped while preparing this file, most likely for lack of memory. "
            "Fix: make the same call again in a few minutes; if it fails again, download the "
            "file and read it on your computer.",
            "le serveur s'est arrêté pendant la préparation de ce fichier, sans doute faute de "
            "mémoire. Solution : refaites le même appel dans quelques minutes ; s'il échoue "
            "encore, téléchargez le fichier et lisez-le sur votre ordinateur.",
        ) from exc
    finally:
        await run_in_pool(pool.shutdown)


def _enforce_cap(root: Path, keep: Path, max_bytes: int) -> None:
    tables = sorted(root.glob("*.parquet"), key=lambda p: p.stat().st_mtime)
    total = sum(p.stat().st_size for p in tables)
    for path in tables:
        if total <= max_bytes:
            break
        if path != keep:
            total -= path.stat().st_size
            path.unlink(missing_ok=True)


async def _build(table: bytes, target: Path, strict: bool, max_bytes: int) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    source = target.with_name(target.name + ".csv.part")
    async with _CONVERSION_SLOT:
        await run_in_pool(source.write_bytes, table)
        try:
            await _convert_elsewhere(source, target, strict)
        finally:
            source.unlink(missing_ok=True)
            # convert() deletes these itself, unless its process was killed.
            target.with_name(target.name + ".jsonl.part").unlink(missing_ok=True)
            target.with_name(target.name + ".part").unlink(missing_ok=True)
    _enforce_cap(target.parent, target, max_bytes)
    return target


def _forget(name: str, task: asyncio.Task[Path]) -> None:
    if _conversions.get(name) is task:
        del _conversions[name]


async def local_table(table: bytes, *, strict: bool, root: Path, max_bytes: int) -> Path:
    """The Parquet copy of a CSV table, converting it on first use.

    A conversion that outlives the caller's timeout keeps running (upstream_wait.shared),
    so a retry finds it finished, as in on_fir/store.py.
    """
    digest = await run_in_pool(lambda: hashlib.sha256(table).hexdigest()[:32])
    target = root / f"{digest}{'-strict' if strict else ''}.parquet"
    if target.exists():
        target.touch()
        return target
    task = _conversions.get(target.name)
    if task is None or task.done():
        task = asyncio.create_task(_build(table, target, strict, max_bytes))
        _conversions[target.name] = task
        # A failed task holds its frames, and with them the file's bytes: drop it once done.
        task.add_done_callback(lambda done: _forget(target.name, done))
    return await upstream_wait.shared(task)


def query(
    path: Path,
    *,
    header_row: int | None,
    header_rows: int,
    columns: list[str] | None,
    filters: dict[str, str] | None,
    contains: str | None,
    offset: int,
    limit: int,
    max_page_cells: int | None = None,
) -> file_tables.ScanResult:
    """What file_tables.scan returns for the same CSV and arguments."""
    source = f"read_parquet('{_sql_path(path)}')"
    with duck.connect() as connection:
        connection.execute("SET threads=1")
        # The header comes from scan_rows itself, on the rows it would buffer: the
        # same guess, names, errors for unknown columns and page-size limit.
        head_size = max(file_tables.HEADER_SEARCH_ROWS, (header_row or 0) + header_rows)
        buffer = [
            row[0]
            for row in connection.execute(
                f"SELECT raw FROM {source} ORDER BY n LIMIT ?", [head_size]
            ).fetchall()
        ]
        head = file_tables.scan_rows(
            buffer,
            csv_like=True,
            header_row=header_row,
            header_rows=header_rows,
            columns=columns,
            filters=filters,
            contains=contains,
            offset=0,
            limit=limit,
            max_page_cells=max_page_cells,
        )
        names = head.all_columns
        index = {file_tables.normal(name): i for i, name in enumerate(names)}
        chosen = [names.index(name) for name in head.columns]
        start = 0 if head.header_row is None else head.header_row - 1 + header_rows

        # Data records are the filled ones after the header block.
        conditions = ["n >= ?", "f"]
        params: list[object] = [start]
        for name, value in (filters or {}).items():
            conditions.append(f"coalesce(norm[{index[file_tables.normal(name)] + 1}], '') = ?")
            params.append(file_tables.normal(value))
        needle = file_tables.normal(contains) if contains else None
        if needle:
            conditions.append(
                f"len(list_filter(fold, lambda cell: contains(cell, {_literal(needle)}))) > 0"
            )
        matching = " AND ".join(conditions)
        scanned, total = connection.execute(
            f"SELECT count(*) FILTER (WHERE f), count(*) FILTER (WHERE {matching}) "
            f"FROM {source} WHERE n >= ?",
            [*params, start],
        ).fetchone() or (0, 0)
        page: list[dict[str, str]] = []
        if limit:
            for (raw,) in connection.execute(
                f"SELECT raw FROM {source} WHERE {matching} ORDER BY n LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall():
                page.append(
                    {
                        names[i]: (raw[i][: file_tables.CELL_MAX_CHARS] if i < len(raw) else "")
                        for i in chosen
                    }
                )
    return file_tables.ScanResult(
        header_row=head.header_row,
        all_columns=names,
        columns=head.columns,
        rows=page,
        total_rows=int(total),
        capped=int(scanned) > file_tables.MAX_SCAN_ROWS,
    )
