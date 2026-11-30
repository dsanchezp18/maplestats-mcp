"""Live smoke test for the gac_aid module: reads Global Affairs Canada's real IATI
activity files (not mocks) and calls every client function and every tool, per
AGENTS.md's "lesson from auditing the StatCan module".

It is polite: each of the six files is fetched once (about 30 MB gzipped in all, one at a
time) and everything after that is answered from the parsed index. The figures checked
are those of a project closed in 2025 (M013696001, read on 2026-11-28); a revision of that
old project by GAC would show here as a failed check, not as a code fault. The script also
compares the six file names with the IATI registry's list for publisher gac-amc, so a file
GAC adds or renames is noticed.

Usage:
    uv run python scripts/smoke_test_gac_aid.py
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time

from fastmcp import Client
from mcp.types import TextContent

from maplestats_mcp.modules.gac_aid import client, constants
from maplestats_mcp.server import mcp
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamUnavailable
from maplestats_mcp.shared.http import api_get
from maplestats_mcp.shared.limits import DEFAULT_MAX_BYTES

REGISTRY_API = "https://iatiregistry.org/api/3/action/package_search"


def _check(label: str, condition: bool, detail: object = "") -> bool:
    print(f"{'OK' if condition else 'FAIL'}: {label} {detail}")
    return condition


async def _expect_error(label: str, coro, exc_type: type[Exception]) -> bool:
    try:
        await coro
    except exc_type as exc:
        print(f"OK: {label} -> {type(exc).__name__}: {str(exc)[:110]}")
        return True
    except Exception as exc:  # noqa: BLE001 - smoke test wants to see everything
        print(f"FAIL: {label} -> {type(exc).__name__}: {exc}")
        return False
    print(f"FAIL: {label} -> no error")
    return False


async def registry() -> bool:
    """The registry's activity files for gac-amc are the six this module reads."""
    try:
        answer = await api_get(REGISTRY_API, params={"fq": "organization:gac-amc", "rows": 50})
    except Exception as exc:  # noqa: BLE001 - the registry is a cross-check, not the source
        print(f"SKIP: IATI registry not reachable ({type(exc).__name__}: {exc})")
        return True
    listed = {
        resource["url"]
        for package in answer["result"]["results"]
        for resource in package["resources"]
        if "activit_status" in resource["url"]
    }
    ours = {client._file_url(key) for key in constants.FILES}
    return _check("registry lists the same activity files", listed == ours, sorted(listed ^ ours))


async def search() -> bool:
    ok = True
    started = time.monotonic()
    everything = await client.search_projects(limit=3)
    ok &= _check(
        "search_projects: all six files",
        len(everything.files) == 6 and everything.total_matches > 8000,
        f"{everything.total_matches} projects, {time.monotonic() - started:.1f} s cold",
    )
    ok &= _check(
        "files: IATI 2.x, generated, one status each",
        all(f.generated and f.projects > 0 for f in everything.files),
        [(f.key, f.projects, f.generated) for f in everything.files],
    )
    haiti = await client.search_projects(country="Haiti", sector="health", limit=5)
    ok &= _check(
        "search_projects: Haiti and health, attributed below whole",
        haiti.total_matches > 50
        and haiti.totals.attributed_commitment is not None
        and 0 < haiti.totals.attributed_commitment < haiti.totals.commitment
        and all(p.filter_share_percent is not None for p in haiti.projects),
        (haiti.total_matches, haiti.totals.commitment, haiti.totals.attributed_commitment),
    )
    french = await client.search_projects(query="santé maternelle", lang="fr", limit=3)
    ok &= _check(
        "search_projects: French words, French labels",
        french.total_matches > 20 and french.projects[0].url.endswith("Lang=fra"),
        (french.total_matches, french.projects[0].title, french.projects[0].status),
    )
    niger = await client.search_projects(country="Niger", limit=1)
    nigeria = await client.search_projects(country="Nigeria", limit=1)
    ok &= _check(
        "search_projects: Niger is not Nigeria",
        niger.filters["country"].startswith("NE ") and nigeria.filters["country"].startswith("NG "),
        (niger.total_matches, nigeria.total_matches),
    )
    partner = await client.search_projects(
        partner="UNICEF",
        status="implementation",
        start_year=2024,
        end_year=2025,
        date_basis="started",
        sort="commitment",
        limit=3,
    )
    ok &= _check(
        "search_projects: partner, status, years",
        partner.total_matches > 0
        and all("UNICEF" in (p.executing_partner or "") for p in partner.projects),
        [(p.project_number, p.start_date, p.total_commitment) for p in partner.projects],
    )
    return ok


