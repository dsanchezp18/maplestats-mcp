"""Live smoke test for the statcan/ownership module.

Besides the tools, it checks on the whole file what StatCan does not document and the client
relies on: rows of a structure are together, each has one top, almost no row skips a level
(2 did on 2027-01-01), and the investors of a structure hold at most 100% of it.

Usage:
    uv run python scripts/smoke_test_statcan_ownership.py
"""

from __future__ import annotations

import asyncio
import sys
from itertools import pairwise

from _smoke_common import skip_outage, verdict

from maplestats_mcp.modules.statcan.ownership import client


async def main() -> int:
    ok = True
    try:
        data, _ = await client._load()
        rows = data.rows
        blocks = 1 + sum(a.structure != b.structure for a, b in pairwise(rows))
        structures = len({r.structure for r in rows})
        tops = sum(r.level == 1 for r in rows)
        orphans = sum(r.level > 1 and r.owner < 0 for r in rows)
        stakes = [sum(rows[i].percent for i in found) for found in data.investors.values()]
        over = sum(stake > 100.5 for stake in stakes)
        full = sum(99 <= stake <= 100.5 for stake in stakes)
        print(
            f"{len(rows):,} rows, {len(data.by_id):,} corporations, {structures:,} structures in "
            f"{blocks:,} blocks, {tops:,} tops, {orphans} rows without a direct owner, "
            f"investors in {len(stakes):,} structures, holding 99-100% of {full:,} and more of {over}"
        )
        ok &= len(rows) > 40_000 and blocks == structures == tops and orphans <= 10 and over == 0

        found = await client.search_corporations("dormakaba canada")
        [canada] = found.corporations
        print(canada.name, canada.country_of_control, canada.controlling_parent)
        ok &= canada.country_of_control == "CHE"
        tree = await client.get_structure(canada.corporation_id, lang="fr")
        print([(o.name, o.percent) for o in tree.owners], tree.total_holdings)
        ok &= len(tree.owners) == 1 and tree.total_holdings > 0

        american = await client.search_corporations(country_of_control="USA", limit=1)
        print(f"{american.total_matched:,} corporations controlled from the USA")
        ok &= american.total_matched > 5_000
    except Exception as exc:  # noqa: BLE001 - only an outage is skipped
        skip_outage("www150.statcan.gc.ca", exc)
    return verdict("STATCAN OWNERSHIP", ok)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
