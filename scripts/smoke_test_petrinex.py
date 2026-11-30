"""Live smoke test for the petrinex module: reads Petrinex's real public files (not mocks)
and calls every client function and every tool, per AGENTS.md's "lesson from auditing the
StatCan module".

Polite by construction: every file is one whole download (the host ignores Range and refuses
HEAD), the module reads them one at a time through its limiter and host lock, and a file read
once is served from the cache for the rest of the run. A full run makes 9 downloads, about
58 MB zipped, once each: both provinces' facility and well registers (28 MB), Saskatchewan's
latest and first months (6 MB) and three Alberta months (23 MB, the largest call the module
allows). It prints the time of every step and the size of every file read at the end.

Values are ranges around what Petrinex published on 2026-11-29 (Alberta 2026-10: 556,438 rows,
12.3 billion m3 of gas and 13.6 million m3 of oil and bitumen produced at batteries; Saskatchewan
2026-10: 2.2 million m3 of oil; Alberta's registers 125,326 facilities and 235,033 well links,
Saskatchewan's 37,829 and 80,044), wide enough to survive a month of revisions, so a failure
means the API changed shape. Which month is the latest is read from the API, never assumed.

Usage:
    uv run python scripts/smoke_test_petrinex.py
"""

from __future__ import annotations

import asyncio
import itertools
import json
import re
import sys
import time
from collections.abc import Awaitable
from datetime import UTC, datetime
from typing import Any

from _smoke_common import skip_outage, verdict
from fastmcp import Client
from mcp.types import TextContent
from pydantic import BaseModel

from maplestats_mcp.modules.petrinex import client, constants
from maplestats_mcp.server import mcp
from maplestats_mcp.shared import file_download
from maplestats_mcp.shared.errors import InvalidInput, NotFound

# What every step cost, and what every download cost: (label, seconds) and
# (url, start, end, zipped bytes), the clock being time.monotonic().
TIMINGS: list[tuple[str, float]] = []
DOWNLOADS: list[tuple[str, float, float, int]] = []

UWI = re.compile(r"^[0-9A-Z]{3}/\d{2}-\d{2}-\d{3}-\d{2}W\d/\d{2}$")
RESPONSE_BUDGET = 200_000


def _check(label: str, condition: bool, detail: object = "") -> bool:
    print(f"{'OK' if condition else 'FAIL'}: {label} {detail}")
    return condition


async def _timed[T](label: str, call: Awaitable[T]) -> T:
    started = time.monotonic()
    try:
        return await call
    finally:
        TIMINGS.append((label, time.monotonic() - started))


async def _expect_error(
    label: str, coro: Awaitable[object], exc_type: type[Exception], contains: str = ""
) -> bool:
    started = time.monotonic()
    try:
        await coro
    except exc_type as exc:
        TIMINGS.append((label, time.monotonic() - started))
        found = contains.lower() in str(exc).lower()
        print(f"{'OK' if found else 'FAIL'}: {label} -> {type(exc).__name__}: {str(exc)[:130]}")
        return found
    except Exception as exc:  # noqa: BLE001 - smoke test wants to see everything
        print(f"FAIL: {label} -> {type(exc).__name__}: {exc}")
        return False
    print(f"FAIL: {label} -> no error")
    return False


_real_download = file_download.download


async def _recording_download(url: str, **kwargs: Any) -> file_download.Downloaded:
    """The shared download, noting when it started, when it ended and how big the file was."""
    started = time.monotonic()
    downloaded = await _real_download(url, **kwargs)
    DOWNLOADS.append((url, started, time.monotonic(), len(downloaded.body)))
    return downloaded


def _size(result: BaseModel) -> int:
    return len(result.model_dump_json().encode("utf-8"))


def _volume(totals: list[Any], product: str) -> float | None:
    return next((t.volume for t in totals if t.product == product), None)


async def listing() -> tuple[bool, dict[str, tuple[str, str]]]:
    """The file list: the window of months, the registers, and the terms in both languages."""
    ok = True
    listed = await _timed("list_files, both provinces (status probes)", client.list_files())
    window: dict[str, tuple[str, str]] = {}
    today = datetime.now(UTC).date().strftime("%Y-%m")
    recent = {today}
    for _ in range(5):
        recent.add(client._previous_month(min(recent)))
    for coverage in listed.volumetrics:
        first, latest = coverage.first_month or "", coverage.latest_month or ""
        window[coverage.jurisdiction] = (first, latest)
        year = int(latest[:4])
        print(f"OK: {coverage.jurisdiction} months {first} to {latest} ({coverage.months})")
        ok &= _check(
            f"{coverage.jurisdiction}: latest month is one of the last five, window is four "
            "years back",
            latest in recent
            and first in (f"{year - 4}-01", f"{year - 3}-01")
            and coverage.months == len(client._months_between(first, latest)),
        )
        ok &= _check(
            f"{coverage.jurisdiction}: URL pattern",
            coverage.url_pattern
            == f"https://{constants.HOST}/publicdata/API/Files/{coverage.jurisdiction}/Vol/"
            "YYYY-MM/CSV",
            coverage.url_pattern,
        )
    ok &= set(window) == {"AB", "SK"}
    by_name = {(e.jurisdiction, e.name): e for e in listed.infrastructure}
    readers = {k: e.read_by for k, e in by_name.items() if e.read_by}
    ok &= _check(
        "list_files: 14 registers, two read by a tool each, the big well file not read",
        len(listed.infrastructure) == 14
        and readers
        == {
            ("AB", "Facility Infrastructure"): "petrinex_search_facilities",
            ("AB", "Well to Facility Link"): "petrinex_search_wells",
            ("SK", "Facility Infrastructure"): "petrinex_search_facilities",
            ("SK", "Well to Facility Link"): "petrinex_search_wells",
        }
        and by_name[("AB", "Well Infrastructure")].read_by is None
        and "40 MB" in by_name[("AB", "Well Infrastructure")].notes
        and all(e.url.startswith(f"{constants.API_BASE}/") for e in listed.infrastructure),
        by_name[("AB", "Well Infrastructure")].url,
    )
    licence = listed.provenance.licence or ""
    ok &= _check(
        "list_files: terms in provenance (non-commercial, Crown copyright, consent, URL)",
        "non-commercial" in licence
        and "Crown copyright" in licence
        and "consent" in licence
        and "petrinex.ca/terms" in licence
        and listed.provenance.commercial_use == "not_allowed"
        and "non-commercial" in listed.terms
        and "petrinex.ca/terms" in listed.provenance.caveats[0],
        listed.provenance.caveats[0][:90],
    )
    french = await _timed("list_files, French (probes cached)", client.list_files(lang="fr"))
    ok &= _check(
        "list_files: French terms and notes",
        "Conditions d'utilisation" in (french.provenance.licence or "")
        and "non commerciales" in (french.provenance.licence or "")
        and french.provenance.lang == "fr"
        and "Les fichiers de volumétrie" in french.window,
        french.provenance.caveats[0][:80],
    )
    one = await _timed("list_files, Alberta only", client.list_files(jurisdiction="Alberta"))
    ok &= len(one.volumetrics) == 1 and len(one.infrastructure) == 7
    return ok, window


