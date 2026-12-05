"""Live smoke test for the ECCC Data Catalogue file tree (eccc_datamart_).

Downloads the 11 MB GHGRP CSV and one 37-39 MB NPRI single-year CSV, so a run
takes one to two minutes. Checked by hand on 2026-10-03:
- GHGRP 2004-2024, 1,879 facilities in 2024; G10001 is Division Alma (Quebec).
- NPRI 2024: 59,556 rows, 7,738 facilities; facility 1 is Alberta-Pacific Forest
  Industries Inc. (AB).
The NPRI ten-year table is found by browsing its folder (the file name holds a year
range that changes with each release), then read with an Alberta filter.
"""

from __future__ import annotations

import asyncio
import re
import sys

from maplestats_mcp.modules.eccc_datamart import client, constants
from maplestats_mcp.shared.errors import InvalidInput

TEN_YEAR_FOLDER = (
    "/substances/plansreports/reporting-facilities-pollutant-release-and-transfer-data/"
    "ten-year-data-tables-by-province-industry-and-substance-releases"
)
# The Province x Air release table, whatever year range its name ends in.
AIR_TABLE = re.compile(r"province[_-]air.*\.csv$", re.IGNORECASE)
# The plain table, "..._Province_Air_<years>.csv", as against a variant of it.
PLAIN_AIR_TABLE = re.compile(r"province[_-]air[_-]\d{4}(?:-\d{4})?\.csv$", re.IGNORECASE)


def newest_air_table(entries):
    """The Province/Air table whose name ends in the latest year; the plain table wins over
    a variant that also matches (the year is the last four digits in the name)."""

    def rank(entry):
        years = re.findall(r"\d{4}", entry.name)
        return (bool(PLAIN_AIR_TABLE.search(entry.name)), int(years[-1]) if years else 0)

    tables = [e for e in entries if e.kind == "table" and AIR_TABLE.search(e.name)]
    return max(tables, key=rank, default=None)


async def main() -> int:
    failures = 0

    def check(ok: bool, label: str) -> None:
        nonlocal failures
        print(("OK: " if ok else "FAIL: ") + label)
        failures += 0 if ok else 1

    root = await client.browse("/")
    names = {e.name for e in root.entries}
    check({"air", "substances", "water", "climate"} <= names, f"browse / -> {sorted(names)}")

    # open.canada.ca links the GHG inventory folder on the catalogue's old host.
    inventory = await client.browse(
        "https://data-donnees.ec.gc.ca/data/substances/monitor/"
        "canada-s-official-greenhouse-gas-inventory/A-IPCC-Sector/"
    )
    check(
        any(e.path.endswith("/EN_GHG_IPCC_Canada.xlsx") for e in inventory.entries),
        f"browse GHG inventory through data-donnees.ec.gc.ca -> {inventory.files} files",
    )

    ghg_folder = await client.browse(constants.GHGRP_FOLDER)
    check(
        ghg_folder.catalogue_id is not None and ghg_folder.files >= 5,
        f"browse GHGRP -> {ghg_folder.files} files, catalogue {ghg_folder.catalogue_id}",
    )

    found = await client.search("pollutant release inventory")
    check(
        any("pollutant-release" in h.path for h in found.hits),
        f"search -> {found.total_hits} hits of {found.indexed_folders}, first "
        f"{found.hits[0].path if found.hits else None}",
    )
    french = await client.search("gaz à effet de serre", lang="fr")
    check(any("greenhouse" in h.path for h in french.hits), "search in French")

    readme = next(e for e in ghg_folder.entries if e.name.startswith("Lisez"))
    structure = await client.describe_file(
        f"{constants.GHGRP_FOLDER}/PDGES-GHGRP-Tableaux-Donnees-Data-Tables-2024.xlsx"
    )
    check(
        structure.total_sheets >= 1 and any(d.excerpt for d in structure.documentation),
        f"describe_file xlsx -> {structure.total_sheets} sheets, docs "
        f"{[d.name for d in structure.documentation]}",
    )
    rows = await client.read_file(readme.path, limit=3)
    check(rows.format == "csv" and bool(rows.all_columns), "read_file on the read-me CSV")

    # The ten-year files carry their year range in the name ("..._2015-2024.csv") and the
    # publisher issues a new one each year (the pinned 2015-2024 name was gone on
    # 2026-11-28), so the Province/Air CSV is found by browsing the folder and taking the
    # latest year in the names, never a year range written here.
    ten_year_folder = await client.browse(TEN_YEAR_FOLDER, limit=constants.ENTRIES_LIMIT_MAX)
    air_table = newest_air_table(ten_year_folder.entries)
    check(
        air_table is not None,
        f"browse ten-year folder -> {air_table.name if air_table else None} among "
        f"{[e.name for e in ten_year_folder.entries if e.kind != 'folder']}",
    )
    if air_table is not None:
        table = await client.read_file(
            air_table.path, filters={"Province / Province": "AB"}, limit=2
        )
        check(table.total_rows > 0, f"read_file {air_table.name} -> {table.total_rows} rows")

    try:
        await client.read_file(
            f"{constants.NPRI_BULK_FOLDER}/NPRI-INRP_ReleasesRejets_1993-present.csv"
        )
        check(False, "375 MB bulk file should be refused")
    except InvalidInput as exc:
        check("cap" in str(exc), f"bulk file refused: {exc}")

    ghg = await client.ghgrp_facilities(year=2024, province="AB", order="largest", limit=3)
    check(
        ghg.total_records > 500 and ghg.records[0].total_co2e is not None,
        f"ghgrp AB 2024 -> {ghg.total_records}, top {ghg.records[0].facility} "
        f"{ghg.records[0].total_co2e}",
    )
    alma = await client.ghgrp_facilities(ghgrp_id="G10001")
    check(len(alma.records) >= 10, f"ghgrp G10001 -> {len(alma.records)} years")

    npri = await client.npri_facilities(province="AB", substance="mercury", order="largest")
    check(
        npri.year >= 2024 and npri.total_records > 0,
        f"npri {npri.year} AB mercury -> {npri.total_records}, top "
        f"{npri.records[0].facility if npri.records else None}",
    )
    first = await client.npri_facilities(npri_id="1", limit=2, lang="fr")
    check(
        bool(first.records) and first.records[0].province == "AB",
        f"npri id 1 -> {first.records[0].facility if first.records else None}",
    )
    try:
        await client.npri_facilities(year=2010)
        check(False, "2010 should be refused")
    except InvalidInput:
        check(True, "npri 2010 refused with a note on the bulk files")

    print("ECCC DATAMART SMOKE TEST", "FAILED" if failures else "PASSED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
