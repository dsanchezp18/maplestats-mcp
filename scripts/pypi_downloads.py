# ============================================================
# PyPI downloads of the local package, by week and by system
# Author: Daniel Sanchez
# Purpose: Count installs of maplestats-mcp (local use, `uvx maplestats-mcp`) from the
#          public pypistats.org API, for the monthly note. The hosted server's calls are
#          counted at /stats; local use is not, and no telemetry runs on users' machines.
#          pypistats keeps the last 180 days, removes mirror downloads, and cannot split
#          by installer (uv, pip); that split needs the PyPI BigQuery dataset.
# Inputs:  https://pypistats.org/api/packages/maplestats-mcp/{overall,system}
# Outputs: A weekly table and a system table on standard output
# Usage:   python scripts/pypi_downloads.py [--weeks 12]
# ============================================================

# %% 0. Setup
from __future__ import annotations

import argparse

import httpx
import polars as pl

PACKAGE = "maplestats-mcp"
API = f"https://pypistats.org/api/packages/{PACKAGE}"

parser = argparse.ArgumentParser()
parser.add_argument("--weeks", type=int, default=12)
weeks_shown = parser.parse_args().weeks

# %% 1. Read inputs
overall_json = httpx.get(f"{API}/overall", params={"mirrors": "false"}, timeout=30).json()
system_json = httpx.get(f"{API}/system", timeout=30).json()

daily = pl.DataFrame(overall_json["data"]).with_columns(pl.col("date").str.to_date())
by_system = pl.DataFrame(system_json["data"]).with_columns(pl.col("date").str.to_date())

# %% 2. Prepare data
# Weeks run Monday to Sunday and are labelled by their Monday; the current week is partial.
weekly = (
    daily.filter(pl.col("category") == "without_mirrors")
    .with_columns(week_start=pl.col("date").dt.truncate("1w"))
    .group_by("week_start")
    .agg(downloads=pl.col("downloads").sum(), days_counted=pl.col("date").n_unique())
    .sort("week_start")
    .tail(weeks_shown)
)

# pypistats labels a download whose system it could not read with the text "null".
system_total = (
    by_system.group_by("category")
    .agg(downloads=pl.col("downloads").sum())
    .sort("downloads", descending=True)
)

# %% 3. Write outputs
# ASCII borders, so the tables print on a Windows console (cp1252) too.
with pl.Config(
    tbl_rows=weeks_shown + 5, tbl_hide_dataframe_shape=True, tbl_formatting="ASCII_FULL"
):
    print(f"{PACKAGE} downloads per week, mirrors excluded (days_counted < 7: partial week)")
    print(weekly)
    print("\nDownloads by system, last 180 days")
    print(system_total)