async def saskatchewan(latest: str, first: str) -> bool:
    """Saskatchewan's two registers and one month, asked for together, are read one by one."""
    ok = True
    before = len(DOWNLOADS)
    started = time.monotonic()
    facilities, wells, volumes = await asyncio.gather(
        client.search_facilities(jurisdiction="SK", facility_type="BT", limit=5),
        client.search_wells(jurisdiction="SK", status_fluid="OIL", limit=5),
        client.get_volumes(jurisdiction="SK", product="oil", activity="PROD", limit=5),
    )
    TIMINGS.append(
        ("SK facilities + wells + volumes asked for together", time.monotonic() - started)
    )
    read = sorted(DOWNLOADS[before:], key=lambda d: d[1])
    gaps = [round(b[1] - a[2], 2) for a, b in itertools.pairwise(read)]
    ok &= _check(
        "three Saskatchewan files asked for at once are downloaded one after the other",
        len(read) == 3 and all(gap >= 0 for gap in gaps),
        f"{[(u.split('/API/Files/')[1], round(e - s, 1)) for u, s, e, _ in read]}; gaps {gaps}",
    )

    ok &= _check(
        "SK facilities: batteries, no Alberta-only fields",
        facilities.rows_matched > 5_000
        and facilities.rows_returned == 5
        and all(
            r.jurisdiction == "SK"
            and r.facility_id.startswith("SKBT")
            and r.facility_type_name == "Battery"
            and r.orphan_well_flag is None
            and r.tier_aggregate_id is None
            for r in facilities.rows
        )
        and facilities.files[0].jurisdiction == "SK"
        and 30_000 < facilities.files[0].rows_in_file < 60_000,
        f"{facilities.rows_matched:,} of {facilities.files[0].rows_in_file:,} rows",
    )
    ok &= _check(
        "SK wells: UWIs in the usual shape, names blank, one row per well and facility",
        wells.rows_matched > 10_000
        and 0 < wells.wells_matched <= wells.rows_matched
        and all(
            r.jurisdiction == "SK"
            and UWI.match(r.uwi or "") is not None
            and r.well_name is None
            and r.status_fluid == "OIL"
            and (r.facility_id or "SK").startswith("SK")
            for r in wells.rows
        )
        and 60_000 < wells.files[0].rows_in_file < 120_000,
        f"{wells.rows_matched:,} rows, {wells.wells_matched:,} wells; "
        f"{wells.rows[0].uwi}, {wells.rows[0].status_mode}",
    )
    oil = _volume(volumes.totals, "OIL")
    ok &= _check(
        "SK volumes: latest month, oil produced at batteries in a plausible range (m3)",
        [m.month for m in volumes.months] == [latest]
        and oil is not None
        and 1_000_000 < oil < 4_000_000
        and volumes.complete
        and 20_000 < volumes.months[0].rows_in_file < 400_000
        and all(r.jurisdiction == "SK" and r.unit == "m3" for r in volumes.rows),
        f"{oil:,.0f} m3 over {volumes.rows_matched:,} rows" if oil else volumes.totals,
    )
    heat = await _timed(
        "SK volumes, gas with heat (cached)",
        client.get_volumes(jurisdiction="sk", product="gas", activity="PROD", limit=200),
    )
    ok &= _check(
        "SK gas rows carry the heat value and the e3m3 unit; 'sk' is accepted",
        heat.rows_matched > 1_000
        and all(r.unit == "e3m3" for r in heat.rows)
        and any(r.heat_mj_per_m3 for r in heat.rows)
        and heat.months[0].cached,
        f"{sum(1 for r in heat.rows if r.heat_mj_per_m3)} of {heat.rows_returned} rows have a "
        f"heat value, e.g. {next(r.heat_mj_per_m3 for r in heat.rows if r.heat_mj_per_m3)} MJ/m3",
    )

    summary = await _timed(
        "SK summarize by operator, oil (cached)",
        client.summarize_production(
            jurisdiction="SK", group_by="operator", product="oil", limit=5, lang="fr"
        ),
    )
    volumes_by_group = [g.volume for g in summary.groups]
    ok &= _check(
        "SK operators by oil: named, largest first, in m3; French notes",
        len(summary.groups) == 5
        and volumes_by_group == sorted(volumes_by_group, reverse=True)
        and summary.groups_total > 50
        and all(g.group_name and g.product == "OIL" and g.unit == "m3" for g in summary.groups)
        and "Aucun mois n'est définitif" in summary.notes[0]
        and "Conditions d'utilisation" in (summary.provenance.licence or ""),
        [(g.group_name, round(g.volume)) for g in summary.groups[:3]],
    )

    # The window's first month, with the month before it (which Petrinex does not publish):
    # the oldest file is read, the missing month is named and the result says it is partial.
    before_window = client._previous_month(first)
    partial = await _timed(
        "SK volumes, the month before the window and the first month",
        client.get_volumes(
            jurisdiction="SK",
            from_month=before_window,
            to_month=first,
            product="oil",
            activity="PROD",
            limit=3,
        ),
    )
    ok &= _check(
        "SK first month read, the month before it named as not published, result incomplete",
        not partial.complete
        and [m.month for m in partial.months] == [first]
        and before_window in partial.notes[-1]
        and "Not published" in partial.notes[-1]
        and partial.rows_matched > 5_000,
        partial.notes[-1],
    )
    ok &= await _expect_error(
        "a month before the window",
        client.get_volumes(jurisdiction="SK", from_month=before_window),
        NotFound,
        "no volumetric file",
    )
    ok &= await _expect_error(
        "the month after the latest",
        client.get_volumes(jurisdiction="SK", from_month=client._next_month(latest)),
        NotFound,
        "petrinex_list_files",
    )
    return ok


