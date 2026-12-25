"""Live smoke test for the minimum_wage module, against open.canada.ca (not mocks).

Usage:
    uv run python scripts/smoke_test_minimum_wage.py
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date

from maplestats_mcp.modules.minimum_wage import client, constants
from maplestats_mcp.shared.http import api_get

# The data behind ESDC's own minimum wage site, updated between two exports of the open data
# file: read here only to notice a rate that file (and constants.CORRECTIONS) lacks.
ESDC_SITE = "https://minwage-salairemin.service.canada.ca/en/data/minimum_wage.json"


def _report(label: str, passed: bool, detail: str) -> bool:
    print(f"{'OK' if passed else 'FAIL'}: {label} -> {detail}")
    return passed


async def main() -> int:
    ok = True
    now = await client.get_rates()
    ok &= _report(
        "every jurisdiction has a rate today",
        {r.code for r in now.rates} == set(constants.JURISDICTIONS)
        and all(r.wage is not None and 10 < r.wage < 40 for r in now.rates),
        ", ".join(f"{r.code} {r.wage}" for r in now.rates),
    )
    # Published facts that do not change: Quebec's 6.90 of October 1998, Alberta's 15.00 of
    # October 2018 (the file dates it 2018-10-01).
    quebec = await client.get_rates(["Québec"], date(2000, 1, 1), lang="fr")
    ok &= _report(
        "Quebec 2000, in French", [r.wage for r in quebec.rates] == [6.9], str(quebec.rates)
    )
    alberta = await client.get_rates(["AB"], date(2024, 1, 1))
    ok &= _report("Alberta 2024", [r.wage for r in alberta.rates] == [15.0], str(alberta.rates))
    bc = await client.get_rates(["BC"], date(2025, 12, 1))
    ok &= _report("B.C. December 2025", [r.wage for r in bc.rates] == [17.85], str(bc.rates))
    history = await client.get_rates(
        start_date=date(1965, 1, 1), end_date=date(2100, 1, 1), limit=700
    )
    ok &= _report(
        "the whole history", history.rates_matched >= 597, f"{history.rates_matched} rates"
    )
    site = (await api_get(ESDC_SITE))["data"]
    names = {
        p["prov_id"]: "federal" if p["english_name"] == "Federal" else p["english_name"]
        for p in site["provinces"]
    }
    ours = {(r.code, r.effective_date, r.wage) for r in history.rates}
    missing = []
    for row in site["wages"]:
        # General hourly rates; before 2000 the site also splits some by group or place.
        start = row["effective_date"][:10].replace("/", "-")
        if row["minimum_wage_ind"] != 1 or row["rt_rate_type_id"] != 1 or start < "2000":
            continue
        day = date.fromisoformat(start)
        (code,) = client._jurisdiction_codes([names[row["prov_prov_id"]]], "en")
        if (code, day, row["minimum_wage_amount"]) not in ours:
            missing.append(f"{code} {day} {row['minimum_wage_amount']}")
    # Dated 2026-06-01 on the site too; constants.CORRECTIONS moves it to 2025-06-01.
    missing = [m for m in missing if m != "BC 2026-06-01 17.85"]
    ok &= _report("every rate on ESDC's site since 2000", not missing, f"missing: {missing}")
    print("ALL OK" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
