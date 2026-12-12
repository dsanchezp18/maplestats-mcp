"""Live smoke test for every CKAN portal (or only those named as arguments)."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Awaitable
from typing import Any

from _smoke_common import SKIPPED_EXIT, is_upstream_outage

from maplestats_mcp.modules.ckan import aggregate, client, constants, documents
from maplestats_mcp.modules.ckan.schemas import Condition
from maplestats_mcp.shared.errors import CloudflareChallenge, NotFound

# One DataStore-active resource per portal, confirmed live when each
# portal was added. Alberta has no DataStore-active resources (checked
# 2026-10-02: 0 of 37,487 packages), so it has no entry here.
DATASTORE_RESOURCES = {
    "federal": "3eb35dcd-9b0c-4ae9-a45c-e5e481567c23",
    "on": "ea9dc29c-b4f1-4426-b1f2-974ce995aca1",
    "bc": "d9377320-2c9e-4a3a-ba4a-af84ae3e344c",
    "qc": "9136d84a-8273-4777-ad68-9ab05d270322",
    "nt": "539e9585-ed0e-410f-9dcc-fe6a9fdacbb0",
    "montreal": "b7817317-55ca-4f23-98fe-30cf6c36d57c",
    "toronto": "e9f77756-2baf-46ba-b2c6-4050e2fba755",
    "regina": "38971b87-f58d-4499-8382-a30159a6da01",
    # Niagara Weather Information Systems, January to April 2021 (2,500 rows).
    "niagara": "913c64d3-7de0-425a-9c96-92acaa55deba",
}


async def _toronto_aggregate() -> bool:
    # TTC subway delays since 2025 (about 50,000 rows; no datastore_search_sql): minutes
    # of delay by code in March 2025, totalled by the scan. Checked 2026-12-05.
    result = await _check(
        "datastore_aggregate (scan)",
        aggregate.datastore_aggregate(
            "toronto",
            "6088e14f-e46e-4f5c-9daa-dea1359ad396",
            group_by=["Code"],
            metrics=["sum:Min Delay", "count"],
            where=[Condition(column="Date", op="starts_with", value="2025-03")],
            limit=5,
        ),
    )
    ok = result.method == "scan" and (result.rows_matched or 0) > 1000 and result.groups
    print(("OK" if ok else "FAIL") + f": toronto TTC delays March 2025 -> {result.groups[:2]}")
    return bool(ok)


async def _montreal_aggregate() -> bool:
    # Montréal road collisions (218,272 rows): fatal or serious collisions with a
    # cyclist victim, by year. GRAVITE holds 'Mortel' and 'Grave'. Checked 2026-12-05.
    result = await _check(
        "datastore_aggregate (montreal collisions)",
        aggregate.datastore_aggregate(
            "montreal",
            "05deae93-d9fc-4acb-9779-e0942b5e962f",
            group_by=["AN"],
            metrics=["count", "sum:NB_VICTIMES_VELO"],
            where=[
                Condition(column="GRAVITE", op="in", value=["Mortel", "Grave"]),
                Condition(column="NB_VICTIMES_VELO", op=">", value=0),
            ],
            order="groups",
        ),
    )
    ok = result.method == "sql" and len(result.groups) >= 5
    print(
        ("OK" if ok else "FAIL") + f": montreal cyclist collisions by year -> {result.groups[:2]}"
    )
    return ok


AGGREGATE_CHECKS = {"toronto": _toronto_aggregate, "montreal": _montreal_aggregate}


async def _check(label: str, awaitable: Awaitable[Any]) -> Any:
    try:
        result = await awaitable
        print(f"OK: {label} -> {type(result).__name__}")
        return result
    except Exception as exc:
        # An outage is raised without a FAIL line, so it is skipped, not failed.
        tag = "OUTAGE" if is_upstream_outage(exc) else "FAIL"
        print(f"{tag}: {label} -> {type(exc).__name__}: {exc}")
        raise


async def check_portal(portal: str) -> int:
    info = constants.PORTALS[portal]
    print(f"--- {portal}")
    search = await _check("search_datasets()", client.search_datasets(portal, rows=3))
    if not search.packages:
        print(f"FAIL: {portal} returned no datasets")
        return 1

    detail = await _check("get_dataset", client.get_dataset(portal, search.packages[0].id, "fr"))
    await _check(
        "get_dataset_documents",
        documents.get_dataset_documents(portal, search.packages[0].id),
    )
    if detail.resources:
        await _check("get_resource", client.get_resource(portal, detail.resources[0].id))

    orgs = await _check("list_organizations", client.list_organizations(portal))
    if orgs.organizations:
        await _check(
            "get_organization", client.get_organization(portal, orgs.organizations[0].name)
        )
    await _check("list_licenses", client.list_licenses(portal))
    if info.has_tags:
        await _check("list_tags", client.list_tags(portal))
    if info.groups != "none":
        groups = await _check("list_groups", client.list_groups(portal))
        if groups.groups:
            await _check("get_group", client.get_group(portal, groups.groups[0].name))

    if info.has_datastore:
        rows = await _check(
            "datastore_search",
            client.datastore_search(portal, DATASTORE_RESOURCES[portal], limit=2),
        )
        if not rows.records:
            print(f"FAIL: {portal} datastore_search returned no rows")
            return 1
        if info.has_datastore_sql:
            # ckan_datastore_aggregate through the portal's datastore_search_sql.
            counted = await _check(
                "datastore_aggregate (sql)",
                aggregate.datastore_aggregate(portal, DATASTORE_RESOURCES[portal]),
            )
            if counted.method != "sql" or not counted.groups[0]["count"]:
                print(f"FAIL: {portal} datastore_aggregate did not count by SQL")
                return 1
    if portal in AGGREGATE_CHECKS and not await AGGREGATE_CHECKS[portal]():
        return 1

    try:
        await client.get_dataset(portal, "__maple_missing_dataset__")
        print("FAIL: unknown dataset did not raise")
        return 1
    except NotFound:
        print("OK: unknown dataset raises NotFound")
    return 0


async def main() -> int:
    portals = sys.argv[1:] or list(constants.PORTALS)
    failures = 0
    skipped = 0
    outages = 0
    for portal in portals:
        try:
            failures += await check_portal(portal)
        except CloudflareChallenge as exc:
            # The host blocks automated clients and MapleStats never bypasses it.
            print(f"SKIP: {portal} blocked by a Cloudflare challenge ({exc})")
            skipped += 1
        except Exception as exc:  # noqa: BLE001
            # BC's catalogue timed out on connect on 2026-12-12: an outage, not a failure.
            if is_upstream_outage(exc):
                print(f"SKIP: {portal} unavailable ({type(exc).__name__}: {exc})")
                outages += 1
            else:
                failures += 1
    passed = len(portals) - failures - skipped - outages
    print(f"\n{passed}/{len(portals)} portals passed, {skipped} skipped, {outages} down")
    if failures:
        return 1
    return SKIPPED_EXIT if outages else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