async def alberta_summaries(latest: str) -> tuple[bool, dict[str, Any]]:
    """Alberta's latest month, summed every way the tool offers."""
    ok = True
    found: dict[str, Any] = {}
    by_product = await _timed(
        "AB summarize by product (first Alberta file: download and parse)",
        client.summarize_production(limit=50),
    )
    totals = {g.product: g for g in by_product.groups}
    oil, gas = totals.get("OIL"), totals.get("GAS")
    ok &= _check(
        "AB by product: PROD at batteries, each product in its own unit, largest first",
        by_product.activity == "PROD"
        and [m.month for m in by_product.months] == [latest]
        and not by_product.months[0].cached
        and by_product.complete
        and oil is not None
        and gas is not None
        and oil.unit == "m3"
        and gas.unit == "e3m3"
        and 8_000_000 < oil.volume < 20_000_000
        and 8_000_000 < gas.volume < 18_000_000
        and totals["WATER"].unit == "m3"
        and by_product.groups_total == len(by_product.groups)
        and any("activity PROD" in n for n in by_product.notes)
        and any("Volumes of different products are never added" in n for n in by_product.notes),
        f"oil {oil.volume:,.0f} m3, gas {gas.volume:,.0f} e3m3" if oil and gas else totals,
    )
    ok &= _check(
        "AB by product: each group equals the same product's total in `totals`",
        all(
            abs(g.volume - (_volume(by_product.totals, g.product) or -1)) < 0.5
            for g in by_product.groups
        ),
    )
    found["oil_total"] = oil.volume if oil else 0.0
    found["gas_total"] = gas.volume if gas else 0.0

    mixed = await _timed(
        "AB summarize by operator, every product (cached)",
        client.summarize_production(group_by="operator", limit=10),
    )
    ok &= _check(
        "AB operators with no product filter: each row is an operator and a product, and the "
        "result says they are ranked across units",
        any("a water row can outrank an oil row" in n for n in mixed.notes)
        and len({g.product for g in mixed.groups}) >= 1
        and all(g.unit for g in mixed.groups),
        [(g.group_name, g.product, round(g.volume)) for g in mixed.groups[:3]],
    )
    operators = await _timed(
        "AB summarize by operator, oil (cached)",
        client.summarize_production(group_by="operator", product="oil", limit=20),
    )
    top_operator = operators.groups[0]
    ok &= _check(
        "AB operators by oil: named, largest first, hundreds of them, together under the total",
        top_operator.group_name is not None
        and len(operators.groups) == 20
        and [g.volume for g in operators.groups]
        == sorted((g.volume for g in operators.groups), reverse=True)
        and operators.groups_total > 200
        and sum(g.volume for g in operators.groups) < found["oil_total"] * 1.0001
        and operators.months[0].cached,
        f"{top_operator.group_name} ({top_operator.group}) {top_operator.volume:,.0f} m3; "
        f"{operators.groups_total} operators",
    )
    found["operator"] = top_operator

    facilities = await _timed(
        "AB summarize by facility, oil (cached)",
        client.summarize_production(group_by="facility", product="oil", limit=5),
    )
    top_facility = facilities.groups[0]
    ok &= _check(
        "AB facilities by oil: IDs and names, thousands of them",
        top_facility.group.startswith("AB")
        and bool(top_facility.group_name)
        and facilities.groups_total > 5_000
        and top_facility.volume > 100_000,
        f"{top_facility.group_name} ({top_facility.group}) {top_facility.volume:,.0f} m3; "
        f"{facilities.groups_total} facilities",
    )
    found["facility"] = top_facility

    kinds = await _timed(
        "AB summarize by facility type, oil (cached)",
        client.summarize_production(group_by="facility_type", product="oil", limit=10),
    )
    ok &= _check(
        "AB facility types: batteries first, with the type's name",
        kinds.groups[0].group == "BT" and kinds.groups[0].group_name == "Battery",
        [(g.group, g.group_name) for g in kinds.groups],
    )

    activities = await _timed(
        "AB summarize by activity, gas, every activity (cached)",
        client.summarize_production(group_by="activity", product="gas", activity="ALL", limit=30),
    )
    names = {g.group: g.group_name for g in activities.groups}
    ok &= _check(
        "AB activities: every activity of gas, none dropped, PROD named",
        activities.activity is None
        and names.get("PROD") == "Production"
        and len(names) > 3
        and activities.months[0].cached,
        sorted(names)[:8],
    )

    deep = await _timed(
        "AB summarize by facility, oil, with facility type and location filters (cached)",
        client.summarize_production(
            group_by="facility",
            product="oil",
            facility_type="BT",
            location="W4",
            facility_name="battery",
            limit=3,
        ),
    )
    ok &= _check(
        "AB summary filters narrow the groups",
        0 < deep.groups_total < facilities.groups_total
        and all("battery" in (g.group_name or "").lower() for g in deep.groups),
        f"{deep.groups_total} facilities",
    )
    return ok, found


