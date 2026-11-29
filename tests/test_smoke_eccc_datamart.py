"""scripts/smoke_test_eccc_datamart.py: the ten-year NPRI table is found by pattern, not pinned.

The publisher renames the file each year (2015-2024 became 2016-2025, seen live 2026-11-28),
so the script browses the folder and picks the Province/Air CSV from the names.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import SimpleNamespace

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "smoke_test_eccc_datamart.py"
spec = importlib.util.spec_from_file_location("smoke_eccc_datamart", SCRIPT)
assert spec is not None and spec.loader is not None
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


def _file(name: str, kind: str = "table") -> SimpleNamespace:
    return SimpleNamespace(name=name, kind=kind)


def _pick(*names: str) -> str | None:
    found = smoke.newest_air_table([_file(n) for n in names])
    return found.name if found else None


def test_the_script_pins_no_file_name_with_a_year_range():
    assert not re.search(r"Province_Air_\d{4}-\d{4}", SCRIPT.read_text(encoding="utf-8"))


def test_the_latest_year_in_the_names_wins_not_the_name_order():
    assert _pick(
        "NPRI-INRP_Province_Air_2015-2024.csv",
        "NPRI-INRP_Province_Air_2016-2025.csv",
        "NPRI-INRP_Province_LandSol_2016-2025.csv",
        "NPRI-INRP_IndustryIndustrie_Air_2016-2025.csv",
        "NPRI-INRP_Province_Air_2016-2025.xlsx",
    ) == ("NPRI-INRP_Province_Air_2016-2025.csv")
    # A range that sorts first by name but ends later still wins; so does a name whose
    # first four digits are a later year than the one it ends in.
    assert _pick("Province_Air_2008-2020.csv", "Province_Air_2010-2012.csv") == (
        "Province_Air_2008-2020.csv"
    )
    assert _pick("2019_Province_Air_2010-2012.csv", "Province_Air_2008-2020.csv") == (
        "Province_Air_2008-2020.csv"
    )


def test_the_plain_table_wins_over_a_variant_that_also_matches():
    assert _pick(
        "NPRI-INRP_Province_Air_Revised_2017-2026.csv", "NPRI-INRP_Province_Air_2016-2025.csv"
    ) == ("NPRI-INRP_Province_Air_2016-2025.csv")


def test_nothing_matching_picks_nothing():
    assert _pick("readme.csv", "NPRI-INRP_Province_Water_2016-2025.csv") is None
    folder = smoke.newest_air_table([_file("NPRI-INRP_Province_Air_2016-2025.csv", "folder")])
    assert folder is None
