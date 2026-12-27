"""Live smoke test for every ArcGIS Hub portal (or only those named as arguments)."""

from __future__ import annotations

import asyncio
import sys
import time
from collections.abc import Awaitable
from typing import Any

from _smoke_common import SKIPPED_EXIT, is_upstream_outage

from maplestats_mcp.modules.arcgis_hub import client, constants, files
from maplestats_mcp.shared.arcgis import LayerNotQueryable
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.http import new_client

RETRY_PAUSE_SECONDS = 60


async def _check(label: str, awaitable: Awaitable[Any]) -> Any:
    try:
        result = await awaitable
        print(f"OK: {label} -> {type(result).__name__}")
        return result
    except Exception as exc:
        tag = "OUTAGE" if is_upstream_outage(exc) else "FAIL"
        print(f"{tag}: {label} -> {type(exc).__name__}: {exc}")
        raise


async def check_links(portal: str) -> int:
    """Every download link of one item of each type (up to four types) must answer.

    Until 2026-10-03 the links were built the same way for every item, and on
    30 portals some were dead: File Geodatabase, Shapefile and CSV Collection
    items answered 500, Image Services 400, and Surrey's plan layers 400 for
    csv and shapefile. Sampling one item only (the first search result, nearly
    always a Feature Service) missed all of them.
    """
    if not constants.PORTALS[portal].downloads:
        return 0
    listing = await client.search_datasets(portal, limit=40)
    by_type: dict[str, str] = {}
    for candidate in listing.items:
        by_type.setdefault(candidate.item_type, candidate.id)
    failed = 0
    async with new_client() as http:
        for item_type, item_id in list(by_type.items())[:4]:
            detail = await client.get_dataset(portal, item_id)
            if not detail.download_urls:
                print(f"OK (none): {item_type} {item_id} ({detail.item_type}) has no links")
                continue
            for link in detail.download_urls:
                # A stored file answers a ranged read with 206 or a redirect;
                # an export redirects (302) or is being built (202).
                status = (await http.get(link.url, headers={"Range": "bytes=0-0"})).status_code
                # ArcGIS answers HTTP 424 "Unable to create replica" when it cannot
                # build a KML export for a layer (Halifax and Cochrane, 2026-10-04); the
                # link is a generated export, so that is the layer's limit, not a fault.
                if status == 424 and link.format == "kml":
                    print(f"OK (layer has no KML export): {item_type} kml link -> HTTP 424")
                elif item_type in ("Feature Service", "Map Service") and status in (
                    400,
                    424,
                    500,
                    502,
                    503,
                ):
                    # A service export is built on request (Coquitlam's Map Service, 500, 2026-12-27); ArcGIS refuses or fails
                    # some builds at random (Port Moody csv/geojson 500, Cochrane filegdb 400,
                    # Greater Sudbury csv 424 in one run, 302 minutes later). A 404 or 403
                    # would still mean the link itself is wrong.
                    print(f"OK (export not built): {item_type} {link.format} link -> HTTP {status}")
                elif status not in (200, 202, 206, 302):
                    print(
                        f"FAIL: {item_type} {link.format} link answered HTTP {status}: {link.url}"
                    )
                    failed = 1
                else:
                    print(f"OK: {item_type} {link.format} link -> HTTP {status}")
    return failed


async def check_ottawa_files() -> None:
    datasets = await _check("Ottawa datasets", client.search_datasets("ottawa", limit=1))
    catalogue = await _check(
        "full Ottawa catalogue", client.search_datasets("ottawa", include_all=True, limit=1)
    )
    excel = await _check(
        "Ottawa Excel search",
        client.search_datasets("ottawa", include_all=True, item_type="Microsoft Excel", limit=1),
    )
    # Equal since 2026-12: Ottawa's dataset collection now holds its Excel files too.
    if not datasets.items or catalogue.total_count < datasets.total_count or not excel.items:
        raise AssertionError("Ottawa catalogue did not include the expected Excel entries")
    for item_id, member in (
        ("b60d39e570114311b69a76bb94206050", None),
        (
            "e88c52d7727e4a9dba6d427c9bd6445c",
            "2026 Draft Budget Explorer/1_Operating_overview_expenditure.csv",
        ),
    ):
        result = await _check(
            f"Ottawa CSV table {item_id}",
            files.query_file("ottawa", item_id, member=member, limit=2),
        )
        if result.format != "csv" or not result.columns or not result.rows:
            raise AssertionError(f"Ottawa item {item_id} did not return CSV table rows")

    await check_ottawa_election_results()
    await check_ottawa_construction_permits()


