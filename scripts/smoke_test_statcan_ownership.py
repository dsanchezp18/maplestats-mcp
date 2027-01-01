"""Live smoke test for the statcan/ownership module.

Besides the tools, it checks on the whole file what StatCan does not document and the client
relies on: rows of a structure are together, each has one top, no level is skipped going
down, and investors come before the top.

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
        late = sum(
            b.level == 0 and a.level > 0 and a.structure == b.structure for a, b in pairwise(rows)
        )
        print(
            f"{len(rows):,} rows, {len(data.by_id):,} corporations, {structures:,} structures in "
            f"{blocks:,} blocks, {tops:,} tops, {orphans} rows without a direct owner, "
            f"{late} investors after the top"
        )
        # Which corporation does an investor row belong to: the one below it or the one above?
        runs = []
        i = 0
        while i < len(rows):
            if not rows[i].investor:
                i += 1
                continue
            j = i
            while j < len(rows) and rows[j].investor and rows[j].structure == rows[i].structure:
                j += 1
            runs.append((i, j))
            i = j
        for label, top in (("investors before the top", True), ("inside the tree", False)):
            chosen = [
                (s, e) for s, e in runs if (s == 0 or rows[s - 1].structure != rows[s].structure) == top
            ]
            for side in ("below", "above"):
                sums = []
                none = 0
                for s, e in chosen:
                    at = e if side == "below" else s - 1
                    if not 0 <= at < len(rows) or rows[at].structure != rows[s].structure:
                        none += 1
                        continue
                    sums.append(rows[at].percent + sum(r.percent for r in rows[s:e]))
                print(
                    f"{label}, {side}: {len(chosen)} runs, {none} without a neighbour, "
                    f"{sum(x > 100.5 for x in sums)} over 100%, "
                    f"{sum(99 <= x <= 100.5 for x in sums)} at 99-100%, "
                    f"{sum(rows[e if side == 'below' else s - 1].percent == 100 for s, e in chosen if 0 <= (e if side == 'below' else s - 1) < len(rows))} neighbours already at 100%"
                )
        shown = [(s, e) for s, e in runs if s and rows[s - 1].structure == rows[s].structure]
        for s, e in shown[:: max(1, len(shown) // 6)][:6]:
            print("---")
            for r in rows[max(0, s - 3) : e + 3]:
                print("  ", r.structure, r.level, r.investor, r.percent, r.comment, r.id, r.top, r.name)
        ok &= len(rows) > 40_000 and blocks == structures == tops and orphans == 0 and late == 0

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
