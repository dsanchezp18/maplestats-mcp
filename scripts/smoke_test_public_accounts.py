"""Live smoke test for the public_accounts module: the newest, one middle and the oldest file.

Usage:
    uv run python scripts/smoke_test_public_accounts.py
"""

from __future__ import annotations

import asyncio
import sys

from _smoke_common import skip_outage, verdict

from maplestats_mcp.modules.public_accounts import client


async def main() -> int:
    ok = True
    try:
        newest = await client.search_transfer_payments(limit=5)
        programs = await client.list_transfer_programs(limit=5)
        print(
            f"{newest.fiscal_year}: {newest.total_matched:,} lines, ${newest.total_amount:,.0f} paid, "
            f"${newest.grouped_amount:,.0f} in grouped lines; {programs.total_matched} programs, "
            f"${programs.total_expenditure:,.0f}"
        )
        for p in newest.records:
            print(f"   {p.recipient}: ${p.amount:,.0f} ({p.program})")
        ok &= newest.total_matched > 20_000 and newest.grouped_amount > 0
        # The two columns are two views of the same money, so they must be close.
        ratio = newest.total_amount / programs.total_expenditure
        print(f"   payments / program totals = {ratio:.4f}")
        ok &= 0.9 < ratio < 1.1

        french = await client.search_transfer_payments(province="QC", limit=1, lang="fr")
        english = await client.search_transfer_payments(province="QC", limit=1)
        print(f"QC: {english.total_matched:,} lines, same in French: {french.total_matched:,}")
        ok &= english.total_matched == french.total_matched > 1_000

        # "Ville d'Ottawa": the word after an elision is found alone, with no row lost.
        alone = await client.search_transfer_payments(recipient="ottawa", lang="fr", limit=1)
        elided = await client.search_transfer_payments(recipient="d'ottawa", lang="fr", limit=1)
        print(
            f"'ottawa' in French: {alone.total_matched} lines, ${alone.total_amount:,.0f}; "
            f"'d'ottawa': {elided.total_matched} lines, ${elided.total_amount:,.0f}"
        )
        ok &= alone.total_matched > elided.total_matched > 0

        agriculture = await client.list_transfer_programs(department="agriculture", lang="fr")
        print(f"'agriculture' in French: {agriculture.total_matched} programs")
        ok &= agriculture.total_matched > 0

        for year, words in (("2017-2018", "nova scotia"), ("2002-2003", "ontario")):
            old = await client.search_transfer_payments(recipient=words, fiscal_year=year, limit=1)
            print(f"{year} {words!r}: {old.total_matched:,} lines, ${old.total_amount:,.0f}")
            ok &= old.total_matched > 0
    except Exception as exc:  # noqa: BLE001 - only an outage is skipped
        skip_outage("donnees-data.tpsgc-pwgsc.gc.ca", exc)
    return verdict("PUBLIC ACCOUNTS", ok)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
