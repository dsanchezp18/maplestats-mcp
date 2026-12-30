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


# The download's headings, as ms.table names the same things.
_NAMES = {
    "en": {
        "geo": "geography",
        "vector": "vector_id",
        "uom": "unit",
        "scalar_factor": "scale",
    },
    "fr": {
        "periode_de_reference": "ref_date",
        "geo": "geographie",
        "valeur": "value",
        "vecteur": "vector_id",
        "unite_de_mesure": "unit",
        "facteur_scalaire": "scale",
        "coordonnee": "coordinate",
        "statut": "status",
        "symbole": "symbol",
        "decimales": "decimals",
    },
}


def _as_table(data: pl.LazyFrame, lang: str) -> pl.LazyFrame:
    """Column names and types as ms.table has them: ref_date is a Date."""
    names = data.collect_schema().names()
    renamed = {k: v for k, v in _NAMES[lang].items() if k in names}
    data = data.rename(renamed)
    names = data.collect_schema().names()
    if "vector_id" in names:
        number = pl.col("vector_id").str.strip_prefix("v")
        data = data.with_columns(number.cast(pl.Int64, strict=False))
    if "ref_date" in names:
        # "2024" and "2024-03" are the first day; a fiscal "2024/2025" stays text.
        first = data.select("ref_date").head(1).collect()
        ending = {4: "-01-01", 7: "-01", 10: ""}.get(
            len(first.item() or "") if first.height else 10
        )
        if ending is not None:
            day = pl.col("ref_date") + ending
            data = data.with_columns(day.str.to_date("%Y-%m-%d").alias("ref_date"))
    return data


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
        return _as_table(pl.scan_parquet(path), lang)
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
    return _as_table(pl.scan_parquet(path), lang)