async def alberta_volumes(latest: str, found: dict[str, Any]) -> bool:
    """Alberta rows: every filter, cross-checked against the summaries; the response budget."""
    ok = True
    first = await _timed("AB volumes, latest month (cached)", client.get_volumes(limit=10))
    ok &= _check(
        "AB volumes: latest month, more than 300,000 rows, ten returned, complete, as-of date",
        [m.month for m in first.months] == [latest]
        and first.rows_matched > 300_000
        and first.rows_returned == 10
        and first.complete
        and first.provenance.as_of is not None
        and first.provenance.as_of.year >= int(latest[:4])
        and first.months[0].last_submission_date is not None
        and all(r.jurisdiction == "AB" and r.month == latest for r in first.rows),
        f"{first.rows_matched:,} of {first.months[0].rows_in_file:,} rows; as of "
        f"{first.provenance.as_of}",
    )
    units = {t.product: t.unit for t in first.totals}
    ok &= _check(
        "AB volumes: totals in each product's own unit",
        units.get("GAS") == "e3m3" and units.get("OIL") == "m3" and units.get("WATER") == "m3",
        units,
    )
    ok &= _check(
        "AB volumes: no month is final, scope and units are said",
        any("No month is final" in n for n in first.notes)
        and any("conventional volumetrics only" in n for n in first.notes)
        and any(n.startswith("Units:") for n in first.notes),
        first.notes[-1],
    )
    gas = {t.activity: t.volume for t in first.totals if t.product == "GAS"}
    ok &= _check(
        "AB volumes: totals are listed per activity and product, never one activity added to "
        "another (gas over every activity is several times the production total)",
        all(t.activity for t in first.totals)
        and len({t.activity for t in first.totals}) > 5
        and abs(gas.get("PROD", -1) - found["gas_total"]) < 0.5
        and sum(gas.values()) > 3 * found["gas_total"]
        and not any("counts them more than once" in n for n in first.notes),
        f"{len(first.totals)} totals; gas PROD {gas.get('PROD', 0):,.0f} e3m3, "
        f"{sum(gas.values()):,.0f} if the activities had been added",
    )
    ok &= _check(
        "AB volumes: the 242-odd (activity, product) totals fit their share of the 200,000 bytes",
        _size(first) < RESPONSE_BUDGET and len(first.totals) > 100,
        f"{len(first.totals)} totals, {_size(first):,} bytes; {first.provenance.limits}",
    )

    facility = found["facility"]
    one = await _timed(
        "AB volumes, one facility's oil production (cached)",
        client.get_volumes(facility_id=facility.group, product="OIL", activity="PROD", limit=20),
    )
    ok &= _check(
        "AB facility filter: its oil rows, total equals the summary's group",
        one.rows_matched > 0
        and all(r.facility_id == facility.group and r.product == "OIL" for r in one.rows)
        and abs((_volume(one.totals, "OIL") or -1) - facility.volume) < 0.5,
        f"{one.rows_matched} rows, {_volume(one.totals, 'OIL'):,.1f} m3 against "
        f"{facility.volume:,.1f}",
    )
    by_name = await _timed(
        "AB volumes, the same facility by name and by location (cached)",
        client.get_volumes(
            facility_name=(facility.group_name or "").lower(),
            location=one.rows[0].facility_location,
            product="OIL",
            activity="PROD",
            limit=5,
        ),
    )
    ok &= _check(
        "AB name and location filters find the facility again",
        by_name.rows_matched >= one.rows_matched
        and all(
            (facility.group_name or "").lower() in (r.facility_name or "").lower()
            for r in by_name.rows
        ),
        f"{by_name.rows_matched} rows at {one.rows[0].facility_location}",
    )
    short = await _timed(
        "AB volumes, facility ID without the province letters (cached)",
        client.get_volumes(
            facility_id=facility.group.removeprefix("AB").lower(),
            product="OIL",
            activity="PROD",
            limit=5,
        ),
    )
    ok &= _check(
        "AB facility ID is matched by its end, case and spacing ignored",
        short.rows_matched >= one.rows_matched,
        f"{short.rows_matched} rows",
    )

    operator = found["operator"]
    by_id = await _timed(
        "AB volumes, top operator by ID (cached)",
        client.get_volumes(operator=operator.group, product="OIL", activity="PROD", limit=5),
    )
    by_text = await _timed(
        "AB volumes, top operator by part of its name (cached)",
        client.get_volumes(
            operator=(operator.group_name or "").split()[0].lower(),
            product="OIL",
            activity="PROD",
            limit=5,
        ),
    )
    ok &= _check(
        "AB operator filter by ID equals the summary's group; by name word, at least that",
        abs((_volume(by_id.totals, "OIL") or -1) - operator.volume) < 0.5
        and all(r.operator_id == operator.group for r in by_id.rows)
        and (_volume(by_text.totals, "OIL") or 0) >= operator.volume - 0.5,
        f"{operator.group_name}: {operator.volume:,.0f} m3",
    )

    plants = await _timed(
        "AB volumes, gas plants' gas, every activity (cached)",
        client.get_volumes(facility_type="gp", product="GAS", limit=10),
    )
    ok &= _check(
        "AB facility type filter: gas plants only, rows with an activity",
        plants.rows_matched > 100
        and all(r.facility_type == "GP" and r.product == "GAS" for r in plants.rows)
        and all(r.activity for r in plants.rows),
        f"{plants.rows_matched:,} rows; activities {sorted({r.activity or '' for r in plants.rows})}",
    )

    well_row = next(r for r in one.rows if r.from_to_type == "WI" and r.from_to_id)
    wells = await _timed(
        "AB volumes, one well by its file ID (cached)",
        client.get_volumes(well=well_row.from_to_id, limit=10),
    )
    found["well_id"] = well_row.from_to_id
    ok &= _check(
        "AB well filter: that well's rows, in the facility",
        wells.rows_matched >= 1
        and all(r.from_to_id == well_row.from_to_id for r in wells.rows)
        and any(r.facility_id == facility.group for r in wells.rows),
        f"{well_row.from_to_id}: {wells.rows_matched} rows",
    )

    plain = await _timed(
        "AB volumes, a facility with proration rows left out (cached)",
        client.get_volumes(facility_id=facility.group, limit=500),
    )
    prorated = await _timed(
        "AB volumes, the same facility with proration rows (cached)",
        client.get_volumes(facility_id=facility.group, include_proration=True, limit=500),
    )
    kinds = {r.row_kind for r in prorated.rows}
    ok &= _check(
        "AB include_proration adds the batteries' proration factors and says how many it left out",
        {r.row_kind for r in plain.rows} == {"volume"}
        and "proration" in kinds
        and prorated.rows_matched > plain.rows_matched
        and any(r.proration_factor and r.proration_product for r in prorated.rows)
        and any("proration factors" in n for n in plain.notes),
        f"{plain.rows_matched} volume rows, {prorated.rows_matched} with proration",
    )
    ok &= _check(
        "AB responses stay under the 200,000-byte budget at the largest limit",
        _size(plain) < RESPONSE_BUDGET
        and _size(prorated) < RESPONSE_BUDGET
        and plain.rows_returned <= 500,
        f"{plain.rows_returned} rows {_size(plain):,} bytes; {prorated.rows_returned} rows "
        f"{_size(prorated):,} bytes; {plain.provenance.limits}",
    )

    none = await _timed(
        "AB volumes, a facility that does not exist (cached)",
        client.get_volumes(facility_id="ZZ9999999", limit=3),
    )
    ok &= _check(
        "no match: zero rows, and the note lists the products and activities of the file",
        none.rows_matched == 0
        and none.rows == []
        and any("No row matched" in n and "GAS" in n and "PROD" in n for n in none.notes),
    )
    return ok


