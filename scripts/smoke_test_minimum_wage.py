"""Live smoke test for the minimum_wage module, against open.canada.ca (not mocks).

Usage:
    uv run python scripts/smoke_test_minimum_wage.py
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date

from maplestats_mcp.modules.minimum_wage import client, constants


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
    history = await client.get_rates(
        start_date=date(1965, 1, 1), end_date=date(2100, 1, 1), limit=700
    )
    ok &= _report(
        "the whole history", history.rates_matched >= 597, f"{history.rates_matched} rates"
    )
    print("ALL OK" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
