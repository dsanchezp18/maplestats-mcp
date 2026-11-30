"""Live smoke test for the irb module: the IRB's yearly claims tables on irb-cisr.gc.ca
(the default source, under the IRB's non-commercial terms) and the open-data decision files
on open.canada.ca (Open Government Licence - Canada), for both tools, in English and French.

Usage:
    uv run python scripts/smoke_test_irb.py
"""

from __future__ import annotations

import asyncio
import sys

from _smoke_common import report_skipped_hosts, skip_outage, verdict

from maplestats_mcp.modules.irb import client
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)


async def run() -> bool:
    ok = True

    quarters = await client.list_quarters()
    last = quarters.claims_years[-1]
    print(
        f"OK: irb_list_quarters -> years {quarters.claims_years[0].year}-{last.year}, last "
        f"period {last.period!r} (Q{last.through_quarter}, partial={last.partial_year}), "
        f"{len(quarters.snapshot_files)} files, latest snapshot {quarters.latest_snapshot}"
    )
    # confirmed live 2026-11-28: 2013 to 2026, 36 files, snapshots 2020Q4 to 2026Q3
    ok &= quarters.claims_years[0].year == 2013 and last.year >= 2026
    ok &= len(quarters.snapshot_files) >= 36 and quarters.latest_snapshot is not None
    ok &= any(f.datastore_active for f in quarters.snapshot_files)
    # Only the latest year's page is opened, so only it has a pending date.
    ok &= all(y.pending_as_of is None for y in quarters.claims_years[:-1])
    ok &= last.pending_as_of is not None

    total = await client.get_rpd_outcomes()
    row = total.rows[0]
    print(
        f"OK: irb_get_rpd_outcomes (Total, {row.year}) -> referred {row.referred}, accepted "
        f"{row.accepted}, finalized {row.finalized_total}, pending {row.pending}, rate "
        f"{row.acceptance_rate_pct}%"
    )
    ok &= row.country == "Total" and row.finalized_total is not None and row.pending is not None
    ok &= total.totals is not None and total.totals.covers.startswith(str(row.year))
    # The default table is the HTML one and says whose terms it falls under.
    terms = total.provenance.licence or ""
    print(f"OK: default table {total.table!r}, commercial use {total.provenance.commercial_use}")
    ok &= total.table == "claims" and "non-commercial" in terms
    ok &= total.provenance.commercial_use == "not_allowed"

    haiti = await client.get_rpd_outcomes("HTI", year_from=2023, year_to=2025)
    print(f"OK: Haiti 2023-2025 -> {[(r.year, r.accepted) for r in haiti.rows]}")
    # confirmed live 2026-11-28: Haiti 2025 accepted 4,511 of 6,393 finalized
    ok &= [r.year for r in haiti.rows] == [2023, 2024, 2025]
    ok &= haiti.rows[-1].accepted == 4511 and haiti.rows[-1].finalized_total == 6393
    ok &= haiti.totals is not None and not haiti.totals.partial_years

    french = await client.get_rpd_outcomes("Haïti", lang="fr")
    print(f"OK: Haïti (fr) -> {french.rows[0].country}, {french.years[0].period}")
    ok &= french.rows[0].iso3 == "HTI" and french.rows[0].country == "Haïti"

    everyone = await client.get_rpd_outcomes("all", year=2013, limit=500)
    suppressed = sum(1 for r in everyone.rows if "--" in r.markers.values())
    print(f"OK: all countries 2013 -> {everyone.total_matching} rows, {suppressed} suppressed")
    ok &= everyone.total_matching > 150 and suppressed > 50 and not everyone.truncated
    # A suppressed value is never a zero.
    ok &= all(
        getattr(r, name) is None for r in everyone.rows for name in r.markers if name != "row"
    )

    decisions = await client.get_rpd_outcomes("Haiti", year=2025, table="decisions")
    d = decisions.rows[0]
    print(
        f"OK: decisions snapshot {decisions.snapshot} -> Haiti 2025 positive {d.positive}, "
        f"negative {d.negative}, other {d.other}"
    )
    ok &= d.positive == 4511 and d.negative == 1274 and d.other is not None
    # Positive and negative are the claims table's accepted and rejected; only other differs.
    claims_2025 = haiti.rows[-1]
    ok &= (d.positive, d.negative) == (claims_2025.accepted, claims_2025.rejected)
    abandoned, withdrawn = claims_2025.abandoned, claims_2025.withdrawn_and_other
    ok &= abandoned is not None and withdrawn is not None
    ok &= abandoned is None or withdrawn is None or d.other != abandoned + withdrawn
    ok &= "Open Government Licence" in (decisions.provenance.licence or "")
    ok &= decisions.provenance.commercial_use == "allowed"
    # The files cover every decision since 2013, not only the claims tables' scope.
    ok &= "since 2013" in (decisions.provenance.coverage or "")

    decisions_fr = await client.get_rpd_outcomes(
        "Haïti", table="decisions", snapshot="2026Q1", lang="fr"
    )
    print(f"OK: decisions 2026Q1 (fr) -> {decisions_fr.years[-1].period}")
    ok &= decisions_fr.years[-1].partial_year and decisions_fr.years[-1].through_quarter == 1

    # A "--" can hide 20 or more: what the shown outcomes leave of the total finalized is
    # more than the blank cells could hold if each were under 20 (Albania 2025: 39 left
    # for two blanks), and the blank cells are still null, never a number.
    recent = await client.get_rpd_outcomes("all", year=2025, limit=500)
    hidden = 0
    for r in recent.rows:
        blanks = [n for n, m in r.markers.items() if m == "--"]
        if r.finalized_total is None or not blanks or "referred" in blanks:
            continue
        shown = [r.accepted, r.rejected, r.abandoned, r.withdrawn_and_other]
        left = r.finalized_total - sum(v for v in shown if v is not None)
        if left > 19 * len(blanks):
            hidden += 1
    print(f"OK: 2025 rows whose '--' cells must hide a count of 20 or more: {hidden}")
    ok &= hidden >= 1

    # A row without a state matches by its English or French label, whichever the page.
    stateless_fr = await client.get_rpd_outcomes("Stateless", year_from=2024, lang="fr")
    stateless_en = await client.get_rpd_outcomes("Apatride", year_from=2024)
    print(
        f"OK: Stateless on the French page -> {stateless_fr.matched_countries}, Apatride on "
        f"the English page -> {stateless_en.matched_countries}"
    )
    ok &= stateless_fr.matched_countries == ["Apatride"]
    ok &= stateless_en.matched_countries == ["Stateless"]
    unknown_en = await client.get_rpd_outcomes("Inconnu", year_from=2013, table="decisions")
    unknown_fr = await client.get_rpd_outcomes(
        "Unknown", year_from=2013, table="decisions", lang="fr"
    )
    print(
        f"OK: decisions Inconnu (en) -> {unknown_en.matched_countries}, Unknown (fr) -> "
        f"{unknown_fr.matched_countries}"
    )
    ok &= unknown_en.matched_countries == ["Unknown"]
    ok &= unknown_fr.matched_countries == ["Inconnu"]

    try:
        await client.get_rpd_outcomes("Atlantis")
        ok = False
    except NotFound:
        print("OK: unknown country -> NotFound")
    try:
        await client.get_rpd_outcomes(year=2012)
        ok = False
    except InvalidInput:
        print("OK: year before 2013 -> InvalidInput")
    return ok


async def main() -> int:
    ok = True
    try:
        ok = await run()
    except (UpstreamError, UpstreamUnavailable) as exc:  # an outage is a skip
        skip_outage("irb", exc)
        report_skipped_hosts("smoke_test_irb.py", exc)
    return verdict("IRB", ok)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