async def alberta_months(latest: str, found: dict[str, Any]) -> bool:
    """Two Alberta months in one call, then the largest call the module allows."""
    ok = True
    earlier = client._previous_month(latest)
    facility = found["facility"]
    two = await _timed(
        "AB volumes, two months (one more download)",
        client.get_volumes(
            from_month=earlier,
            to_month=latest,
            facility_id=facility.group,
            product="OIL",
            activity="PROD",
            limit=10,
        ),
    )
    single = await _timed(
        "AB volumes, the earlier month alone (cached)",
        client.get_volumes(
            from_month=earlier,
            facility_id=facility.group,
            product="OIL",
            activity="PROD",
            limit=10,
        ),
    )
    expected = (_volume(single.totals, "OIL") or 0) + facility.volume
    ok &= _check(
        "AB two months: both read in order, limit shared, totals add the two months",
        [m.month for m in two.months] == [earlier, latest]
        and two.months[1].cached
        and two.complete
        and two.rows_matched == sum(m.rows_matched for m in two.months)
        and {r.month for r in two.rows} == {earlier, latest}
        and two.rows_returned == 10
        and abs((_volume(two.totals, "OIL") or -1) - expected) < 0.5
        and two.provenance.coverage is not None
        and f"{earlier}, {latest}" in two.provenance.coverage,
        f"{_volume(two.totals, 'OIL'):,.1f} m3 against {expected:,.1f}; "
        f"updated after reporting: {[m.rows_updated_later for m in two.months]}",
    )
    closing = await _timed(
        "AB volumes, closing inventories of oil over two months (cached)",
        client.get_volumes(
            from_month=earlier, to_month=latest, product="OIL", activity="INVCL", limit=10
        ),
    )
    by_month = {t.month: t.volume for t in closing.totals if t.activity == "INVCL"}
    ok &= _check(
        "AB closing inventories are totalled month by month, never added across months",
        set(by_month) == {earlier, latest}
        and any("never added across months" in n for n in closing.notes),
        {month: round(volume) for month, volume in by_month.items()},
    )
    left_out = await _timed(
        "AB summarize, every activity over two months: inventories left out of the groups (cached)",
        client.summarize_production(
            from_month=earlier, to_month=latest, activity="ALL", product="OIL", limit=5
        ),
    )
    ok &= _check(
        "AB groups over several months leave the inventories out and say how many rows",
        any("inventory rows (opening and closing stocks) are left out" in n for n in left_out.notes)
        and any("counts them more than once" in n for n in left_out.notes),
        [n[:60] for n in left_out.notes if "inventory" in n],
    )
    this_month = datetime.now(UTC).date().strftime("%Y-%m")
    ok &= _check(
        "AB a month is open to first reports while the month after it has not ended",
        all(
            m.first_reporting_month_open == (client._next_month(m.month) >= this_month)
            for m in two.months
        ),
        [(m.month, m.first_reporting_month_open) for m in two.months],
    )
    ok &= await _expect_error(
        "four months in one call are refused before any download",
        client.get_volumes(from_month="2026-01", to_month="2026-04"),
        InvalidInput,
        "at most 3",
    )
    ok &= await _expect_error(
        "from_month after to_month",
        client.summarize_production(from_month="2026-05", to_month="2026-03"),
        InvalidInput,
        "swap them",
    )

    # The largest call the module allows: three consecutive Alberta months, summed (the two
    # latest are cached by now, so one more download). It must end inside the call's time
    # ceiling or be refused whole (InvalidInput), never partial.
    three_first = client._previous_month(earlier)
    three = await _timed(
        "AB summarize, three months by product (one more download)",
        client.summarize_production(from_month=three_first, to_month=latest, limit=10),
    )
    oil = _volume(three.totals, "OIL") or 0
    ok &= _check(
        "AB three months: all read, in order, complete, oil near three times one month's",
        [m.month for m in three.months] == client._months_between(three_first, latest)
        and len(three.months) == 3
        and three.complete
        and 0.8 * 3 * found["oil_total"] < oil < 1.2 * 3 * found["oil_total"]
        and "3 file(s) read whole" in (three.provenance.limits or ""),
        f"{oil:,.0f} m3 over {three_first} to {latest}",
    )
    return ok