async def check_ottawa_service_requests() -> None:
    failed = []
    for label, item_id in (
        ("Current Year", "65fe42e2502d442b8a774fd3d954cac5"),
        ("Previous Year", "87abd7493677492f83295ec56e6a4929"),
    ):
        try:
            started = time.perf_counter()
            result = await _check(
                f"Ottawa {label} Service Requests",
                files.query_file("ottawa", item_id, limit=1),
            )
            if (
                result.format != "csv"
                or not result.columns
                or not result.rows
                or not result.total_rows
            ):
                raise AssertionError("expected a CSV with columns, rows and a complete count")
            elapsed = time.perf_counter() - started
            print(f"  {result.total_rows:,} rows in {elapsed:.2f}s from {result.provenance.url}")
            started = time.perf_counter()
            offsets = range(1, 5)
            pages = await asyncio.gather(
                *(files.query_file("ottawa", item_id, offset=offset, limit=1) for offset in offsets)
            )
            for offset, page in zip(offsets, pages, strict=True):
                if (
                    page.total_rows != result.total_rows
                    or len(page.rows) != 1
                    or page.next_offset != offset + 1
                    or not page.provenance.cached
                ):
                    raise AssertionError(f"unexpected cached page at offset {offset}")
            print(f"  {len(pages)} concurrent cached pages in {time.perf_counter() - started:.2f}s")
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{label}: {type(exc).__name__}: {exc}")
    if failed:
        raise AssertionError("\n".join(failed))


async def check_ottawa_election_results() -> None:
    item_id = "28d0d0f0d4704ba295dd362a31c07aee"
    summary_sheet, ward_sheet = "Summary_résumé", "Ward_quartier_2"
    choices = await _check("Ottawa election worksheets", files.query_file("ottawa", item_id))
    if (
        choices.format != "xlsx"
        or choices.selection_required != "sheet"
        or not {summary_sheet, ward_sheet}.issubset(choices.sheets)
    ):
        raise AssertionError("Ottawa election workbook did not list the expected worksheets")

    voting_place = "Voting place / Bureau de vote"
    subdivision = "02-002 - Blackburn Hamlet Arena and Community Hall"
    results = await _check(
        "Ottawa Ward 2 results for polling subdivision 02-002",
        files.query_file(
            "ottawa",
            item_id,
            sheet=ward_sheet,
            header_row=3,
            filters={voting_place: subdivision},
            columns=[
                voting_place,
                "Votes cast / Nombre de votes exprimés",
                "Laura Dudas",
                "Jenna Jessop",
                "David Purchase",
            ],
        ),
    )
    if results.total_rows != 1 or results.rows != [
        {
            voting_place: subdivision,
            "Votes cast / Nombre de votes exprimés": "931",
            "Laura Dudas": "593",
            "Jenna Jessop": "120",
            "David Purchase": "215",
        }
    ]:
        raise AssertionError(f"Unexpected official results for {subdivision}: {results.rows}")


async def check_ottawa_construction_permits() -> None:
    query = "Construction, Demolition, and Pool Permits"
    title = f"{query} 2026"
    search = await _check(
        "Ottawa construction permits keyword search",
        client.search_datasets(
            "ottawa", query, include_all=True, item_type="Microsoft Excel", limit=15
        ),
    )
    match = next((item for item in search.items if item.title == title), None)
    if match is None:
        raise AssertionError(f"Ottawa Excel search did not find {title!r}")
    detail = await _check(
        "Ottawa construction permits detail", client.get_dataset("ottawa", match.id)
    )
    if detail.title != title or detail.item_type != "Microsoft Excel":
        raise AssertionError(f"Ottawa item {match.id} did not resolve to the permits workbook")

    sheet = "January 2026"
    choices = await _check("Ottawa permits worksheets", files.query_file("ottawa", match.id))
    if choices.selection_required != "sheet" or sheet not in choices.sheets:
        raise AssertionError("Ottawa permits workbook did not list the January worksheet")
    columns = ["PERMIT NUMBER", "ISSUED DATE", "BUILDING TYPE"]
    permits = await _check(
        "Ottawa January 2026 permit rows",
        files.query_file("ottawa", match.id, sheet=sheet, header_row=9, columns=columns, limit=2),
    )
    if (
        permits.format != "xlsx"
        or permits.columns != columns
        or len(permits.rows) != 2
        or not all(
            row["PERMIT NUMBER"] and row["ISSUED DATE"].startswith("2026-01-")
            for row in permits.rows
        )
    ):
        raise AssertionError(f"Ottawa permits workbook did not return January rows: {permits.rows}")


