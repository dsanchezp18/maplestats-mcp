"""Live smoke test for the Transport Canada CADORS module (tc_cadors).

Downloads the five open files whole (about 270 MB on a cold run) to the store's folder,
converts them to Parquet and queries those, so the first step takes from twenty seconds
to a few minutes and every later step answers from disk. A download that runs out of its
time budget is resumed by the next attempt, as a second tool call would do. Set
MAPLE_TC_CADORS_CACHE_DIR to an empty folder for a cold run.
"""

from __future__ import annotations

import asyncio
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import date

from _smoke_common import SKIPPED_EXIT, is_upstream_outage, report_skipped_hosts

from maplestats_mcp.modules.tc_cadors import tools
from maplestats_mcp.shared.errors import NotFound, UpstreamUnavailable

ATTEMPTS = 6


async def _whole[T](call: Callable[[], Awaitable[T]]) -> T:
    """Repeat a call whose download ran out of time: each attempt resumes the download."""
    started = time.monotonic()
    for _ in range(ATTEMPTS - 1):
        try:
            result = await call()
            print(f"  took {time.monotonic() - started:.1f} s")
            return result
        except UpstreamUnavailable as exc:
            if "resumes where it stopped" not in str(exc):
                raise
            print(f"  resuming: {exc}")
    result = await call()
    print(f"  took {time.monotonic() - started:.1f} s")
    return result


async def main() -> int:
    failures = 0

    newest = await _whole(lambda: tools.tc_cadors_search_occurrences(limit=5))
    dates = [o.occurrence_date or date.min for o in newest.occurrences]
    print(
        f"OK: search newest={dates[0]} total={newest.total_matched:,} "
        f"file={newest.coverage.earliest_date}..{newest.coverage.latest_date} "
        f"incomplete_from={newest.coverage.incomplete_from}"
    )
    failures += newest.total_matched < 400_000 or newest.returned_count != 5
    failures += dates != sorted(dates, reverse=True) or dates[0] != newest.coverage.latest_date
    failures += newest.provenance.as_of is None or "unsubstantiated" not in newest.caveat

    oldest = await _whole(lambda: tools.tc_cadors_search_occurrences(limit=3, order="oldest"))
    print(f"OK: search oldest={[o.occurrence_date for o in oldest.occurrences]}")
    # Occurrences with no date come last, so the oldest listed is the file's earliest date.
    failures += oldest.occurrences[0].occurrence_date != oldest.coverage.earliest_date

    carrier = await _whole(
        lambda: tools.tc_cadors_search_occurrences(
            operator="Air Canada", aerodrome="YYZ", date_from="2025", date_to="2025", limit=3
        )
    )
    operators = next(m for m in carrier.matched if m.filter == "operator")
    print(f"OK: search Air Canada at YYZ 2025 total={carrier.total_matched} {operators.values}")
    failures += carrier.total_matched < 10
    failures += any("ROUGE" in value for value in operators.values)
    failures += any(o.aerodrome_id != "CYYZ" for o in carrier.occurrences)

    french = await _whole(
        lambda: tools.tc_cadors_search_occurrences(
            event_type="impact d'oiseau", province="BC", date_from="2025", limit=3, lang="fr"
        )
    )
    print(f"OK: search fr bird strikes BC total={french.total_matched}")
    failures += french.total_matched < 50
    failures += any(o.province != "Colombie-Britannique" for o in french.occurrences)
    failures += "non corroborées" not in french.caveat

    number = newest.occurrences[0].cadors_number
    detail = await _whole(lambda: tools.tc_cadors_get_occurrence(number))
    print(
        f"OK: get {number} aircraft={len(detail.aircraft)} categories={detail.categories} "
        f"events={detail.events}"
    )
    failures += detail.occurrence.cadors_number != number or not detail.categories
    stamps = detail.files_last_modified
    spread = (max(stamps.values()) - min(stamps.values())).total_seconds()
    print(
        f"OK: five files of one build, Last-Modified {min(stamps.values())} (spread {spread:.0f} s)"
    )
    failures += len(stamps) != 5 or spread > 3600
    known = await _whole(lambda: tools.tc_cadors_get_occurrence("2011Q0288", lang="fr"))
    print(f"OK: get 2011Q0288 fr aircraft={[a.registration for a in known.aircraft]}")
    failures += [a.registration for a in known.aircraft] != ["GJZT"]
    failures += known.aircraft[0].events[:1] != ["Train d'atterrissage"]
    try:
        await tools.tc_cadors_get_occurrence("2026Q9999")
        failures += 1
        print("FAIL: unknown CADORS number did not raise NotFound")
    except NotFound:
        print("OK: unknown CADORS number is NotFound")

    years = await _whole(lambda: tools.tc_cadors_count_occurrences(group_by="year", limit=500))
    by_year = {g.key: g.occurrences for g in years.groups}
    print(f"OK: count by year 2024={by_year.get('2024')} 2025={by_year.get('2025')}")
    failures += sum(by_year.values()) != years.total_occurrences
    failures += years.total_occurrences != newest.total_matched or by_year.get("2025", 0) < 15_000
    events = await _whole(
        lambda: tools.tc_cadors_count_occurrences(
            group_by="event_type", aerodrome="CYVR", date_from="2025", date_to="2025", limit=5
        )
    )
    print(
        f"OK: count events at CYVR 2025 total={events.total_occurrences} "
        f"top={[(g.key, g.occurrences) for g in events.groups[:2]]}"
    )
    failures += events.total_occurrences < 300
    failures += any(g.occurrences > events.total_occurrences for g in events.groups)
    provinces = await _whole(
        lambda: tools.tc_cadors_count_occurrences(
            group_by="province", occurrence_type="accident", date_from="2025", date_to="2025"
        )
    )
    print(f"OK: count accidents by province 2025 total={provinces.total_occurrences}")
    failures += sum(g.occurrences for g in provinces.groups) != provinces.total_occurrences

    print("TC CADORS SMOKE TEST " + ("PASSED" if not failures else f"FAILED ({failures})"))
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except Exception as exc:
        if not is_upstream_outage(exc):
            raise
        print(f"SKIP: upstream outage: {exc}")
        report_skipped_hosts("smoke_test_tc_cadors.py", exc)
        print("TC CADORS SMOKE TEST SKIPPED")
        sys.exit(SKIPPED_EXIT)
