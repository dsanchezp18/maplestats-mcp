"""A whole StatCan table, downloaded once and kept as Parquet."""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import httpx
import polars as pl

from maplestats._version import __version__
from maplestats.client import Client, MapleStatsError
from maplestats.tidy import clean_names


def cache_dir() -> Path:
    """MAPLESTATS_CACHE, else the user's cache folder."""
    if set_by_user := os.environ.get("MAPLESTATS_CACHE"):
        return Path(set_by_user)
    if sys.platform == "win32" and (local := os.environ.get("LOCALAPPDATA")):
        return Path(local) / "maplestats" / "cache"
    return Path.home() / ".cache" / "maplestats"


def _product_id(table: str | int) -> int:
    digits = re.sub(r"\D", "", str(table))
    if len(digits) not in (8, 10):
        raise MapleStatsError(f'"{table}" is not a table number such as "14-10-0287".')
    return int(digits[:8])


def _fetch_zip(url: str, path: Path, transport: httpx.BaseTransport | None) -> None:
    """Save StatCan's zip; its bot check is reported, never worked around."""
    with (
        httpx.Client(
            follow_redirects=True,
            timeout=600,
            headers={"user-agent": f"maplestats-python/{__version__}"},
            transport=transport,
        ) as http,
        http.stream("GET", url) as response,
    ):
        challenged = "cf-mitigated" in response.headers
        if response.status_code == 200 and not challenged:
            with path.open("wb") as handle:
                for block in response.iter_bytes():
                    handle.write(block)
    if not path.exists() or not zipfile.is_zipfile(path):
        raise MapleStatsError(
            f"Statistics Canada did not send the file (HTTP {response.status_code}), "
            "as when it asks for a person to pass a bot check. Download "
            f"{url} in a web browser, then pass its path: "
            'ms.download(table, zip="path/to/file.zip").'
        )


def _to_parquet(archive: Path, product: int, lang: str, out: Path) -> None:
    """Stream the zip's data CSV into a Parquet file beside `out`, then move it."""
    with tempfile.TemporaryDirectory(dir=out.parent) as work:
        csv_path = Path(work) / "table.csv"
        with zipfile.ZipFile(archive) as zipped:
            member = f"{product}.csv"
            if member not in zipped.namelist():
                raise MapleStatsError(f"No {member} in {archive}.")
            with zipped.open(member) as source, csv_path.open("wb") as target:
                shutil.copyfileobj(source, target)
        # Every column is read as text: codes keep their zeros. Numbers follow.
        data = pl.scan_csv(
            csv_path, separator=";" if lang == "fr" else ",", infer_schema=False
        )
        names = data.collect_schema().names()
        data = data.rename(dict(zip(names, clean_names(names), strict=True)))
        columns = data.collect_schema().names()
        value = "valeur" if lang == "fr" else "value"
        casts = (
            [pl.col(value).cast(pl.Float64, strict=False)] if value in columns else []
        )
        casts += [
            pl.col(name).cast(pl.Int32, strict=False)
            for name in ("scalar_id", "decimals")
            if name in columns
        ]
        part = Path(work) / "table.parquet"
        data.with_columns(casts).sink_parquet(part)
        part.replace(out)


def download(
    table: str | int,
    client: Client,
    lang: str = "en",
    zip: str | os.PathLike[str] | None = None,
    refresh: bool = False,
    cache: str | os.PathLike[str] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> pl.LazyFrame:
    product = _product_id(table)
    folder = Path(cache) if cache else cache_dir()
    path = folder / f"{product}-{lang}.parquet"
    if path.exists() and not refresh and zip is None:
        return pl.scan_parquet(path)
    if zip is not None and not Path(zip).is_file():
        raise MapleStatsError(f"No file at {zip}.")
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as work:
        if zip is None:
            link = client.call_tool(
                "wds_get_full_table_download", product_id=product, lang=lang
            )
            archive = Path(work) / "table.zip"
            _fetch_zip(link["download_url"], archive, transport)
        else:
            archive = Path(zip)
        _to_parquet(archive, product, lang, path)
    return pl.scan_parquet(path)
