"""Live smoke test for the research-council awards module (NSERC, SSHRC, CIHR).

Calls every client function against open.canada.ca and the councils' servers.
Expected values were read on 2026-11-28: NSERC FY2025 has 22,100 payment rows for
21,953 awards and $1,425,710,864 paid; SSHRC FY2024 has 11,906 rows for 11,899
awards; CIHR 2025-26 has 8,532 rows for 8,510 awards and $1,234,730,395 paid.

The councils' servers are read one request at a time (parallel ranges made them refuse
connections) into a local folder, so the 56.6 MB NSERC file takes about 170 s at the
330 KB/s measured per connection, past one call's 75 s budget. The call that runs
out of time raises UpstreamUnavailable and keeps the bytes it wrote; this script repeats
it, as an agent does, and prints how long each council's server took. The folder is a
fresh temporary one, so every run reads the files from the servers and leaves nothing.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable

from _smoke_common import skip_outage, verdict

from maplestats_mcp.modules.research_awards import client, files, store
from maplestats_mcp.shared.cache import approx_size
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamUnavailable

# Calls to finish the largest file: 170 s of reading in calls of 75 s, with room to spare.
MAX_CALLS = 5


async def timed[T](host: str, call: Callable[[], Awaitable[T]]) -> T:
    """Run a call, repeating it while it runs out of time, and print the seconds per host."""
    started = time.monotonic()
    for attempt in range(1, MAX_CALLS + 1):
        try:
            result = await call()
        except UpstreamUnavailable as exc:
            if attempt == MAX_CALLS:
                raise
            print(f"  {host}: call {attempt} stopped at {time.monotonic() - started:.0f} s: {exc}")
            continue
        print(f"TIMING {host}: {time.monotonic() - started:.1f} s in {attempt} call(s)")
        return result
    raise AssertionError("unreachable")


async def main() -> int:
    failures = 0
    with tempfile.TemporaryDirectory(prefix="research_awards_smoke_") as folder:
        os.environ["MAPLE_RESEARCH_AWARDS_CACHE_DIR"] = folder
        try:
            failures = await _checks()
            on_disk = sum(p.stat().st_size for p in store.cache_dir().iterdir())
            print(f"TIMING disk: {on_disk / 1e6:.1f} MB held in the folder at the end")
        except Exception as exc:  # noqa: BLE001 - only an outage is skipped
            skip_outage("research council files", exc)
    return verdict("RESEARCH AWARDS", not failures)


async def _checks() -> int:
    failures = 0

    def check(ok: bool, label: str) -> None:
        nonlocal failures
        print(("OK: " if ok else "FAIL: ") + label)
        failures += 0 if ok else 1

    listed = await client.list_files()
    kinds = {(f.council, f.kind) for f in listed.files}
    check(
        {("nserc", "awards"), ("sshrc", "partners"), ("cihr", "workbook")} <= kinds,
        f"list_files -> {listed.count} files, {listed.fiscal_years}",
    )
    year = await client.list_files(fiscal_year=2024, lang="fr")
    nserc = next(f for f in year.files if f.council == "nserc" and f.kind == "awards")
    check(
        len(year.files) == 7 and (nserc.size_bytes or 0) > 40_000_000,
        f"list_files(2024, fr) -> {len(year.files)} files; NSERC awards {nserc.size_bytes} bytes",
    )
    try:
        await client.list_files(fiscal_year=1980)
        check(False, "unknown fiscal year refused")
    except NotFound:
        check(True, "unknown fiscal year refused")

    # Each council on its own, so each server's time is read apart; the files stay cached
    # for the calls below.
    await timed("sshrc-crsh.canada.ca (6.9 MB)", lambda: client.summarize(councils=["sshrc"]))
    await timed("open.canada.ca (12 MB)", lambda: client.summarize(councils=["cihr"]))
    await timed("www.nserc-crsng.gc.ca (56.6 MB)", lambda: client.summarize(councils=["nserc"]))
    totals = await client.summarize()
    by_council = {g.key: g for g in totals.groups}
    check(
        set(by_council) == {"NSERC", "SSHRC", "CIHR"}
        and by_council["NSERC"].payment_rows > 15_000
        and 1.0e9 < by_council["NSERC"].amount_paid < 2.5e9
        and 0.8e9 < by_council["CIHR"].amount_paid < 2.5e9
        and by_council["NSERC"].distinct_awards <= by_council["NSERC"].payment_rows,
        "summarize by council -> "
        + "; ".join(
            f"{g.key} {g.payment_rows} rows, {g.distinct_awards} awards, ${g.amount_paid:,.0f}"
            for g in totals.groups
        ),
    )
    check(
        sum(g.payment_rows for g in totals.groups) == totals.totals.payment_rows
        and all(not f.in_year for f in totals.files_read),
        f"groups add up; files read {[(f.council, f.fiscal_year_label) for f in totals.files_read]}",
    )

    found = await client.search(query="permafrost", limit=5)
    check(
        found.totals.payment_rows > 20
        and all("permafrost" in f"{r.title} {r.keywords}".lower() for r in found.awards),
        f"search(permafrost) -> {found.totals.payment_rows} rows, "
        f"{found.totals.distinct_awards} awards",
    )
    person = await client.search(
        councils=["nserc"],
        institution="Université de Sherbrooke",
        program="Alliance Grants",
        include_team=True,
        include_summary=True,
        limit=3,
    )
    check(
        bool(person.awards)
        and all(r.institution == "Université de Sherbrooke" for r in person.awards)
        and any(r.partners for r in person.awards)
        and any(r.summary for r in person.awards),
        f"NSERC Alliance at Sherbrooke with team and summary -> {person.totals.payment_rows} rows",
    )
    french = await client.search(
        councils=["cihr"],
        province="QC",
        limit=2,
        include_team=True,
        include_summary=True,
        lang="fr",
    )
    check(
        bool(french.awards)
        and all(r.province_code == "QC" for r in french.awards)
        and french.awards[0].co_applicants is not None
        and "versement" in french.amount_definition,
        f"CIHR in French, Quebec -> {french.totals.payment_rows} rows; "
        f"program {french.awards[0].program if french.awards else None}",
    )
    years = await client.summarize(
        councils=["sshrc"], fiscal_year=2023, fiscal_year_to=2024, group_by="fiscal_year"
    )
    per_year = sum(g.distinct_awards for g in years.groups)
    check(
        # The two files also hold a few rows dated 2022-23, a third group.
        {"2024-25", "2023-24"} <= {g.key for g in years.groups}
        and years.totals.distinct_awards < per_year,
        f"SSHRC 2023-2024: {years.totals.distinct_awards} distinct awards over two years "
        f"(the years' own counts add to {per_year})",
    )
    old = await client.summarize(councils=["sshrc"], fiscal_year=2015, group_by="province", top_n=3)
    check(
        old.totals.rows_without_amount == 0 and old.totals.amount_paid > 1e8,
        f"SSHRC 2015 ($-formatted amounts) -> ${old.totals.amount_paid:,.0f}",
    )
    none = await client.search(councils=["sshrc"], fiscal_year=2024, award_id="000-0000-00000")
    check(none.totals.payment_rows == 0 and none.awards == [], "unknown award id -> no rows")
    try:
        await client.search(fiscal_year=2010, fiscal_year_to=2024)
        check(False, "a search over 15 years refused")
    except InvalidInput:
        check(True, "a search over 15 years refused")

    # What a parsed year takes in memory, against constants.PARSED_PER_FILE_BYTE (the files
    # are in the response cache by now, so no request is made).
    entries, _ = await files.catalogue()
    chosen = files.award_entries(entries)
    for council, year in (("nserc", 2025), ("sshrc", 2024), ("cihr", 2025)):
        loaded, _ = await files.load_awards(chosen[(council, year)])
        size = loaded.size or 1
        parsed = approx_size(loaded)
        print(
            f"TIMING parsed {council} {year}: {parsed / 1e6:.1f} MB from {size / 1e6:.1f} MB "
            f"of file (ratio {parsed / size:.2f}, {len(loaded.awards)} rows)"
        )

    return failures


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