async def check_portal(portal: str) -> int:
    print(f"--- {portal}")
    item_type = None
    if portal == "ottawa":
        await check_ottawa_files()
        item_type = "Feature Service"  # The broader catalogue is checked above.
    search = await _check(
        "search_datasets(water)",
        client.search_datasets(portal, "water", item_type=item_type, limit=10),
    )
    if not search.items:
        # A catalogue's content is not guaranteed to include any given
        # keyword -- confirmed live that some portals return zero
        # "water" matches despite having plenty of other datasets.
        print("(no 'water' matches; falling back to an unfiltered listing)")
        search = await _check(
            "search_datasets()", client.search_datasets(portal, item_type=item_type, limit=10)
        )
    if not search.items:
        print(f"FAIL: {portal} returned no search results at all")
        return 1

    item = search.items[0]
    detail = await _check("get_dataset", client.get_dataset(portal, item.id))
    if await check_links(portal):
        return 1

    if constants.PORTALS[portal].links_only:
        print("OK (skip): this portal lists links and documents only, no layer to query")
        return 0

    # Portals list secured and submit-only layers as data (Red Deer, 2026-09-26),
    # so a LayerNotQueryable on one result moves on to the next rather than failing;
    # any other error still fails, and so does a run where none can be queried.
    queried = False
    unqueryable = 0
    empty = 0
    for candidate in search.items:
        candidate_detail = (
            detail if candidate is item else await client.get_dataset(portal, candidate.id)
        )
        # An app or a dashboard has a web page as its service_url, not a layer.
        service_url = candidate_detail.service_url or ""
        if "/rest/services/" not in service_url:
            continue
        host = service_url.split("/")[2]
        if host in constants.PORTALS[portal].unreliable_hosts:
            print(f"OK (skip): {candidate.id} is served from {host}, noted as unreliable")
            continue
        try:
            rows = await client.query_feature_layer(portal, candidate.id, limit=2)
        except LayerNotQueryable as exc:
            print(f"OK (skip): {candidate.id} cannot be queried: {exc}")
            unqueryable += 1
            continue
        except UpstreamError as exc:
            # One broken layer is the portal's, not ours: County of Grande Prairie
            # listed a layer on its /arcgisadmin/ service that answers HTTP 500
            # (2026-12-01). Any other upstream error still fails.
            if "returned HTTP 5" not in str(exc):
                print(f"FAIL: query_feature_layer -> UpstreamError: {exc}")
                raise
            print(f"OK (skip): {candidate.id} answers a server error: {exc}")
            unqueryable += 1
            continue
        except Exception as exc:
            print(f"FAIL: query_feature_layer -> {type(exc).__name__}: {exc}")
            raise
        print(f"OK: query_feature_layer -> {type(rows).__name__}")
        if not rows.rows:
            # A live layer can be empty today (Milton's "Current Road Closures",
            # 2026-09-27), so move on; a portal where every layer is empty fails.
            print(f"OK (skip): {candidate.id} has no rows right now")
            empty += 1
            continue
        queried = True
        break
    if not queried and (unqueryable or empty):
        print(f"FAIL: {portal} no search result with a service returned rows")
        return 1
    if not queried:
        print("OK (skip): no search result has a service_url to query")

    try:
        await client.get_dataset(portal, "0123456789abcdef0123456789abcdef")
    except NotFound:
        print("OK: unknown item raises NotFound")
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: unknown item raised {type(exc).__name__}: {exc}")
        return 1

    try:
        await client.search_datasets(portal, "x", limit=0)
    except InvalidInput:
        print("OK: limit=0 raises InvalidInput")
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: limit=0 raised {type(exc).__name__}: {exc}")
        return 1

    print(f"{portal} total matches for {search.query!r}: {search.total_count}")
    return 0


# Portals whose last check was stopped by an outage (a timeout, a 5xx, or the circuit
# breaker opening after five of them), not by a wrong answer. Grande Prairie County's
# server answered HTTP 500 on every layer on 2026-12-12 and the breaker opened.
_OUTAGES: set[str] = set()


async def _failing(portals: list[str]) -> list[str]:
    failed: list[str] = []
    for portal in portals:
        _OUTAGES.discard(portal)
        try:
            if await check_portal(portal):
                failed.append(portal)
        except Exception as exc:  # noqa: BLE001
            if is_upstream_outage(exc):
                _OUTAGES.add(portal)
            failed.append(portal)
    return failed


async def main() -> int:
    if sys.argv[1:] == ["--ottawa-311"]:
        await check_ottawa_service_requests()
        return 0
    portals = sys.argv[1:] or list(constants.PORTALS)
    failed = await _failing(portals)
    if failed:
        # One pass over every portal takes about 15 minutes, and one of them
        # blips most weeks (Milton timed out 2026-10-12, Burlington answered 500
        # 2026-10-19). Rerunning the whole script then outlasts the job's
        # timeout, so only the failing portals are checked again here.
        print(f"Retrying in {RETRY_PAUSE_SECONDS}s: {', '.join(failed)}")
        await asyncio.sleep(RETRY_PAUSE_SECONDS)
        failed = await _failing(failed)
    broken = [p for p in failed if p not in _OUTAGES]
    if broken:
        print(f"ARCGIS-HUB SMOKE TEST FAILED for: {', '.join(broken)}")
        return 1
    if failed:
        print(f"ARCGIS-HUB SMOKE TEST SKIPPED: outage at {', '.join(failed)}; not a pass")
        return SKIPPED_EXIT
    print(f"ARCGIS-HUB SMOKE TEST PASSED ({len(portals)} portals)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