async def reading() -> bool:
    """The filters and counts the independent review of 2026-11-29 found wrong."""
    ok = True
    loaded, _ = await client._load(constants.FILES, "en")
    tables = client._codes()
    used = {
        code for parsed in loaded for rec in parsed["activities"] for code, _ in rec["countries"]
    }
    used_sectors = {
        code for parsed in loaded for rec in parsed["activities"] for code, _, _ in rec["sectors"]
    }
    ok &= _check(
        "every country and sector code in the files has a label, and no withdrawn code is used",
        used <= set(tables["country"])
        and used_sectors <= set(tables["sector"]) | set(tables["sector_gac"])
        and not used & {"BU", "CS", "NT", "TP", "YU", "ZR"},
        sorted(used - set(tables["country"])),
    )
    unrefused = []
    for code in sorted(used_sectors):
        try:
            client._resolve_sector(code, "en")
        except InvalidInput:
            unrefused.append(code)
    ok &= _check("no sector code in the files is refused as unknown", not unrefused, unrefused[:5])
    ok &= await _expect_error(
        "a sector code in neither list is refused",
        client.search_projects(sector="15139"),
        InvalidInput,
    )
    names = {
        "Vietnam": "VN",
        "Syria": "SY",
        "Laos": "LA",
        "Turkey": "TR",
        "Russia": "RU",
        "Ivory Coast": "CI",
        "DRC": "CD",
        "West Bank and Gaza": "PS",
        "Gaza": "PS",
        "Burma": "MM",
    }
    for name, code in names.items():
        found = await client.search_projects(country=name, limit=1)
        ok &= _check(
            f"country {name!r} reads as {code} and has projects",
            found.filters["country"].startswith(f"{code} ") and found.total_matches > 0,
            found.total_matches,
        )
    for words in ("Africa", "America"):
        ok &= await _expect_error(
            f"country {words!r} is a region, not South Africa or the United States",
            client.search_projects(country=words),
            InvalidInput,
        )
    africa = await client.search_projects(region="Africa", limit=1)
    ok &= _check(
        "region 'Africa' is 298 Africa, regional",
        africa.filters["region"].startswith("298 ") and africa.total_matches > 1000,
        africa.total_matches,
    )
    either = await client.search_projects(country="Haiti", region="Africa", limit=1)
    haiti_only = await client.search_projects(country="Haiti", limit=1)
    ok &= _check(
        "country and region together keep projects that list either, and the echo says so",
        either.total_matches > haiti_only.total_matches and "country_or_region" in either.filters,
        (either.total_matches, haiti_only.total_matches),
    )
    france = await client.search_projects(country="France", limit=1)
    ok &= _check(
        "a code no project uses matches nothing and says why",
        france.total_matches == 0 and any("FR France" in note for note in france.notes),
        france.notes[-1][:80],
    )
    window = await client.summarize(group_by="country", country="UA", year_from=2023, year_to=2023)
    ukraine = await client.search_projects(country="UA", limit=1)
    ok &= _check(
        "year window: Ukraine projects are those with a transaction that year, not all of them",
        0 < window.matching_projects < ukraine.total_matches
        and [r.projects for r in window.rows] == [window.matching_projects],
        (window.matching_projects, ukraine.total_matches),
    )
    found = await client.search_projects(country="Haiti", limit=1)
    summed = await client.summarize(group_by="country", country="Haiti")
    same = all(
        abs((getattr(summed.total, name) or 0) - (getattr(found.totals, name) or 0)) < 1
        for name in (
            "commitment",
            "disbursement",
            "attributed_commitment",
            "attributed_disbursement",
        )
    )
    ok &= _check(
        "Haiti: search and summarize totals mean the same, and the rows add up to attributed",
        same
        and summed.total.attributed_disbursement is not None
        and abs(sum(r.disbursement for r in summed.rows) - summed.total.attributed_disbursement) < 5
        and summed.total.disbursement > summed.total.attributed_disbursement,
        (summed.total.disbursement, summed.total.attributed_disbursement),
    )
    five = await client.search_projects(sector="15130", limit=1)
    seven = await client.search_projects(sector="1513010", limit=1)
    ok &= _check(
        "sector 15130 includes GAC's seven-digit codes under it",
        five.total_matches > seven.total_matches > 0 and "1513010" in five.filters["sector"],
        (five.total_matches, seven.total_matches),
    )
    health = await client.search_projects(sector="health", limit=1)
    codes, _ = client._resolve_sector("health", "en")
    echoed = re.findall(r"(?:^|, )(\d{5,7}) ", health.filters["sector"])
    ok &= _check(
        "sector 'health': the echo lists every resolved code",
        len(codes) > 8 and echoed == codes,
        (len(codes), len(echoed)),
    )
    page = await client.search_projects(country="Haiti", limit=constants.SEARCH_MAX, lang="fr")
    size = len(page.model_dump_json().encode())
    ok &= _check(
        "a full page of French rows stays under 60 % of the response budget",
        page.returned_count == constants.SEARCH_MAX and size < 0.6 * DEFAULT_MAX_BYTES,
        f"{size:,} bytes of {DEFAULT_MAX_BYTES:,}",
    )
    return ok