async def registers(found: dict[str, Any]) -> bool:
    """The facility and well registers, both provinces, every filter."""
    ok = True
    facility = found["facility"]
    operator = found["operator"]
    shared = await _timed(
        "facilities, one identifier shared by two IDs (Alberta register: download and parse)",
        client.search_facilities(jurisdiction="AB", facility_id="0040001"),
    )
    ok &= _check(
        "facilities: an identifier shared by two IDs lists both (1,814 such identifiers on "
        "2026-11-29: 0040001 is a battery and a compressor station)",
        sorted(r.facility_id for r in shared.rows) == ["ABBT0040001", "ABCS0040001"],
        [(r.facility_id, r.facility_type_name) for r in shared.rows],
    )
    both = await _timed(
        "facilities, both provinces (cached)",
        client.search_facilities(limit=25),
    )
    sizes = {f.jurisdiction: f.rows_in_file for f in both.files}
    ok &= _check(
        "facilities: both registers read, about 163,000 matched, 25 returned",
        100_000 < sizes["AB"] < 200_000
        and 30_000 < sizes["SK"] < 60_000
        and both.rows_matched == sizes["AB"] + sizes["SK"]
        and both.rows_returned == 25
        and any(r.orphan_well_flag is not None for r in both.rows)
        and "Returned the first 25" in (both.provenance.limits or ""),
        f"AB {sizes['AB']:,} rows, SK {sizes['SK']:,} rows",
    )
    plants = await _timed(
        "facilities, Alberta gas plants that are active (cached)",
        client.search_facilities(jurisdiction="AB", facility_type="gp", status="active", limit=200),
    )
    ok &= _check(
        "facilities: active gas plants, with licence, licensee, operator and approved rates",
        100 < plants.rows_matched < 1_500
        and all(
            r.facility_type == "GP"
            and r.facility_type_name == "Gas plant"
            and r.operational_status == "ACTIVE"
            for r in plants.rows
        )
        and any(r.max_approved_raw_gas_rate for r in plants.rows)
        and all(r.operator_name for r in plants.rows)
        and any(r.licence_number for r in plants.rows)
        and _size(plants) < RESPONSE_BUDGET,
        f"{plants.rows_matched} plants; {plants.rows[0].name}, {plants.rows[0].operator_name}; "
        f"{_size(plants):,} bytes",
    )
    exact = await _timed(
        "facilities, one by its ID (cached)",
        client.search_facilities(facility_id=facility.group.lower()),
    )
    ok &= _check(
        "facilities: the ID finds the battery the volumes named",
        exact.rows_matched == 1
        and exact.rows[0].facility_id == facility.group
        and exact.rows[0].name == facility.group_name
        and exact.rows[0].facility_type == "BT"
        and exact.rows[0].location is not None,
        f"{exact.rows[0].name} at {exact.rows[0].location}, {exact.rows[0].operational_status}",
    )
    battery = exact.rows[0]
    at_location = await _timed(
        "facilities, by legal location (cached)",
        client.search_facilities(jurisdiction="AB", location=battery.location, limit=50),
    )
    by_operator = await _timed(
        "facilities, by operator ID (cached)",
        client.search_facilities(
            jurisdiction="AB", operator=operator.group, facility_type="BT", limit=10
        ),
    )
    by_words = await _timed(
        "facilities, by words of the name (cached)",
        client.search_facilities(query=(battery.name or "").split()[0], limit=10),
    )
    ok &= _check(
        "facilities: location, operator and name filters all find what they should",
        any(r.facility_id == battery.facility_id for r in at_location.rows)
        and all((battery.location or "?") in (r.location or "") for r in at_location.rows)
        and by_operator.rows_matched > 10
        and all(r.operator_id == operator.group for r in by_operator.rows)
        and by_words.rows_matched >= 1
        and all(
            (battery.name or "").split()[0].lower() in (r.name or "").lower() for r in by_words.rows
        ),
        f"{at_location.rows_matched} at the location; {by_operator.rows_matched} operated by "
        f"{operator.group}; {by_words.rows_matched} named like it",
    )
    nothing = await _timed(
        "facilities, nothing matches, French (cached)",
        client.search_facilities(query="zzzz no such facility", lang="fr"),
    )
    ok &= _check(
        "facilities no match: zero rows, French note lists the types and statuses of the files",
        nothing.rows_matched == 0
        and any("Aucune installation" in n and "ACTIVE" in n and "BT" in n for n in nothing.notes)
        and "Conditions d'utilisation" in (nothing.provenance.licence or ""),
    )

    wells = await _timed(
        "wells of the top oil battery (Alberta register: download and parse)",
        client.search_wells(jurisdiction="AB", facility_id=facility.group, limit=200),
    )
    ok &= _check(
        "wells of a battery: UWIs, statuses, names, the battery and its operator on every row",
        wells.rows_matched > 100
        and wells.wells_matched <= wells.rows_matched
        and 150_000 < wells.files[0].rows_in_file < 400_000
        and all(
            UWI.match(r.uwi or "") is not None
            and r.facility_id == facility.group
            and r.status_fluid
            and r.operator_name
            for r in wells.rows
        )
        and any(r.well_name for r in wells.rows)
        and _size(wells) < RESPONSE_BUDGET,
        f"{wells.rows_matched} rows, {wells.wells_matched} wells; {wells.rows[0].uwi} "
        f"{wells.rows[0].status_fluid}/{wells.rows[0].status_mode}; {_size(wells):,} bytes",
    )
    sample = wells.rows[0]
    assert sample.uwi is not None
    exact_well = await _timed(
        "wells, one by its full UWI (cached)", client.search_wells(well=sample.uwi)
    )
    prefix = await _timed(
        "wells, by the start of a UWI (cached)",
        client.search_wells(jurisdiction="AB", well=sample.uwi[:10], limit=5),
    )
    digits = await _timed(
        "wells, by the file's digits (cached)",
        client.search_wells(jurisdiction="AB", well=sample.well_id, limit=5),
    )
    ok &= _check(
        "wells: full UWI, its start and the file's own ID all find the well",
        exact_well.wells_matched == 1
        and all(r.uwi == sample.uwi for r in exact_well.rows)
        and prefix.wells_matched >= 1
        and all((r.uwi or "").startswith(sample.uwi[:10]) for r in prefix.rows)
        and digits.wells_matched == 1
        and digits.rows[0].uwi == sample.uwi,
        f"{sample.uwi}: {exact_well.rows_matched} rows (one per linked facility)",
    )
    # Pumping crude oil wells: the codes Petrinex published on 2026-11-29 (CR-OIL and PUMP); if
    # they were renamed the no-match note lists the codes now in the file.
    statuses = await _timed(
        "wells, by status fluid and mode, lower case (cached)",
        client.search_wells(jurisdiction="AB", status_fluid="cr-oil", status_mode="pump", limit=5),
    )
    ok &= _check(
        "wells: fluid and mode filters, case ignored",
        statuses.rows_matched > 1_000
        and all((r.status_fluid, r.status_mode) == ("CR-OIL", "PUMP") for r in statuses.rows),
        f"{statuses.rows_matched:,} rows of CR-OIL/PUMP",
    )
    named = next(r for r in wells.rows if r.well_name)
    word = (named.well_name or "").split()[0].lower()
    operated = await _timed(
        "wells, by operator name and a word of the well's name (cached)",
        client.search_wells(jurisdiction="AB", operator=named.operator_name, query=word, limit=5),
    )
    ok &= _check(
        "wells: operator filter and the Alberta-only name search",
        operated.rows_matched > 0
        and all(
            r.operator_name == named.operator_name and word in (r.well_name or "").lower()
            for r in operated.rows
        ),
        f"{operated.rows_matched:,} rows for {named.operator_name} and {word!r}",
    )
    producing = await _timed(
        "wells, the well whose volumes were read, by its file ID (cached)",
        client.search_wells(jurisdiction="AB", well=found["well_id"], limit=5),
    )
    in_volumes = await _timed(
        "volumes of that well by the register's UWI (cached)",
        client.get_volumes(well=producing.rows[0].uwi, limit=10),
    )
    ok &= _check(
        "the register's UWI, written with slashes, finds the same well's volumes",
        producing.wells_matched == 1
        and in_volumes.rows_matched >= 1
        and all(r.from_to_id == found["well_id"] for r in in_volumes.rows),
        f"{producing.rows[0].uwi}: {in_volumes.rows_matched} volume rows",
    )
    nowhere = await _timed(
        "wells, a UWI nobody has (cached)",
        client.search_wells(well="100/99-99-999-99W9/00", limit=3),
    )
    ok &= _check(
        "wells no match: zero rows and the note lists the statuses of the files",
        nowhere.rows_matched == 0
        and nowhere.wells_matched == 0
        and any("No well matched" in n and "CR-OIL" in n for n in nowhere.notes),
    )
    both = await _timed(
        "wells, both provinces (cached)", client.search_wells(operator="cenovus", limit=5)
    )
    ok &= _check(
        "wells in both provinces: both registers counted, one row per well and facility",
        {f.jurisdiction for f in both.files} == {"AB", "SK"}
        and both.rows_matched > both.wells_matched > 0
        and any("One row per well and linked facility" in n for n in both.notes),
        f"{both.rows_matched:,} rows, {both.wells_matched:,} wells",
    )
    return ok


