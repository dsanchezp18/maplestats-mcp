"""Live smoke test for the cpi module, against StatCan's WDS (not mocks).

Usage:
    uv run python scripts/smoke_test_cpi.py
"""

from __future__ import annotations

import asyncio
import sys

from maplestats_mcp.modules.cpi import client, constants
from maplestats_mcp.modules.cpi.schemas import SpendingItem
from maplestats_mcp.modules.statcan.wds import client as wds


def _report(label: str, passed: bool, detail: str) -> bool:
    print(f"{'OK' if passed else 'FAIL'}: {label} -> {detail}")
    return passed


async def _names(table: int, dimension: int) -> dict[int, str]:
    metadata = await wds.get_cube_metadata(table, dimension=dimension, member_limit=500)
    return {
        m.member_id: m.member_name_en
        for d in metadata.dimensions
        if d.dimension_position_id == dimension
        for m in d.members or []
    }


async def main() -> int:
    ok = True
    for household in constants.HOUSEHOLDS:
        r = await client.personal_index(
            household=household, spending=None, trend_months=60, lang="en"
        )
        ok &= _report(
            household,
            len(r.categories) == 20 and 0 < r.estimate_percent + 5 < 20,
            f"{r.period}: {r.estimate_percent} (official {r.official_percent}); "
            f"not published: {r.not_entered}",
        )
        if household == "all":
            gaps = [abs(t.estimate_percent - t.official_percent) for t in r.trend]
            late = [
                abs(t.estimate_percent - t.official_percent)
                for t in r.trend
                if t.period >= "2023-01"
            ]
            ok &= _report("gap to the CPI since 2023", max(late) < 0.75, f"{max(late):.2f}")
            print(f"   whole trend: {max(gaps):.2f}")
    typed = [
        SpendingItem(category="rent", amount=1500),
        SpendingItem(category="groceries", amount=600),
    ]
    r = await client.personal_index(household=None, spending=typed, trend_months=1, lang="fr")
    ok &= _report("typed spending, in French", len(r.categories) == 2, f"{r.estimate_percent}")
    # A new basket or survey can renumber products: the names must still be these.
    products = await _names(constants.INDEX_TABLE, 2)
    spending = await _names(constants.SPENDING_TABLE, 4)
    names = {80: "Rented", 85: "Mortgage interest", 86: "replacement", 177: "Private", 247: "Educ"}
    ok &= _report(
        "CPI product names", all(v in products.get(k, "") for k, v in names.items()), str(names)
    )
    names = {8: "Rented", 57: "Mortgage paid", 60: "Property", 24: "Private", 27: "Direct health"}
    ok &= _report(
        "survey category names", all(v in spending.get(k, "") for k, v in names.items()), str(names)
    )
    print("ALL OK" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