async def project() -> bool:
    ok = True
    one = await client.get_project("M013696001")
    ok &= _check(
        "get_project: M013696001 as read on 2026-11-28",
        one.title == "Forest Carbon Partnership Facility - Carbon Fund"
        and one.status_code == "4"
        and (one.total_commitment, one.total_disbursement) == (5000000.01, 5000000.0)
        and len(one.countries) == 11
        and one.transactions_by_year[0].year == "2011-2012",
        (one.total_commitment, one.total_disbursement, len(one.countries)),
    )
    shares = sum(c.share_percent or 0 for c in one.countries + one.regions)
    ok &= _check("get_project: country and region shares add up to 100", abs(shares - 100) < 0.5)
    french = await client.get_project("CA-3-M013696001", year_basis="calendar", lang="fr")
    ok &= _check(
        "get_project: French, calendar year",
        french.title.startswith("Fonds de partenariat")
        and french.transactions_by_year[0].year == "2012"
        and french.status == "Fermé",
        (french.title, french.transactions_by_year[0].year),
    )
    return ok


async def totals() -> bool:
    ok = True
    countries = await client.summarize(group_by="country", limit=constants.SUMMARY_MAX)
    rows_commitment = sum(r.commitment for r in countries.rows)
    rows_disbursement = sum(r.disbursement for r in countries.rows)
    ok &= _check(
        "summarize: country rows add up to the total (no double counting)",
        countries.returned_count == countries.total_rows
        and abs(rows_commitment - countries.total.commitment) < 5
        and abs(rows_disbursement - countries.total.disbursement) < 5,
        (countries.total.commitment, countries.total.disbursement, countries.total_rows),
    )
    sectors = await client.summarize(group_by="sector", limit=constants.SUMMARY_MAX)
    ok &= _check(
        "summarize: sector rows add up to the same total",
        abs(sum(r.disbursement for r in sectors.rows) - countries.total.disbursement) < 5,
        sectors.total_rows,
    )
    haiti = await client.summarize(group_by="year", country="HT", year_from=2018, year_to=2023)
    ok &= _check(
        "summarize: Haiti by fiscal year",
        haiti.rows[0].key == "2023-2024"
        and len(haiti.rows) == 6
        and all(r.disbursement > 0 for r in haiti.rows),
        [(r.key, r.commitment, r.disbursement) for r in haiti.rows[:2]],
    )
    calendar = await client.summarize(group_by="year", year_basis="calendar", limit=3)
    ok &= _check("summarize: calendar years", calendar.rows[0].key.isdigit(), calendar.rows[0].key)
    partners = await client.summarize(group_by="partner", sector="122", limit=5, lang="fr")
    ok &= _check(
        "summarize: partners of a DAC category, in French",
        partners.returned_count == 5 and "CAD" in partners.measure,
        [(r.label, r.disbursement) for r in partners.rows[:2]],
    )
    status = await client.summarize(group_by="status")
    ok &= _check(
        "summarize: status rows are the three published statuses",
        sorted(r.key for r in status.rows) == ["2", "3", "4"]
        and abs(sum(r.commitment for r in status.rows) - countries.total.commitment) < 1,
        [(r.label, r.projects) for r in status.rows],
    )
    return ok


async def errors() -> bool:
    ok = True
    ok &= await _expect_error("unknown project", client.get_project("P999999999"), NotFound)
    ok &= await _expect_error("malformed project id", client.get_project("12"), InvalidInput)
    ok &= await _expect_error(
        "ambiguous country", client.search_projects(country="Congo"), InvalidInput
    )
    ok &= await _expect_error(
        "unknown country, in French",
        client.search_projects(country="Atlantide", lang="fr"),
        InvalidInput,
    )
    ok &= await _expect_error("bad sector code", client.summarize(sector="12"), InvalidInput)
    return ok


async def through_server() -> bool:
    """Every tool once through call_tool, as a client reaches it."""
    ok = True
    calls = [
        ("gac_aid_search_projects", {"country": "Ukraine", "limit": 2}),
        ("gac_aid_get_project", {"project_id": "P006742001", "lang": "fr"}),
        ("gac_aid_summarize", {"group_by": "sector", "country": "UA", "limit": 5}),
    ]
    async with Client(mcp) as session:
        for name, args in calls:
            result = await session.call_tool("call_tool", {"name": name, "arguments": args})
            text = next(c.text for c in result.content if isinstance(c, TextContent))
            data = json.loads(text)
            ok &= _check(f"call_tool({name})", not result.is_error, sorted(data)[:6])
    return ok


async def run() -> int:
    try:
        ok = await search()
    except UpstreamUnavailable as exc:
        print(f"SKIP: the host did not answer ({exc})")
        print("SKIPPED")
        return 75
    ok &= await registry()
    ok &= await reading()
    ok &= await project()
    ok &= await totals()
    ok &= await errors()
    ok &= await through_server()
    print("ALL OK" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