async def errors() -> bool:
    """Bad arguments are refused before any request, in both languages."""
    ok = True
    started = len(DOWNLOADS)
    ok &= await _expect_error(
        "jurisdiction other than AB or SK", client.get_volumes(jurisdiction="BC"), InvalidInput
    )
    ok &= await _expect_error(
        "volumes take one province, not both",
        client.get_volumes(jurisdiction="both"),
        InvalidInput,
        "'AB' or 'SK'",
    )
    ok &= await _expect_error(
        "malformed month", client.get_volumes(from_month="2026-9x"), InvalidInput, "2026-09"
    )
    ok &= await _expect_error(
        "month 13", client.summarize_production(from_month="2026-13"), InvalidInput
    )
    ok &= await _expect_error(
        "limit of zero", client.get_volumes(limit=0), InvalidInput, "between 1 and 500"
    )
    ok &= await _expect_error(
        "a facility ID shorter than its identifier",
        client.get_volumes(facility_id="51211"),
        InvalidInput,
        "too short to name a facility",
    )
    ok &= await _expect_error(
        "a facility ID shorter than its identifier, for wells",
        client.search_wells(facility_id="BT1"),
        InvalidInput,
        "too short to name a facility",
    )
    ok &= await _expect_error(
        "limit over the maximum", client.search_wells(limit=201), InvalidInput, "between 1 and 200"
    )
    ok &= await _expect_error(
        "unknown grouping",
        client.summarize_production(group_by="well"),
        InvalidInput,
        "group_by must be one of",
    )
    ok &= await _expect_error(
        "French error",
        client.search_facilities(jurisdiction="BC", lang="fr"),
        InvalidInput,
        "doit être",
    )
    ok &= _check(
        "none of those refusals downloaded anything",
        len(DOWNLOADS) == started,
        f"{len(DOWNLOADS) - started} downloads",
    )
    ok &= _check(
        "the shared caps are untouched",
        constants.FILE_MAX_BYTES == 40 * 1024 * 1024 and constants.ROWS_RESPONSE_BYTES < 200_000,
        f"{constants.FILE_MAX_BYTES:,} bytes per file, {constants.ROWS_RESPONSE_BYTES:,} of rows",
    )
    return ok


