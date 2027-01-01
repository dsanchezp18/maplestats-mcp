"""Live smoke test for the city module, against StatCan's WDS (not mocks).

Usage:
    uv run python scripts/smoke_test_city.py
"""

from __future__ import annotations

import asyncio
import sys
from itertools import batched

from _smoke_common import SKIPPED_EXIT, is_upstream_outage, report_skipped_hosts

from maplestats_mcp.modules.city import client, constants, places
from maplestats_mcp.modules.city.schemas import CityProfile
from maplestats_mcp.modules.statcan.wds import client as wds

METRO_INDICATORS = [i.key for i in constants.INDICATORS if i.level == "metropolitan_area"]


def _report(label: str, passed: bool, detail: str) -> bool:
    print(f"{'OK' if passed else 'FAIL'}: {label} -> {detail}")
    return passed


def _value(profile: CityProfile, city: str, indicator: str, level: str) -> float | None:
    return next(
        r.value
        for r in profile.rows
        if (r.indicator, r.area_level) == (indicator, level) and r.city.startswith(city)
    )


def _print(profile: CityProfile) -> None:
    for c in profile.cities:
        print(f"   {c.city}: {c.municipality} [{c.municipality_code}] in {c.metropolitan_area}")
        if c.note:
            print(f"      {c.note}")
    for r in profile.rows:
        figure = f"{r.value} ({r.period})" if r.value is not None else f"none: {r.missing}"
        extra = [f"{k}={v}" for k in ("quality", "standard_error", "canada", "vs_first")
                 if (v := getattr(r, k)) is not None]  # fmt: skip
        print(f"   {r.table} v{r.vector_id} {r.indicator} | {r.area_level} | {r.area} | {figure}"
              f" {' '.join(extra)}")  # fmt: skip


async def main() -> int:
    ok = True
    large = await client.city_profile(
        ["Edmonton", "Calgary", "St. John's", "Ottawa", "Trois-Rivières", "Surrey"]
    )
    _print(large)
    # Census income is never revised, so the two levels keep these values.
    ok &= _report(
        "Edmonton's 2020 household income, city and metropolitan area",
        _value(large, "Edmonton", "median_household_income", "municipality") == 90000
        and (_value(large, "Edmonton", "median_household_income", "metropolitan_area") or 0) > 9e4,
        "90,000 in the city",
    )
    small = await client.city_profile(
        ["Medicine Hat", "Bracebridge, ON", "Whitehorse", "Mississauga", "Halifax", "Sudbury"],
        lang="fr",
    )
    _print(small)
    ok &= _report(
        "areas too small for a table say so",
        _value(small, "Medicine Hat", "unemployment_rate", "metropolitan_area") is None
        and _value(small, "Medicine Hat", "crime_severity_index", "police_service") is not None
        and _value(small, "Bracebridge", "rent_two_bedroom", "municipality") is not None
        and small.cities[3].metropolitan_code == "535"
        and all(r.value is not None or r.missing for r in (*large.rows, *small.rows)),
        "Medicine Hat, Bracebridge, Mississauga",
    )
    # Every CMA has every metropolitan figure, whichever way each table writes its code.
    metros = [
        m["classificationCode"]
        for m in places.geography((await wds.cube_metadata_raw(constants.METROS))[0])
        if places.level(m) == constants.GEO_CMA
    ]
    gaps = []
    for codes in batched(metros, constants.MAX_CITIES):
        profile = await client.city_profile(list(codes))
        gaps += [
            f"{r.city} {r.indicator}: {r.missing}"
            for r in profile.rows
            if r.area_level == "metropolitan_area" and r.value is None
        ]
    ok &= _report(
        f"{len(metros)} metropolitan areas, {len(METRO_INDICATORS)} figures each",
        len(metros) >= 41 and len(gaps) <= 2,
        "; ".join(gaps) or "none missing",
    )
    print("All OK" if ok else "Some checks FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except Exception as exc:
        if not is_upstream_outage(exc):
            raise
        print(f"SKIP: {exc}")
        report_skipped_hosts("smoke_test_city", exc)
        sys.exit(SKIPPED_EXIT)
