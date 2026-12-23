"""Live smoke test for the Global Affairs Canada sanctions list module (EN and FR).

uv run python scripts/smoke_test_gac_sanctions.py
"""

from __future__ import annotations

import asyncio
import sys

from maplestats_mcp.modules.gac_sanctions import client


async def main() -> int:
    ok = True

    # confirmed live 2026-12-23: 5,830 records, 731 ships, 19 regulations
    summary = await client.summarize()
    print(f"OK: {summary.total_listings} listings under {len(summary.rows)} regulations")
    print(f"    {summary.persons} people, {summary.entities} entities, {summary.ships} ships")
    ok &= summary.total_listings > 4000 and summary.ships > 300 and len(summary.rows) >= 10
    ok &= summary.provenance.as_of is not None

    years = await client.summarize(group_by="year", lang="fr")
    print(f"OK: fr years -> {[(row.group, row.listings) for row in years.rows]}")
    ok &= sum(row.listings for row in years.rows) == summary.total_listings

    ship = await client.search(imo_number="7612448")
    print(f"OK: IMO 7612448 -> {[(x.name, x.listed_on) for x in ship.listings]}")
    ok &= ship.total_matches == 1 and ship.listings[0].kind == "ship"

    entity = await client.search(query="ЛУКОЙЛ", lang="fr")
    print(f"OK: fr alias -> {[(x.name, x.match, x.listed_under) for x in entity.listings]}")
    ok &= any(x.match == "exact" and x.matched_on == "alias" for x in entity.listings)

    none = await client.search(query="Example Person Nobody")
    print(f"OK: unknown name -> {none.total_matches} matches, {len(none.notes)} notes")
    ok &= none.total_matches == 0

    newest = await client.search(country="Russie", limit=5)
    print(f"OK: newest under Russia -> {[x.listed_on for x in newest.listings]}")
    ok &= newest.returned_count == 5

    print("\nGAC SANCTIONS SMOKE TEST PASSED" if ok else "\nGAC SANCTIONS SMOKE TEST FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