async def _call(session: Client, name: str, arguments: dict[str, Any]) -> tuple[bool, Any]:
    label = f"call_tool({name})"
    started = time.monotonic()
    result = await session.call_tool(
        "call_tool",
        {"name": name, "arguments": arguments, "detail": "full"},
        raise_on_error=False,
    )
    TIMINGS.append((label, time.monotonic() - started))
    text = next((b.text for b in result.content if isinstance(b, TextContent)), "")
    if result.is_error:
        return False, text
    return True, json.loads(text)


async def through_server() -> bool:
    """Every tool once through call_tool, as a client reaches it (files already cached)."""
    ok = True
    calls: list[tuple[str, dict[str, Any], str]] = [
        ("petrinex_list_files", {"jurisdiction": "SK"}, "volumetrics"),
        (
            "petrinex_get_volumes",
            {"jurisdiction": "SK", "product": "oil", "activity": "PROD", "limit": 3},
            "rows",
        ),
        (
            "petrinex_summarize_production",
            {"jurisdiction": "SK", "group_by": "operator", "product": "oil", "limit": 3},
            "groups",
        ),
        (
            "petrinex_search_facilities",
            {"jurisdiction": "SK", "facility_type": "BT", "limit": 3},
            "rows",
        ),
        (
            "petrinex_search_wells",
            {"jurisdiction": "SK", "status_fluid": "OIL", "limit": 3},
            "rows",
        ),
    ]
    async with Client(mcp) as session:
        for name, arguments, field in calls:
            good, data = await _call(session, name, arguments)
            licence = (data.get("provenance") or {}).get("licence", "") if good else ""
            use = (data.get("provenance") or {}).get("commercial_use") if good else None
            ok &= _check(
                f"call_tool({name})",
                good
                and bool(data.get(field))
                and "non-commercial" in licence
                and use == "not_allowed",
                sorted(data)[:6] if good else data[:150],
            )
        good, text = await _call(session, "petrinex_get_volumes", {"jurisdiction": "BC"})
        ok &= _check(
            "call_tool refuses a bad province as an error result",
            not good and "'AB' or 'SK'" in text and "BC" in text,
            text[:120],
        )
    return ok


def _report() -> None:
    print("\nStep timings (seconds):")
    for label, seconds in TIMINGS:
        print(f"  {seconds:7.1f}  {label}")
    print(f"  {sum(s for _, s in TIMINGS):7.1f}  total of the steps")
    print("\nFiles downloaded (zipped bytes, seconds each, in the order read):")
    for url, started, ended, size in DOWNLOADS:
        print(f"  {size / 1e6:7.2f} MB  {ended - started:5.1f} s  {url.split('/API/Files/')[1]}")
    print(f"  {sum(d[3] for d in DOWNLOADS) / 1e6:7.2f} MB  in {len(DOWNLOADS)} downloads")


async def main() -> bool:
    ok, window = await listing()
    latest = window["AB"][1]
    ok &= await saskatchewan(latest=window["SK"][1], first=window["SK"][0])
    summaries_ok, found = await alberta_summaries(latest)
    ok &= summaries_ok
    ok &= await alberta_volumes(latest, found)
    ok &= await registers(found)
    ok &= await errors()
    ok &= await through_server()
    ok &= await alberta_months(latest, found)
    return ok


async def guarded() -> int:
    setattr(file_download, "download", _recording_download)  # noqa: B010 - see _recording_download
    ok = True
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        ok = await main()
        print("ALL OK" if ok else "SOME CHECKS FAILED")
    except Exception as exc:  # noqa: BLE001
        skip_outage("petrinex.gov.ab.ca", exc)
    finally:
        setattr(file_download, "download", _real_download)  # noqa: B010
        _report()
    return verdict("PETRINEX", ok)


if __name__ == "__main__":
    sys.exit(asyncio.run(guarded()))
