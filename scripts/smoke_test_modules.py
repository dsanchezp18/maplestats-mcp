"""Live smoke test for every module without its own smoke_test_<module>.py.

Calls each tool through the real server (in-process fastmcp.Client, via
the call_tool meta-tool), so registration, argument validation and the
client are all exercised against the live source. Later steps take
identifiers from earlier results (a CIHI slug, a DFO station code), so
the chain also checks that one tool's output feeds the next.

tests/test_live_coverage.py fails if a module has neither its own
script nor a step here, so a new module cannot ship without a live check.

With --url, the same steps go over HTTP to a hosted server instead (the
Azure endpoint after a deploy, say), so what is checked is the deployed code
on the host's network. Each call opens its own session and the calls are
spaced to stay under the hosted rate limit.

With --quick, one step per tool runs: its first step with fixed arguments that
must answer (110 steps), plus, for a module with no such step, its first refusal.
The check after each deploy uses it. The full chain of 230 steps ran after every
deploy until 2026-12-04, about 35 times a week. It was two thirds of the hosted
server's calls and sent a share of every publisher's traffic on each deploy. One
call per tool still shows that the deployed code reaches each source from Azure's
network, and the weekly run (smoke.yml) checks the rest.

Usage:
    uv run python scripts/smoke_test_modules.py            # every module
    uv run python scripts/smoke_test_modules.py cihi aer   # some modules
    uv run python scripts/smoke_test_modules.py --url https://mcp.maplestats.danielstats.io/mcp
    uv run python scripts/smoke_test_modules.py --quick --url https://mcp.maplestats.danielstats.io/mcp
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Self

from _smoke_common import SKIPPED_EXIT, note_skipped_host
from fastmcp import Client
from mcp.types import Implementation, TextContent

from maplestats_mcp.retired import RETIRED_MODULES
from maplestats_mcp.server import mcp

Context = dict[str, Any]
Args = dict[str, Any] | Callable[[Context], dict[str, Any]]
Check = Callable[[Any], bool]


@dataclass(frozen=True)
class Step:
    module: str
    tool: str
    args: Args
    check: Check = lambda data: True
    # When set, the step passes only if the call is an error whose text
    # contains this string (a bad input that must be refused, not answered).
    expect_error: str | tuple[str, ...] | None = None
    # Steps ask call_tool for the full result, which the checks were written
    # against; a brief one writes six or more rows as CSV text and leaves out
    # null fields. `brief=True` checks the brief form itself.
    brief: bool = False
    # When set, a result it returns true for says the source did not answer (a
    # result, not an error): a skip, like an [upstream_unavailable] error.
    source_down: Check | None = None


def _not_reread(data: Any) -> bool:
    """check_answer could not re-read a figure because its source did not answer."""
    return any("not re-read" in note for note in data.get("notes", []))


def _non_empty(key: str) -> Check:
    return lambda data: bool(data.get(key))


def _iso_date(value: Any) -> bool:
    try:
        datetime.strptime(f"{value}+0000", "%Y-%m-%d%z")
    except ValueError:
        return False
    return True


def _not_required_is_zero(card: dict[str, Any]) -> bool:
    """FCAC's "Not required" minimum income must come back as 0, not null."""
    income = next(
        (s["items"] for s in card["sections"] if s["key"] == "minimum_income_required"), []
    )
    fields = ("minimum_personal_income", "minimum_household_income")
    return all(
        card[field] == 0.0
        for item, field in zip(income, fields, strict=False)
        if item["value"].lower() in ("not required", "non requis")
    )


_TODAY = datetime.now(UTC).date()


def _alberta_midnight_gap() -> bool:
    """True from 06:00 to 09:59 UTC: Alberta's midnight (06:00 or 07:00 UTC, by the
    zone's offset) has passed, but a source that posts "yesterday" after midnight has
    not yet. The deploy-time live check fell here on 2026-12-04 and 2026-12-06 (a
    merge in the Alberta evening), and the sources were not at fault."""
    return 6 <= datetime.now(UTC).hour < 10


# Modules whose upstream is down; remove an entry once the source responds.
# Retired modules (catalogue.RETIRED_MODULES) keep their steps for when they return.
DOWN_MODULES: dict[str, str] = {**RETIRED_MODULES}

# Single tools whose upstream is down while the rest of their module works.
# oee.nrcan.gc.ca was unreachable from 2026-09-29 to at least 2026-10-03 and
# answered again on 2026-11-07, so its tools run again.
DOWN_TOOLS: dict[str, str] = {}


# A call opens a session (initialize, its notice, the call: three requests; 727
# requests for about 245 calls on Azure, 2026-11-22). The Azure server allowed 60
# requests a minute per caller then, not the default 120 (set by hand; docker.yml has
# set 120 since 2026-11-23): measured 2026-11-22, the 61st request in a minute got a
# 429. One call every 2 s peaked at 60 to 66 a minute and met 23 refusals per run;
# one every 3.2 s keeps a caller at 56 at most.
_HOSTED_CALL_SPACING_SECONDS = 3.2


# After a refused call: a 429 waits the Retry-After the server sends (its window is 60 s),
# anything else (a 503 when every slot is busy, an ingress 502 or 504, a dropped
# connection) waits these seconds before the next try.
_HOSTED_RETRY_WAITS_SECONDS = (15.0, 30.0)
_HOSTED_MAX_RETRY_AFTER_SECONDS = 65.0


# The name the hosted server's /stats labels these calls by (shared/usage.py's
# CLIENT_LABELS): "smoke-check" is left out of last_7_days, as uptime.yml's
# "uptime-check" is, so the deliberate expect_error failures do not read as callers'.
_SMOKE_CLIENT_INFO = Implementation(name="smoke-check", version="1")


class _HostedClient:
    """The call_tool of fastmcp.Client, one HTTP session per call to a hosted server.

    A session held for the whole run was dropped by Azure's ingress partway through
    (ReadError, 2026-11-19). On 2026-11-20 six steps failed on Azure with the MCP
    client's "Server returned an error response", which is what it says for any HTTP
    status of 400 or more whose body is not a JSON-RPC error: the server's own 429
    (rate limit) or 503 (every slot busy), or an ingress error. The retry came 2 s
    later and met the same refusal, and the status was lost. Now each error response's
    status (and Retry-After) is recorded, the call is tried three times, waiting as
    the server asks on a 429 and longer on anything else, and a call that still fails
    says which status it met, so the run goes on.
    """

    def __init__(self, url: str) -> None:
        self.url = url

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def call_tool(self, name: str, arguments: dict[str, Any], **kwargs: Any) -> Any:
        from types import SimpleNamespace

        from fastmcp.client.transports import StreamableHttpTransport
        from mcp.shared._httpx_utils import create_mcp_http_client
        from mcp.shared.exceptions import MCPError

        refused: list[tuple[int, str | None]] = []

        async def note(response: Any) -> None:
            if response.status_code >= 400:
                refused.append((response.status_code, response.headers.get("retry-after")))

        # fastmcp passes follow_redirects (and the timeout only when it has one), which
        # create_mcp_http_client does not take.
        def factory(
            headers: dict[str, str] | None = None,
            timeout: Any = None,
            auth: Any = None,
            follow_redirects: bool = True,
        ) -> Any:
            http = create_mcp_http_client(headers=headers, timeout=timeout, auth=auth)
            http.follow_redirects = follow_redirects
            http.event_hooks.setdefault("response", []).append(note)
            return http

        problem: Exception | None = None
        met: list[int] = []
        wait = _HOSTED_CALL_SPACING_SECONDS
        for attempt in range(len(_HOSTED_RETRY_WAITS_SECONDS) + 1):
            await asyncio.sleep(wait)
            refused.clear()
            transport = StreamableHttpTransport(self.url, httpx_client_factory=factory)
            try:
                async with Client(transport, timeout=180, client_info=_SMOKE_CLIENT_INFO) as client:
                    return await client.call_tool(name, arguments, **kwargs)
            except (MCPError, OSError, RuntimeError) as exc:
                problem = exc
            met += [status for status, _ in refused]
            if attempt == len(_HOSTED_RETRY_WAITS_SECONDS):
                break
            # A failed attempt can meet two refusals (its request, then the session's
            # close); a 429's Retry-After is what to wait for.
            status, retry_after = next(
                (r for r in refused if r[0] == 429), refused[-1] if refused else (0, None)
            )
            if status == 429 and retry_after and retry_after.isdigit():
                wait = min(_HOSTED_MAX_RETRY_AFTER_SECONDS, float(retry_after) + 1)
            else:
                wait = _HOSTED_RETRY_WAITS_SECONDS[attempt]
            print(f"     {name}: HTTP {status or 'no answer'}, trying again in {wait:.0f} s")
        statuses = "HTTP " + ", ".join(map(str, met)) if met else "no HTTP status"
        text = f"[hosted_connection] {type(problem).__name__}: {problem} ({statuses})"
        return SimpleNamespace(is_error=True, content=[TextContent(type="text", text=text)])


async def _ourcommons_down_on_ci() -> tuple[str, bool]:
    """Why ourcommons.ca cannot be checked from a GitHub runner ("" when it can), and
    whether that is an outage. An HTTP 403 is the runner's block (seen 2026-10-04)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return "", False
    import httpx

    try:
        async with httpx.AsyncClient(timeout=30) as http:
            response = await http.get("https://www.ourcommons.ca/members/en/search/xml")
    except httpx.TransportError as exc:
        # Uncaught, it ended the run before any of the other modules was checked.
        return f"not reachable from this runner ({type(exc).__name__})", True
    return ("blocked on this runner (HTTP 403)" if response.status_code == 403 else ""), False


STEPS: list[Step] = [
    # Alberta Economic Dashboard
    Step("ab_economic", "ab_economic_list_indicators", {}, _non_empty("indicators")),
    Step(
        "ab_economic",
        "ab_economic_get_indicator_series",
        lambda ctx: {
            "indicator": _first_row(ctx["ab_economic_list_indicators"]["indicators"])["name"]
        },
    ),
    Step("ab_economic", "ab_economic_list_tables", {"query": "employment"}, _non_empty("tables")),
    Step(
        "ab_economic",
        "ab_economic_get_table_fields",
        lambda ctx: {"table": _first_row(ctx["ab_economic_list_tables"]["tables"])["table"]},
    ),
    Step(
        "ab_economic",
        "ab_economic_get_data",
        lambda ctx: {
            "table": _first_row(ctx["ab_economic_list_tables"]["tables"])["table"],
            "limit": 5,
        },
    ),
    # Alberta Energy Regulator
    # The default (yesterday) is the latest posted list, so it carries no stale note
    # (brief results leave out a null field). Just after Alberta's midnight the new
    # day's file is not posted yet and the weekday file still holds last week's list;
    # that one-week lag is the tool's own note being right, so only then it passes.
    Step(
        "aer",
        "aer_get_well_licences_daily",
        {},
        lambda data: (
            bool(data["raw_text"])
            and (
                data.get("note") is None
                or (
                    _alberta_midnight_gap()
                    and (
                        date.fromisoformat(data["expected_date"])
                        - date.fromisoformat(data["report_date"])
                    ).days
                    == 7
                )
            )
        ),
    ),
    # Sizes come back only when the HEAD asks for identity encoding.
    Step(
        "aer",
        "aer_get_well_licence_archive_link",
        {"year": 2025},
        lambda data: data["exists"] and (data["size_bytes"] or 0) > 0,
    ),
    # Last year's single ZIP comes during January (2025's on Jan 26, 2026). Until then AER's
    # page lists the year's monthly files, and the note must name them: without that list a
    # missing file still fails, as a moved address would.
    Step(
        "aer",
        "aer_get_well_licence_archive_link",
        {"year": _TODAY.year - 1},
        lambda data: (
            (data["size_bytes"] or 0) > 0
            if data["exists"]
            else "Months posted now: 1" in data["note"]
        ),
    ),
    Step("aer", "aer_get_well_licence_archive_link", {"year": 1850}, expect_error="2017"),
    Step(
        "aer",
        "aer_get_production_volumes_link",
        {"product": "oil"},
        lambda data: data["exists"] and (data["size_bytes"] or 0) > 0,
    ),
    # ST3 read as rows, one step per workbook layout (values read from the
    # files themselves on 2026-11-19). The current year: months published so
    # far, in m3, with the supply and disposition sections.
    Step(
        "aer",
        "aer_st3_get_monthly_statistics",
        {"product": "oil"},
        lambda data: (
            data["years"][-1]["year"] >= 2026
            and len(data["years"][-1]["published_months"]) >= 1
            and any(
                o["item"] == "Total Production" and o["unit"] == "m3" for o in data["observations"]
            )
            and any(
                (o.get("section") or "").startswith("DISPOSITION") for o in data["observations"]
            )
        ),
    ),
    # A past year's file: January 2025 total oil and equivalent production.
    Step(
        "aer",
        "aer_st3_get_monthly_statistics",
        {"product": "oil", "start_year": 2025, "end_year": 2025, "item": "Total Production"},
        lambda data: any(
            o["period"] == "2025-01"
            and o["item"] == "Total Production"
            and o["value"] == 20656335.2
            for o in data["observations"]
        ),
    ),
    # 2019 from the 2017-2019 ZIP, months in columns C-N rather than D-O.
    Step(
        "aer",
        "aer_st3_get_monthly_statistics",
        {"product": "ethane", "start_year": 2019, "end_year": 2019, "item": "Opening Inventory"},
        lambda data: (
            data["years"][0]["member"] == "Ethane_2019.xlsx"
            and data["observations"][0]["value"] == 736335.8
        ),
    ),
    # The revised 2026 gas sheet (label in column A, dashes for months to come):
    # US removals by PADD, and the method change in revision_note.
    Step(
        "aer",
        "aer_st3_get_monthly_statistics",
        {"product": "gas", "start_year": 2026, "end_year": 2026, "item": "USA Removals"},
        lambda data: (
            any(o["item"] == "PADD2" and o["unit"] == "10^3 m3" for o in data["observations"])
            and "April 2026" in data["revision_note"]
        ),
    ),
    # 2023 oil prices exist only as an old .xls; the 2024 file is titled 2023.
    Step(
        "aer",
        "aer_st3_get_monthly_statistics",
        {"product": "oil_prices", "start_year": 2023, "end_year": 2024, "item": "Light"},
        lambda data: (
            {(o["period"], o["value"]) for o in data["observations"]}
            >= {("2023-09", 704.94), ("2024-09", 535.12)}
            and data["years"][1]["note"] is not None
        ),
    ),
    # Every year from 2017: ten workbooks across all the layouts.
    Step(
        "aer",
        "aer_st3_get_monthly_statistics",
        {"product": "ngl", "start_year": 2017, "item": "Total Removals"},
        lambda data: (
            [y["year"] for y in data["years"]][:10] == list(range(2017, 2027))
            and {o["year"] for o in data["observations"]} >= set(range(2017, 2027))
        ),
    ),
    # Butane 2021 is linked as a PDF only.
    Step(
        "aer",
        "aer_st3_get_monthly_statistics",
        {"product": "butane", "start_year": 2021, "end_year": 2021},
        expect_error="years are",
    ),
    Step("aer", "aer_st3_get_monthly_statistics", {"product": "coal"}, expect_error="oil_prices"),
    # ST98: the latest edition lists its figures, and at least one runs into
    # AER's forecast years.
    Step(
        "aer",
        "aer_st98_list_tables",
        {},
        lambda data: (
            data["edition"] >= 2026
            and len(data["editions"]) >= 5
            and any(t["has_forecast"] for t in data["tables"])
        ),
    ),
    # The 2026 report: Alberta produces 18 503 PJ of primary energy in 2035
    # (sum of the petajoule columns of the workbook's Figure 8), a forecast.
    Step(
        "aer",
        "aer_st98_get_table",
        {
            "table": "figure_8",
            "edition": 2026,
            "series": "petajoules",
            "start_year": 2035,
            "end_year": 2035,
        },
        lambda data: (
            abs(sum(o["value"] or 0 for o in data["observations"]) - 18503) < 1
            and all(o["forecast"] for o in data["observations"])
        ),
    ),
    Step(
        "aer",
        "aer_st98_get_table",
        {"table": "table_1", "edition": 2025},
        lambda data: any("Montney" in (o["category"] or "") for o in data["observations"]),
    ),
    Step("aer", "aer_st98_get_table", {"table": "figure_99"}, expect_error="figure_1"),
    # Alberta Open Government Portal: describe counted 14 declared columns for
    # 5 named ones (2026-10-03); the count must match the names.
    Step(
        "ab_opendata",
        "ab_opendata_search_datasets",
        {"query": "income support caseload", "format": "xlsx", "limit": 1},
        _non_empty("datasets"),
    ),
    Step(
        "ab_opendata",
        "ab_opendata_describe_resource",
        lambda ctx: {
            "url": next(
                r["url"]
                for r in ctx["ab_opendata_search_datasets"]["datasets"][0]["resources"]
                if r["url"].endswith(".xlsx")
            )
        },
        lambda data: all(s["columns"] == len(s["column_names"]) for s in data["sheets"]),
    ),
    # BC lobbyists registry: `top` keeps the latest periods for month/year (stated
    # in the note) and the largest counts for every other grouping.
    Step(
        "bc_lobbyists",
        "bc_lobbyists_summarize_activity",
        {"group_by": "month", "top": 3},
        lambda data: (
            [r["key"] for r in data["rows"]] == sorted(r["key"] for r in data["rows"])
            and "most recent" in data["note"]
            and len(data["rows"]) == 3
        ),
    ),
    Step(
        "bc_lobbyists",
        "bc_lobbyists_summarize_activity",
        {"group_by": "ministry", "top": 3},
        lambda data: (
            [r["reports"] for r in data["rows"]]
            == sorted((r["reports"] for r in data["rows"]), reverse=True)
        ),
    ),
    # BC Stats: the sheet read reports its own counts, so the header_row bound
    # agrees with sheets[].rows (it said 284 against 286 on 2026-10-03).
    Step(
        "bc_stats",
        "bc_stats_list_files",
        {"query": "business incorporations"},
        _non_empty("files"),
    ),
    Step(
        "bc_stats",
        "bc_stats_read_file",
        lambda ctx: {"url": ctx["bc_stats_list_files"]["files"][0]["url"], "limit": 2},
        lambda data: any(
            s["counted"] and s["name"] == data["sheet"] and s["columns"] == len(data["header"])
            for s in data["sheets"]
        ),
    ),
    Step(
        "bc_stats",
        "bc_stats_read_file",
        lambda ctx: {"url": ctx["bc_stats_list_files"]["files"][0]["url"], "header_row": 9999},
        expect_error="trailing blank rows are not counted",
    ),
    # The projections workbook opens on 'READ ME'; the default skips it.
    Step(
        "bc_stats",
        "bc_stats_list_files",
        {"query": "population projections summary statistics"},
        _non_empty("files"),
    ),
    Step(
        "bc_stats",
        "bc_stats_read_file",
        lambda ctx: {"url": ctx["bc_stats_list_files"]["files"][0]["url"], "limit": 2},
        lambda data: data["sheet"].casefold().replace(" ", "") != "readme",
    ),
    # Edmonton Police Service: the rolling dataset starts and ends mid-month, so
    # its edge months are flagged partial; as_of is the load date; the closed
    # 2023 year is not "refreshed daily".
    Step(
        "eps",
        "eps_summarize_occurrences",
        {"group_by": "month"},
        lambda data: (
            data["groups"][0]["partial"] == (not data["data_from"].endswith("-01"))
            and all(g["partial"] is False for g in data["groups"][1:-1])
            and data["provenance"]["as_of"] is not None
        ),
    ),
    Step(
        "eps",
        "eps_summarize_occurrences",
        {"dataset": "2023", "group_by": "month", "top": 12},
        lambda data: (
            len(data["groups"]) == 12
            and not any(g["partial"] for g in data["groups"])
            and "daily" not in data["provenance"]["freshness"]
        ),
    ),
    Step(
        "eps",
        "eps_list_occurrences",
        {"limit": 1},
        lambda data: bool(data["occurrences"]) and data["provenance"]["as_of"] is not None,
    ),
    # Newfoundland and Labrador Statistics Agency: a "Current Month" workbook keeps
    # one sheet per month in calendar order; the default is the newest (it was
    # Jan2026 of Jan..Aug2026 on 2026-10-03), and header_rows joins split headers.
    Step(
        "nl_stats",
        "nl_stats_read_file",
        {
            "url": "https://www.stats.gov.nl.ca/Statistics/Topics/labour/Excel/"
            "LFC_AgeSex_Mthly_NL.xlsx",
            "header_rows": 3,
            "limit": 2,
        },
        lambda data: (
            data["sheet"] == data["sheets"][-1]["name"]
            and data["header"][3] == "Employment Total"
            and "Full-Time" in data["header"]
        ),
    ),
    Step(
        "nl_stats",
        "nl_stats_read_file",
        {
            "url": "https://www.stats.gov.nl.ca/Statistics/Topics/labour/Excel/"
            "LFC_AgeSex_Mthly_NL.xlsx",
            "header_row": 9999,
        },
        expect_error="has only",
    ),
    # Open Data NL: an unknown tag is NotFound (it was an empty success), tag
    # results carry dataset_type, and every query word must match.
    Step(
        "nl_opendata",
        "nl_opendata_search_datasets",
        {"tag_id": "999999"},
        expect_error="is not a tag on the portal",
    ),
    Step(
        "nl_opendata",
        "nl_opendata_search_datasets",
        {"tag_id": "4"},
        lambda data: bool(data["datasets"]) and all(d["dataset_type"] for d in data["datasets"]),
    ),
    Step(
        "nl_opendata",
        "nl_opendata_search_datasets",
        {"query": "population estimates newfoundland"},
        _non_empty("datasets"),
    ),
    # BC Geographic Warehouse
    Step(
        "bcgw",
        "bcgw_get_active_wildfires",
        {"limit": 3, "include_out": True},
        _non_empty("wildfires"),
    ),
    # By default "Out" fires are left out (they were 250 of 312 and came
    # first), and the largest fires lead.
    Step(
        "bcgw",
        "bcgw_get_active_wildfires",
        {"limit": 20},
        lambda data: (
            all(w["status"] != "Out" for w in data["wildfires"])
            and [w["size_hectares"] or 0 for w in data["wildfires"]]
            == sorted((w["size_hectares"] or 0 for w in data["wildfires"]), reverse=True)
        ),
    ),
    Step("bcgw", "bcgw_get_mining_tenure", {"limit": 3}),
    # owner_name matches word starts: "teck" must not reach "BIATECKI, ...".
    Step(
        "bcgw",
        "bcgw_get_mining_tenure",
        {"owner_name": "teck", "limit": 200},
        lambda data: (
            bool(data["tenures"])
            and all(
                any(w.lstrip("(").startswith("TECK") for w in (t["owner_name"] or "").split())
                for t in data["tenures"]
            )
        ),
    ),
    Step(
        "bcgw",
        "bcgw_query_layer",
        {"type_name": "WHSE_LAND_AND_NATURAL_RESOURCE.PROT_CURRENT_FIRE_PNTS_SP", "limit": 2},
    ),
    # Without property_names the request names the layer's attribute fields
    # (DescribeFeatureType), so no polygon is downloaded.
    Step(
        "bcgw",
        "bcgw_query_layer",
        {"type_name": "WHSE_MINERAL_TENURE.MTA_ACQUIRED_TENURE_SVW", "limit": 3},
        lambda data: (
            bool(data.get("records"))
            and "propertyName=" in data["provenance"]["url"]
            and "GEOMETRY" not in data["records"][0]
        ),
    ),
    # property_names used to drop the geometry (every record "geometry": null).
    Step(
        "bcgw",
        "bcgw_query_layer",
        {
            "type_name": "WHSE_LAND_AND_NATURAL_RESOURCE.PROT_CURRENT_FIRE_PNTS_SP",
            "property_names": "FIRE_NUMBER",
            "include_geometry": True,
            "limit": 2,
        },
        lambda data: bool(data["records"]) and all(r["geometry"] for r in data["records"]),
    ),
    # EPCOR water quality (the rest is in smoke_test_epcor.py): as_of is the
    # newest day with a value (it was null). The page lists today's row before
    # anything is published, so the last row is blank after Alberta's midnight
    # (2026-12-04 and 2026-12-06): compare with the last row that holds a value.
    Step(
        "epcor",
        "epcor_get_daily_water_quality",
        {"plant": "els"},
        lambda data: (
            data["provenance"]["as_of"] is not None
            and data["provenance"]["as_of"][:10]
            == [r for r in data["readings"] if any(r.get(f) is not None for f in data["units"])][
                -1
            ]["date"]
        ),
    ),
    # ETS real time (the rest is in smoke_test_ets.py): the feeds zero-pad
    # route ids ("004"), so the unpadded number must match too.
    Step("ets", "ets_get_vehicle_positions", {"limit": 1000}, _non_empty("vehicles")),
    Step(
        "ets",
        "ets_get_vehicle_positions",
        lambda ctx: {
            # No padded route running gives "" (every vehicle), failing the check.
            "route_id": next(
                (
                    v["route_id"].lstrip("0")
                    for v in ctx["ets_get_vehicle_positions"]["vehicles"]
                    if (v["route_id"] or "").startswith("0") and v["route_id"].lstrip("0")
                ),
                "",
            ),
            "limit": 5,
        },
        lambda data: (
            data["total_matches"] > 0
            and all(v["route_id"].startswith("0") for v in data["vehicles"])
        ),
    ),
    Step(
        "ets",
        "ets_get_service_alerts",
        {"limit": 1000},
        lambda data: all(
            len(a["active_periods"]) >= 1 or a["active_from"] is None for a in data["alerts"]
        ),
    ),
    # ISQ (the rest is in smoke_test_isq.py): table 4948 titles its years and
    # units from fields, so rows that differ only by unit carry it.
    Step(
        "isq",
        "isq_get_table",
        {"table": "revenu-disponible-composantes-mrc-ensemble-quebec", "lang": "en", "max_rows": 2},
        lambda data: (
            "Unité" in data["columns"]
            and "2024" in data["columns"]
            and not any(c.startswith("an_") for c in data["columns"])
            and data["rows"][0]["Unité"] != data["rows"][1]["Unité"]
            and data["title"].startswith("Disposable income")
        ),
    ),
    # One hit per slug when the French and English pages share it.
    Step(
        "isq",
        "isq_search_tables",
        {"query": "revenu disponible composantes mrc", "lang": "all"},
        lambda data: len({t["table"] for t in data["tables"]}) == len(data["tables"]) >= 1,
    ),
    # Transit (the rest is in smoke_test_transit.py): STM route "1" is a métro
    # line, left out under STM's terms, and must be named as such.
    Step(
        "transit",
        "transit_get_route_summary",
        {"agency": "stm", "route": "1"},
        expect_error="terms of use",
    ),
    # Canada Energy Regulator
    Step("cer", "cer_list_datasets", {"query": "pipeline throughput"}, _non_empty("datasets")),
    Step(
        "cer",
        "cer_query_file",
        lambda ctx: {"url": ctx["cer_list_datasets"]["datasets"][0]["files"][0]["url"], "limit": 3},
    ),
    # A year-only end covers the whole year: Keystone has monthly rows for
    # several key points, so 2024 alone gives more than the January rows.
    Step(
        "cer",
        "cer_query_file",
        {
            "url": "https://www.cer-rec.gc.ca/open/energy/throughput-capacity/"
            "keystone-throughput-and-capacity.csv",
            "start": "2024",
            "end": "2024",
            "columns": ["Date"],
            "limit": 1000,
        },
        lambda data: {r["Date"][:7] for r in data["rows"]} >= {"2024-01", "2024-12"},
    ),
    # CIHI
    Step("cihi", "cihi_search_indicators", {"query": "readmission"}, _non_empty("indicators")),
    Step(
        "cihi",
        "cihi_get_indicator",
        lambda ctx: {"indicator": ctx["cihi_search_indicators"]["indicators"][0]["slug"]},
    ),
    Step(
        "cihi",
        "cihi_get_indicator_data",
        lambda ctx: {
            "indicator": ctx["cihi_search_indicators"]["indicators"][0]["slug"],
            "place": "Alberta",
            "limit": 5,
        },
    ),
    # French: the French library is searched and paired with the English
    # one; a French slug works in either language.
    Step(
        "cihi",
        "cihi_search_indicators",
        {"query": "mortalité accident vasculaire", "lang": "fr"},
        lambda data: (
            data["indicators"][0]["english_slug"] == "30-day-stroke-in-hospital-mortality"
            and data["indicators"][0]["name"].startswith("Mortalité")
        ),
    ),
    Step(
        "cihi",
        "cihi_get_indicator",
        lambda ctx: {
            "indicator": ctx["cihi_search_indicators"]["indicators"][0]["slug"],
            "lang": "fr",
        },
        lambda data: (
            data["name"].startswith("Mortalité")
            and (data["data_file_url"] or "").endswith("-fr.xlsx")
        ),
    ),
    Step(
        "cihi",
        "cihi_get_indicator_data",
        lambda ctx: {
            "indicator": ctx["cihi_search_indicators"]["indicators"][0]["slug"],
            "place": "Alberta",
            "limit": 2,
        },
        lambda data: data["slug"] == "30-day-stroke-in-hospital-mortality" and bool(data["rows"]),
    ),
    # Chosen columns only (a row has 33 columns, many blank).
    Step(
        "cihi",
        "cihi_get_indicator_data",
        {
            "indicator": "30-day-stroke-in-hospital-mortality",
            "place": "Alberta",
            "limit": 3,
            "columns": ["Place or organization", "Time frame", "Risk-adjusted rate"],
        },
        lambda data: bool(data["rows"]) and len(data["rows"][0]) == 3,
    ),
    # Competition Bureau merger reviews (tool level; client calls are in
    # smoke_test_competition_bureau.py). "2024-13" was accepted as a bound.
    Step(
        "competition_bureau",
        "competition_bureau_search_mergers",
        {"party": "Rogers Shaw"},
        _non_empty("reviews"),
    ),
    Step(
        "competition_bureau",
        "competition_bureau_search_mergers",
        {"concluded_from": "2024-13", "limit": 1},
        expect_error="real YYYY-MM",
    ),
    Step(
        "cra_charities",
        "cra_charities_search",
        {"query": "food bank", "province": "ON", "limit": 5},
        lambda data: data["total_count"] > 0 and bool(data["charities"][0]["business_number"]),
    ),
    Step(
        "cra_charities",
        "cra_charities_get_charity",
        {"business_number": "119219814"},
        lambda data: data["charity"]["province"] == "NB" and data["fiscal_period_end"] is not None,
    ),
    Step(
        "cra_charities",
        "cra_charities_get_directors",
        {"business_number": "119219814RR0001", "lang": "fr"},
        lambda data: data["total_count"] > 0 and bool(data["directors"][0]["last_name"]),
    ),
    # CRA digital economy platform operators: dates were locale text
    # ("July 1, 2023", "1 juillet 2021") before they became ISO dates.
    Step(
        "cra_digital_economy_registry",
        "cra_digital_economy_registry_search",
        {"query": "Airbnb"},
        lambda data: (
            bool(data["registrants"])
            and all(_iso_date(r["effective_registration_date"]) for r in data["registrants"])
        ),
    ),
    Step(
        "cra_digital_economy_registry",
        "cra_digital_economy_registry_search",
        {"query": "Netflix", "lang": "fr"},
        lambda data: (
            bool(data["registrants"])
            and all(
                _iso_date(r["effective_registration_date"])
                and (
                    r["deregistration_date_text"] is None
                    or _iso_date(r["effective_deregistration_date"])
                )
                for r in data["registrants"]
            )
        ),
    ),
    # DFO tides and water levels
    Step("dfo_iwls", "dfo_iwls_search_stations", {"query": "Halifax"}, _non_empty("stations")),
    Step(
        "dfo_iwls",
        "dfo_iwls_get_station",
        lambda ctx: {"station_code": ctx["dfo_iwls_search_stations"]["stations"][0]["code"]},
    ),
    Step(
        "dfo_iwls",
        "dfo_iwls_get_water_levels",
        lambda ctx: {"station_code": ctx["dfo_iwls_search_stations"]["stations"][0]["code"]},
    ),
    # One whole day by date (start = end used to be refused), and a week of
    # predictions at the hourly default rather than one-minute points.
    Step(
        "dfo_iwls",
        "dfo_iwls_get_water_levels",
        {
            "station_code": "07120",
            "series_code": "wlp",
            "start": _TODAY.isoformat(),
            "end": _TODAY.isoformat(),
        },
        lambda data: len(data["points"]) >= 20,
    ),
    Step(
        "dfo_iwls",
        "dfo_iwls_get_water_levels",
        {
            "station_code": "07120",
            "series_code": "wlp",
            "start": _TODAY.isoformat(),
            "end": (_TODAY + timedelta(days=6)).isoformat(),
        },
        lambda data: data["resolution"] == "SIXTY_MINUTES" and len(data["points"]) <= 7 * 24 + 1,
    ),
    # Electricity (the rest is in smoke_test_electricity.py): the latest Quebec
    # trade hour must carry published exports, not a zero placeholder.
    Step(
        "electricity",
        "electricity_quebec_get_trade",
        {"limit": 3},
        lambda data: len(data["points"]) == 3 and bool(data["points"][-1]["exports_total_mw"]),
    ),
    # CWFIS (the rest is in smoke_test_cwfis.py): an FRP sort keeps detections
    # without FRP (2023 archive rows have none), geometry stays within budget.
    Step(
        "cwfis",
        "cwfis_get_hotspots",
        {
            "agency": "BC",
            "start_date": "2023-08-18",
            "end_date": "2023-08-18",
            "sort_by": "frp",
            "limit": 2,
        },
        lambda data: data["total_matched"] > 1000 and data["returned_count"] == 2,
    ),
    Step("cwfis", "cwfis_get_hotspots", {"agency": "ZZ"}, expect_error="agency"),
    Step(
        "cwfis",
        "cwfis_get_fire_perimeters",
        {"include_geometry": True, "limit": 20},
        lambda data: len(json.dumps(data)) < 600_000,
    ),
    Step(
        "cwfis",
        "cwfis_get_weather_stations",
        {"name": "NO SUCH STATION ZZ"},
        lambda data: not data["stations"] and "layer currently holds" in (data.get("note") or ""),
    ),
    # NFD (the rest is in smoke_test_nfd.py): a one-province group keeps its name.
    Step(
        "nfd",
        "nfd_query_table",
        {"table_id": "3.2.1", "province": "BC", "group_by": ["year"], "limit": 3},
        lambda data: bool(data["rows"]) and all(r["iso"] == "BC" for r in data["rows"]),
    ),
    # Alberta wildfire (the rest is in smoke_test_ab_wildfire.py): every
    # timestamp is UTC, the status date included.
    Step(
        "ab_wildfire",
        "ab_wildfire_get_fires",
        {"limit": 3},
        lambda data: (
            bool(data["fires"])
            and all(
                f["status_changed"] is None or f["status_changed"].endswith(("Z", "+00:00"))
                for f in data["fires"]
            )
        ),
    ),
    # ECCC GeoMet (the rest is in smoke_test_eccc.py): French search text,
    # a local datetime check, and a byte budget on heavy swob rows.
    Step(
        "eccc",
        "eccc_search_collections",
        {"query": "alerte", "lang": "fr"},
        lambda data: any(c["id"] == "weather-alerts" for c in data["collections"]),
    ),
    Step(
        "eccc",
        "eccc_query_items",
        {"collection_id": "hydrometric-realtime", "datetime_filter": "notadate"},
        expect_error="RFC 3339",
    ),
    Step(
        "eccc",
        "eccc_query_items",
        {"collection_id": "swob-realtime", "limit": 1000},
        lambda data: len(json.dumps(data)) < 1_500_000 and bool(data["items"]),
    ),
    # IRCC Express Entry (the rest is in smoke_test_ircc.py): French text is
    # decoded right, through the tool, and a non-numeric draw is refused.
    Step(
        "ircc",
        "ircc_get_latest_express_entry_round",
        {"lang": "fr"},
        lambda data: (
            "Ã" not in json.dumps(data, ensure_ascii=False)
            # Any accent: a Provincial Nominee round has no "é" (2026-11-23), but its
            # eligibility cutoff reads "31 juillet 2026 à 3:50:44 UTC".
            and any(ch in json.dumps(data["round"], ensure_ascii=False) for ch in "éèàçÉ")
        ),
    ),
    Step(
        "ircc", "ircc_get_express_entry_round", {"draw_number": "abc"}, expect_error="draw_number"
    ),
    # CMHC HMIP (the rest is in smoke_test_cmhc.py): an unknown province id is
    # refused instead of answered with the national categories.
    Step(
        "cmhc",
        "cmhc_list_categories",
        {"geography_type": "Province", "geography_id": "999"},
        expect_error="No province with id",
    ),
    # Earthquakes Canada
    Step("earthquakes", "earthquakes_search", {"min_magnitude": 2}, _non_empty("earthquakes")),
    Step(
        "earthquakes",
        "earthquakes_search",
        lambda ctx: {"event_id": ctx["earthquakes_search"]["earthquakes"][0]["lookup_id"]},
        lambda data: data["returned_count"] == 1,
    ),
    # Five years at limit 2: only limit + 1 rows travel (it was all 34,973).
    Step(
        "earthquakes",
        "earthquakes_search",
        {"start": "2021-01-01", "end": "2025-12-31", "limit": 2},
        lambda data: data["returned_count"] == 2 and data["has_more"],
    ),
    # Elections Canada financial returns
    Step(
        "elections_financial_returns",
        "elections_financial_returns_list_elections",
        {},
        _non_empty("elections"),
    ),
    Step(
        "elections_financial_returns",
        "elections_financial_returns_search_candidates",
        lambda ctx: {
            "election_id": ctx["elections_financial_returns_list_elections"]["elections"][0]["id"],
            "last_name": "Smith",
        },
    ),
    Step(
        "elections_financial_returns",
        "elections_financial_returns_get_financial_return_part",
        lambda ctx: {
            "candidate_client_id": ctx["elections_financial_returns_search_candidates"][
                "candidates"
            ][0]["client_id"],
            "part": "1",
            "election_id": ctx["elections_financial_returns_list_elections"]["elections"][0]["id"],
        },
    ),
    # Paging past the first 300 of an unfiltered general-election search.
    Step(
        "elections_financial_returns",
        "elections_financial_returns_search_candidates",
        {"election_id": "62", "offset": 300, "limit": 50},
        lambda data: data["returned_count"] == 50 and data["has_more"],
    ),
    # Accented names decode (they came back as U+FFFD before 2026-10-03).
    Step(
        "elections_financial_returns",
        "elections_financial_returns_get_financial_return_part",
        {"candidate_client_id": "56572", "part": "3A", "election_id": "62"},
        lambda data: (
            "�" not in json.dumps(data, ensure_ascii=False)
            and "é" in json.dumps(data["sections"], ensure_ascii=False)
        ),
    ),
    Step(
        "elections_financial_returns",
        "elections_financial_returns_get_financial_return_part",
        {"candidate_client_id": "56572", "part": "1", "election_id": "62", "lang": "fr"},
        lambda data: bool(data["export_header"]) and bool(data["sections"]),
    ),
    # A candidate under an election they did not run in, and an unknown election.
    Step(
        "elections_financial_returns",
        "elections_financial_returns_get_financial_return_part",
        {"candidate_client_id": "56572", "part": "1", "election_id": "53"},
        expect_error="did not run",
    ),
    Step(
        "elections_financial_returns",
        "elections_financial_returns_search_candidates",
        {"election_id": "9999"},
        expect_error="no election",
    ),
    # Elections Canada official results (through the tools, not only the client)
    Step("elections_results", "elections_results_list_elections", {}, _non_empty("elections")),
    Step(
        "elections_results",
        "elections_results_get_table",
        {"election": 45, "table": "candidates", "province": "Alberta", "limit": 5},
        _non_empty("rows"),
    ),
    Step(
        "elections_results",
        "elections_results_get_historical",
        {"election": 40, "province": "Alberta", "limit": 5},
        _non_empty("ridings"),
    ),
    Step(
        "elections_results",
        "elections_results_get_historical_candidates",
        {"election": 30, "province": "Alberta", "winners_only": True, "limit": 5},
        _non_empty("candidates"),
    ),
    # Provincial election results (through the tools)
    Step(
        "elections_provincial",
        "elections_provincial_list_elections",
        {},
        _non_empty("elections"),
    ),
    Step(
        "elections_provincial",
        "elections_provincial_get_seats",
        {"province": "ab", "election": "2023"},
        _non_empty("parties"),
    ),
    Step(
        "elections_provincial",
        "elections_provincial_get_results",
        {"province": "qc", "election": "2022", "district": "gaspe", "winners_only": True},
        _non_empty("rows"),
    ),
    Step(
        "elections_provincial",
        "elections_provincial_get_voting_areas",
        {"district": "Fort Rouge", "election": "2023", "limit": 5},
        _non_empty("rows"),
    ),
    # Canada Gazette
    Step("gazette", "gazette_list_issues", {"limit": 2}, _non_empty("issues")),
    # Part II's feed leads with non-issue items (the Consolidated Index); the
    # default must open a real issue, never the site's not-found page.
    Step(
        "gazette",
        "gazette_get_issue",
        {"part": 2},
        lambda data: (
            bool(data["notices"])
            and not any("404" in (n.get("section") or "") for n in data["notices"])
        ),
    ),
    Step(
        "gazette",
        "gazette_get_issue",
        {"part": 1, "issue_date": "2026-09-24"},
        expect_error="nothing published",
    ),
    Step(
        "gazette",
        "gazette_get_notice",
        {"url": "https://gazette.gc.ca/rp-pr/p1/2026/2026-10-03/html/zzz-eng.html"},
        expect_error="nothing published",
    ),
    Step("gazette", "gazette_get_issue", {"part": 1}),
    Step(
        "gazette",
        "gazette_get_notice",
        lambda ctx: {"url": _first_notice_url(ctx["gazette_get_issue"])},
    ),
    # US Federal Register: metadata, abstracts and links only.
    Step(
        "us_register",
        "us_register_search",
        {
            "query": '"products of Canada" duties',
            "document_type": "presidential_document",
            "limit": 5,
        },
        lambda data: (
            data["total_matches"] >= 23
            and data["truncated"]
            and len(data["documents"]) == 5
            and data["documents"][0]["pdf_url"].startswith("https://www.govinfo.gov/")
        ),
    ),
    Step(
        "us_register",
        "us_register_search",
        {
            "query": "softwood lumber Canada",
            "agency": "ITA",
            "published_from": "2025-01-01",
            "published_to": "2025-12-31",
            "lang": "fr",
        },
        lambda data: (
            bool(data["documents"])
            and all(d["publication_date"].startswith("2025") for d in data["documents"])
            and any("droits de douane" in note for note in data["notes"])
        ),
    ),
    Step("us_register", "us_register_search", {"agency": "nope"}, expect_error="not a Federal"),
    Step(
        "us_register",
        "us_register_get_document",
        {"document_number": "2025-02406"},
        lambda data: (
            data["document"]["presidential_number"] == "14193"
            and "Amended by: EO 14226" in data["document"]["amendment_notes"]
        ),
    ),
    Step(
        "us_register",
        "us_register_get_document",
        {"document_number": "2025-99999"},
        expect_error="no document",
    ),
    # FCAC (tool level; client calls are in smoke_test_fcac.py). A card whose
    # minimum income is "Non requis" must say 0, not null.
    Step(
        "fcac",
        "fcac_search_credit_cards",
        {"province": "QC", "query": "Flexi", "lang": "fr"},
        _non_empty("cards"),
    ),
    Step(
        "fcac",
        "fcac_get_credit_card",
        lambda ctx: {
            "product_id": ctx["fcac_search_credit_cards"]["cards"][0]["product_id"],
            "province": "QC",
            "lang": "fr",
        },
        _not_required_is_zero,
    ),
    # GC InfoBase: the listing link must reproduce (?id=), amounts must be
    # numbers, and an English file asked for in French keeps its own name.
    Step(
        "gc_infobase",
        "gc_infobase_list_files",
        {"query": "transfer"},
        lambda data: bool(data["files"]) and "package_show?id=" in data["provenance"]["url"],
    ),
    Step(
        "gc_infobase",
        "gc_infobase_query",
        lambda ctx: {
            "resource_id": ctx["gc_infobase_list_files"]["files"][0]["resource_id"],
            "limit": 3,
        },
        lambda data: (
            bool(data["numeric_columns"])
            and all(
                isinstance(row[c], int | float) or row[c] is None
                for row in data["rows"]
                for c in data["numeric_columns"]
            )
        ),
    ),
    Step(
        "gc_infobase",
        "gc_infobase_query",
        lambda ctx: {
            "resource_id": next(
                f["resource_id"]
                for f in ctx["gc_infobase_list_files"]["files"]
                if f["languages"] == ["en"]
            ),
            "lang": "fr",
            "limit": 1,
        },
        lambda data: (
            not data["name"].startswith("Comptes")
            and "qu'en anglais" in (data["provenance"]["limits"] or "")
        ),
    ),
    # LEI data (GLEIF): Loblaw's federal registry number is 012676-4, its only direct child
    # Loblaws Inc.; the last code differs from Loblaw's in one digit and has no record.
    Step(
        "gleif",
        "gleif_search_entities",
        {"name": "Loblaw"},
        lambda data: any(
            e["lei"] == "5493008LN3O1DIDTSH67" and e["federal_corporation_id"] == "126764"
            for e in data["entities"]
        ),
    ),
    Step(
        "gleif",
        "gleif_search_entities",
        {"registration_number": "126764", "lang": "fr"},
        lambda data: any(e["registry_number"] == "012676-4" for e in data["entities"]),
    ),
    Step(
        "gleif",
        "gleif_get_entity",
        {"lei": "549300GEHU6LUSPS7Q65", "lang": "fr"},
        lambda data: data["successor_leis"] == ["549300FAHC3L1QKNT280"],
    ),
    Step(
        "gleif",
        "gleif_get_ownership",
        {"lei": "54930032N1W8C6JJON07"},
        lambda data: (
            [p["level"] for p in data["parents"]] == ["direct", "ultimate"]
            and all(p["entity"]["lei"] == "5493008LN3O1DIDTSH67" for p in data["parents"])
        ),
    ),
    Step(
        "gleif",
        "gleif_get_ownership",
        {"lei": "5493008LN3O1DIDTSH67", "lang": "fr"},
        lambda data: all(p["exception_code"] and p["exception_meaning"] for p in data["parents"]),
    ),
    Step(
        "gleif",
        "gleif_get_ownership",
        {"lei": "ES7IP3U3RHIGC71XBU11", "direction": "children", "limit": 5},
        lambda data: len(data["children"]) == 5 and data["children_total"] > 5,
    ),
    Step(
        "gleif",
        "gleif_get_entity",
        {"lei": "5493008LN3O1DIDTSH68"},
        expect_error="no record",
    ),
    # ISED, tool level (client calls are in the smoke_test_ised_*.py scripts).
    Step(
        "ised",
        "ised_ip_horizons_list_files",
        {"ip_type": "patent", "table": "main"},
        lambda data: (
            data["provenance"]["as_of"] is not None
            and "quarterly" not in (data["provenance"]["freshness"] or "")
        ),
    ),
    # French titles are stored unaccented; this matched 0 before.
    Step(
        "ised",
        "ised_ip_horizons_search_patents",
        {"title": "pile à combustible", "limit": 1},
        lambda data: data["total_matched"] > 0 and data["provenance"]["as_of"] is not None,
    ),
    # Nice classes and statuses go in their own list fields; through the text
    # field they matched the whole register (2,188,587).
    Step(
        "ised",
        "ised_cipo_search_trademarks",
        {"search_field": "nice_classification", "criteria": "45", "max_return": 3},
        lambda data: (
            0 < data["total_matched"] < 1_000_000
            and all(45 in r["nice_classes"] for r in data["records"])
        ),
    ),
    Step(
        "ised",
        "ised_cipo_search_trademarks",
        {"search_field": "cipo_status", "criteria": "Registered", "max_return": 3},
        lambda data: (
            0 < data["total_matched"] < 2_000_000
            and all(r["status_description"] == "REGISTERED" for r in data["records"])
        ),
    ),
    Step(
        "ised",
        "ised_cipo_search_trademarks",
        {"search_field": "nice_classification", "criteria": "abc"},
        expect_error="Nice class numbers",
    ),
    Step(
        "ised",
        "ised_cipo_search_trademarks",
        {"search_field": "application_number", "criteria": "abc"},
        expect_error="digits only",
    ),
    Step(
        "ised",
        "ised_spectrum_query_licences",
        {"where": "PROV='AB' AND SERVICE='CELL'", "limit": 2},
        lambda data: (
            bool(data["rows"])
            and all(_iso_date(r["LAST_UPLOAD_DATE"]) for r in data["rows"])
            and data["provenance"]["as_of"] is not None
        ),
    ),
    Step(
        "ised",
        "ised_corporations_get_corporation",
        {"id_or_business_number": "4240880", "lang": "fr"},
        lambda data: data["provenance"]["url"].endswith("?lang=fra") and data["status"] == "Actif",
    ),
    # House of Commons open data (through the tools)
    Step("ourcommons", "ourcommons_list_members", {"province": "Alberta"}, _non_empty("members")),
    Step(
        "ourcommons",
        "ourcommons_get_member_roles",
        lambda ctx: {"person_id": ctx["ourcommons_list_members"]["members"][0]["person_id"]},
        _non_empty("seats"),
    ),
    Step("ourcommons", "ourcommons_get_party_standings", {}, _non_empty("by_party")),
    Step("ourcommons", "ourcommons_get_ministry", {"lang": "fr"}, _non_empty("ministers")),
    # NRCan retail fuel prices by city. Live 2026-11-24: 71 cities and Canada; daily prices
    # are the last 43 business days; auto propane asked monthly is served weekly.
    Step(
        "nrcan_fuel_prices",
        "nrcan_fuel_prices_list_locations",
        {},
        lambda data: len(data["locations"]) >= 70 and data["locations"][0]["name"] == "Canada",
    ),
    Step(
        "nrcan_fuel_prices",
        "nrcan_fuel_prices_get_prices",
        {"product": "regular", "locations": ["Canada", "Calgary"], "frequency": "daily"},
        lambda data: (
            data["frequency"] == "daily"
            and data["locations"] == ["Canada", "Calgary"]
            and 70 <= len(data["rows"]) <= 100
            and all(r["price"] and 50 < r["price"] < 300 for r in data["rows"])
        ),
    ),
    Step(
        "nrcan_fuel_prices",
        "nrcan_fuel_prices_get_prices",
        {"product": "diesel", "locations": ["66", "Edmonton"], "year": 2025},
        lambda data: (
            data["frequency"] == "weekly"
            and len(data["rows"]) == 104
            and data["rows"][-1]["period"] == "2025-12-30"
        ),
    ),
    Step(
        "nrcan_fuel_prices",
        "nrcan_fuel_prices_get_prices",
        {"product": "propane", "locations": ["Toronto"], "frequency": "monthly", "year": 2024},
        lambda data: data["frequency"] == "weekly" and "not monthly" in (data["note"] or ""),
    ),
    Step(
        "nrcan_fuel_prices",
        "nrcan_fuel_prices_get_prices",
        {"product": "super", "locations": ["Montréal"], "latest_n": 1, "lang": "fr"},
        lambda data: data["product_name"] == "Essence super" and len(data["rows"]) == 1,
    ),
    Step(
        "nrcan_fuel_prices",
        "nrcan_fuel_prices_get_prices",
        {"product": "kerosene", "locations": ["Canada"]},
        expect_error="unknown product",
    ),
    # NRCan energy use
    Step("nrcan_energy_use", "nrcan_energy_use_list_products", {}, _non_empty("surveys")),
    Step(
        "nrcan_energy_use",
        "nrcan_energy_use_list_tables",
        lambda ctx: {"product": ctx["nrcan_energy_use_list_products"]["surveys"][0]["product"]},
    ),
    Step(
        "nrcan_energy_use",
        "nrcan_energy_use_get_table",
        lambda ctx: {"table_key": _first_table_key(ctx["nrcan_energy_use_list_tables"])},
    ),
    # The Comprehensive Energy Use Database runs to 2023 (2026-11-07): the
    # Alberta residential menu links year=2023 tables, and table 1's first page
    # ends with a 2023 column.
    Step(
        "nrcan_energy_use",
        "nrcan_energy_use_list_tables",
        {"product": "comprehensive", "sector": "res", "jurisdiction": "ab"},
        lambda data: (
            all("year=" in t["table_key"] for t in data["tables"])
            and max(int(t["table_key"].split("year=")[1].split("&")[0]) for t in data["tables"])
            >= 2023
        ),
    ),
    Step(
        "nrcan_energy_use",
        "nrcan_energy_use_get_table",
        {"table_key": "type=CP&sector=res&juris=ab&year=2023&rn=1&page=0"},
        lambda data: "2023" in data["header_rows"][0] and bool(data["rows"]),
    ),
    # NRCan geocoding and place names
    Step("nrcan_geo", "nrcan_geo_locate", {"query": "Ottawa"}, _non_empty("locations")),
    Step("nrcan_geo", "nrcan_geo_search_names", {"query": "Lake Louise", "province": "AB"}),
    # A float radius was a 404 upstream until 2026-10-03.
    Step(
        "nrcan_geo",
        "nrcan_geo_search_names",
        {"latitude": 51.05, "longitude": -114.07, "radius_km": 5.0, "limit": 3},
        _non_empty("names"),
    ),
    # Senate of Canada votes
    Step("senate", "senate_list_votes", {"limit": 3}, _non_empty("votes")),
    Step(
        "senate",
        "senate_get_vote",
        lambda ctx: {
            "vote_id": ctx["senate_list_votes"]["votes"][0]["vote_id"],
            "session": ctx["senate_list_votes"]["session"],
        },
        _non_empty("ballots"),
    ),
    Step("senate", "senate_list_votes", {"session": "44-1", "bill": "C-69", "lang": "fr"}),
    # The French list says "Abstention" in the singular; every vote has a count.
    Step(
        "senate",
        "senate_list_votes",
        {"lang": "fr", "limit": 5, "keyword": "troisieme"},
        lambda data: (
            bool(data["votes"]) and all(v["abstentions"] is not None for v in data["votes"])
        ),
    ),
    Step("senate", "senate_list_votes", {"session": "41-2"}, expect_error="42-1"),
    Step(
        "senate",
        "senate_get_vote",
        lambda ctx: {"vote_id": ctx["senate_list_votes"]["votes"][0]["vote_id"], "session": "44-1"},
        expect_error="not in session",
    ),
    # Open North Represent (elected officials and districts). Calls are paced to
    # 1 a second, so keep the postal codes and points to a spread across provinces.
    Step(
        "represent",
        "represent_lookup_postcode",
        {"postcode": "T5J0N3"},
        lambda d: bool(d["representatives"]) and bool(d["boundary_sets"]),
    ),
    Step(
        "represent",
        "represent_lookup_postcode",
        {"postcode": "H3B 4W8", "lang": "fr"},
        _non_empty("boundaries"),
    ),
    # The current federal set brings the MP back; the unsuffixed slug is the
    # 2013 order, returns no representative and must say so (and call the set
    # superseded rather than stale).
    Step(
        "represent",
        "represent_lookup_postcode",
        {
            "postcode": "K2J6B6",
            "sets": "federal-electoral-districts-2023-representation-order",
            "include_set_details": False,
        },
        lambda d: [r["level"] for r in d["representatives"]] == ["federal"],
    ),
    Step(
        "represent",
        "represent_lookup_postcode",
        {"postcode": "K2J6B6", "sets": "federal-electoral-districts"},
        lambda d: (
            not d["representatives"]
            and any("Drop sets" in n for n in d["notes"])
            and any("Superseded" in n for n in d["notes"])
            and not any("more than 5 years" in n for n in d["notes"])
        ),
    ),
    # "NDP" must reach provincial parties named "... New Democratic Party".
    Step(
        "represent",
        "represent_search_representatives",
        {"party": "NDP", "level": "provincial", "limit": 5, "lang": "fr"},
        lambda d: d["total_count"] > 20 and any("NPD" in n or "NDP" in n for n in d["notes"]),
    ),
    Step(
        "represent",
        "represent_lookup_point",
        {"latitude": 45.524, "longitude": -73.596},
        lambda d: any(r["level"] == "federal" for r in d["representatives"]),
    ),
    Step(
        "represent",
        "represent_search_representatives",
        {"name": "Bendayan", "limit": 5},
        _non_empty("representatives"),
    ),
    Step(
        "represent",
        "represent_search_representatives",
        {"level": "provincial", "office": "MLA", "limit": 5},
        _non_empty("representatives"),
    ),
    Step(
        "represent",
        "represent_list_boundary_sets",
        {"domain": "Canada", "limit": 3},
        lambda d: all(s["licence_url"] for s in d["sets"]) and bool(d["sets"]),
    ),
    Step(
        "represent",
        "represent_list_representative_sets",
        {"level": "federal"},
        _non_empty("sets"),
    ),
    # House of Commons open data, through the tool layer (scripts/
    # smoke_test_ourcommons.py calls the client). Filters typed in English
    # must match the French feed.
    Step(
        "ourcommons",
        "ourcommons_list_members",
        {"party": "NDP", "province": "British Columbia", "lang": "fr"},
        lambda d: d["total_members"] >= 1 and {m["party"] for m in d["members"]} == {"NPD"},
    ),
    Step(
        "ourcommons",
        "ourcommons_list_members",
        {"province": "Alberta", "party": "Conservative", "limit": 5},
        lambda d: d["total_members"] >= 1 and d["members"][0]["person_id"] > 0,
    ),
    Step(
        "ourcommons",
        "ourcommons_get_member_roles",
        lambda ctx: {
            "person_id": ctx["ourcommons_list_members"]["members"][0]["person_id"],
            "lang": "fr",
        },
        _non_empty("seats"),
    ),
    Step(
        "ourcommons",
        "ourcommons_get_party_standings",
        {"lang": "fr"},
        lambda d: d["total_seats"] >= 300 and any(p["party"] == "NPD" for p in d["by_party"]),
    ),
    Step("ourcommons", "ourcommons_get_ministry", {}, _non_empty("ministers")),
    # Provincial election results, through the tool layer (scripts/
    # smoke_test_elections_provincial.py calls the client). An upper-case
    # province code must work; Alberta is skipped here because its cold load
    # takes about 20 s at the source's pace.
    Step(
        "elections_provincial",
        "elections_provincial_list_elections",
        {"province": "SK", "lang": "fr"},
        lambda d: (
            bool(d["elections"])
            and d["provenance"]["url"].startswith("https://www.elections.sk.ca/")
        ),
    ),
    Step(
        "elections_provincial",
        "elections_provincial_get_results",
        {"province": "QC", "election": "2022", "winners_only": True, "limit": 3},
        lambda d: d["province"] == "qc" and d["total_rows"] == 125,
    ),
    Step(
        "elections_provincial",
        "elections_provincial_get_seats",
        {"province": "Qc", "election": "2022"},
        lambda d: sum(p["seats"] for p in d["parties"]) == 125,
    ),
    # The 2026 file writes party codes without dots ("PLQ/QLP"), and "PLQ" must find them.
    Step(
        "elections_provincial",
        "elections_provincial_get_results",
        {"province": "qc", "election": "2026", "party": "PLQ", "winners_only": True, "lang": "fr"},
        lambda d: d["total_rows"] == 39,
    ),
    Step(
        "elections_provincial",
        "elections_provincial_get_seats",
        {"province": "bc", "election": "2024"},
        lambda d: (
            "Unknown" not in [p["party"] for p in d["parties"]]
            and sum(p["seats"] for p in d["parties"]) == 93
        ),
    ),
    Step(
        "elections_provincial",
        "elections_provincial_get_results",
        {"province": "on"},
        expect_error="Ontario",
    ),
    # Federal election results, through the tool layer (scripts/
    # smoke_test_elections_results.py calls the client functions).
    Step(
        "elections_results",
        "elections_results_list_elections",
        {"lang": "fr"},
        lambda d: all(e["page"].endswith("lang=f") for e in d["elections"]),
    ),
    Step(
        "elections_results",
        "elections_results_get_table",
        {"election": 45, "table": "candidates", "district": "Nepean", "winners_only": True},
        _non_empty("rows"),
    ),
    Step(
        "elections_results",
        "elections_results_get_historical",
        {"election": 36, "province": "Alberta", "limit": 3},
        _non_empty("ridings"),
    ),
    Step(
        "elections_results",
        "elections_results_get_historical_candidates",
        {"election": 36, "year": 1997, "riding": "Calgary", "winners_only": True, "limit": 3},
        _non_empty("candidates"),
    ),
    Step(
        "elections_results",
        "elections_results_get_historical_candidates",
        {"election": 36, "year": 2000},
        expect_error="held in 1997",
    ),
    Step(
        "elections_results",
        "elections_results_get_historical_candidates",
        {"election_type": "bogus"},
        expect_error="election_type",
    ),
    # Answer check: a clean figure gives no problem (the CPI is never revised, and
    # the question names its year, so no newer period is reported); a table
    # published for Canada only, asked about Alberta, gives the not-published route.
    Step(
        "answer_check",
        "check_answer",
        {
            "question": "What was Canada's CPI in January 2020?",
            "figures": [
                {"vector_id": 41690973, "value": 136.8, "unit": "index", "period": "2020-01"}
            ],
        },
        lambda data: data["problems"] == [] and data["checked"] == 1,
        source_down=_not_reread,
    ),
    Step(
        "answer_check",
        "check_answer",
        {
            "question": "What is the poverty rate of persons with disabilities in Alberta?",
            "figures": [
                {"product_id": "11-10-0090", "coordinate": "1.1.1.1.4.2", "period": "2024"}
            ],
        },
        lambda data: [p["check"] for p in data["problems"]] == ["not_published"],
        # Seen on Azure 2026-11-24 near midnight Eastern: WDS timed out, so the
        # figure was not re-read and no problem could be found.
        source_down=_not_reread,
    ),
    # Bug-report drafts: no upstream; checks the live server fills in the bug form,
    # removes an email address and keeps the link within the length GitHub accepts.
    Step(
        "feedback",
        "feedback_draft_issue",
        {
            "tool": "wds_get_data_from_vectors",
            "symptom": "smoke test, not a real report",
            "what_came_back": "nothing wrong; written by smoke_test_modules.py (me@example.com)",
        },
        lambda data: (
            data["title"].startswith("wds_get_data_from_vectors: ")
            and data["removed"] == ["an email address"]
            and data["issue_url"].startswith(
                "https://github.com/dsanchezp18/maplestats-mcp/issues/new?template=bug_report.yml"
            )
        ),
    ),
    # Server documentation: no upstream, but the call runs through the live
    # server's resource providers (lazy module loading included).
    Step(
        "docs",
        "docs_list_resources",
        {},
        lambda data: data["total_count"] > 5,
    ),
    Step(
        "docs",
        "docs_read_resource",
        {"uri": "docs://cmhc/rms-methodology"},
        lambda data: "4 or more responding entities" in data["text"],
    ),
    Step(
        "docs",
        "docs_find_data_documentation",
        {"tool": "toronto_get_neighbourhood_profile"},
        lambda data: (
            data["module"] == "toronto"
            and any(r["tool"] == "statcan_concepts_search" for r in data["routes"])
            and any(r["arguments"] == {"portal": "toronto"} for r in data["routes"])
        ),
    ),
    # Household inflation. The published CPI is never revised, so November 2026 stays in
    # the 60-month trend with these figures until November 2031.
    Step(
        "cpi",
        "cpi_personal_index",
        {"household": "all", "trend_months": 60},
        lambda data: (
            len(data["categories"]) == 20
            and abs(data["estimate_percent"] - data["official_percent"]) < 1
            and any(
                t["period"] == "2026-11" and abs(t["official_percent"] - 2.358) < 0.001
                for t in data["trend"]
            )
        ),
    ),
    Step(
        "cpi",
        "cpi_personal_index",
        {
            "spending": [
                {"category": "rent", "amount": 1500},
                {"category": "groceries", "amount": 600},
            ]
        },
        lambda data: len(data["categories"]) == 2 and len(data["not_entered"]) == 18,
    ),
    # Calculations across series. Hand-checked on 2026-11-07 against WDS and
    # Valet directly: Alberta employment 2,608.5 over Canada's 21,009.9 thousand
    # (14-10-0287, 2025-09) is 12.4156 %; the CPI's annual averages (v41690973,
    # never revised) 126.5667 in 2015 and 164.1833 in 2025 grow 2.6363 % a year;
    # the policy rate (V39079) was cut five times in 2024.
    Step(
        "calc",
        "calc_ratio",
        {
            "numerator": {"product_id": "14-10-0287", "coordinate": "10.3.1.1.1.1"},
            "denominator": {"vector_id": 2062811},
            "start": "2025-09",
            "end": "2025-09",
            "multiplier": 100,
        },
        lambda data: (
            len(data["points"]) == 1
            and abs(
                data["points"][0]["value"]
                - data["points"][0]["numerator"] / data["points"][0]["denominator"] * 100
            )
            < 1e-9
            and 11 < data["points"][0]["value"] < 14
            and data["numerator"]["scale_multiplier"] == 1000
            and data["unit"] == "percent"
        ),
    ),
    Step(
        "calc",
        "calc_ratio",
        {"numerator": {"vector_id": 41690973}, "denominator": {"vector_id": 62305783}},
        expect_error="do not share a frequency",
    ),
    Step(
        "calc",
        "calc_rank",
        {
            "product_id": "14-10-0287",
            "coordinate": "*.7.1.1.1.1",
            "period": "2025-09",
        },
        lambda data: (
            len(data["entries"]) == 10
            and data["total"]["label"] == "Canada"
            and data["total"]["rank"] is None
            and data["entries"][0]["rank"] == 1
            and data["entries"][0]["value"] == max(e["value"] for e in data["entries"])
            and data["unit"] == "Percent"
        ),
    ),
    Step(
        "calc",
        "calc_rank",
        {"series": [{"vector_id": 2062815}, {"vector_id": 2062811}]},
        expect_error="not in one unit",
    ),
    Step(
        "calc",
        "calc_cagr",
        {
            "series": {"vector_id": 41690973},
            "start": "2015",
            "end": "2025",
            "frequency": "annual",
        },
        lambda data: abs(data["cagr_percent"] - 2.6363) < 0.001 and data["years"] == 10,
    ),
    Step(
        "calc",
        "calc_cagr",
        {"series": {"vector_id": 2062815}, "start": "2015-01", "end": "2025-01"},
        expect_error="compound growth of a rate",
    ),
    Step(
        "calc",
        "calc_summary",
        {
            "series": [{"vector_id": 41690973}],
            "start": "2024",
            "end": "2025",
            "frequency": "annual",
        },
        lambda data: data["summaries"][0]["periods"] == 2,
    ),
    Step(
        "calc",
        "calc_count_changes",
        {"series": {"boc_series": "V39079"}, "start": "2024", "end": "2024", "lang": "fr"},
        lambda data: (
            data["changes"] == 5
            and data["decreases"] == 5
            and data["change_unit"] == "points de pourcentage"
        ),
    ),
    # The CPI deflated by itself is flat at its base average, and is warned about: an index.
    Step(
        "calc",
        "calc_deflate",
        {"series": [{"vector_id": 41690973}], "base": "2020", "start": "2024", "end": "2024"},
        lambda data: (
            len(data["warnings"]) == 1
            and len(data["deflated"][0]["points"]) == 12
            and all(
                abs(p["real_value"] - data["base_index"]) < 1e-9
                for p in data["deflated"][0]["points"]
            )
        ),
    ),
    # Query planner (no network; checks registration through the server)
    Step(
        "planner",
        "plan_query",
        {"question": "How have rents and mortgage rates changed in Calgary?"},
        _non_empty("topics"),
    ),
    # Data search over every catalogue; a source down is listed, never fatal.
    Step(
        "data_search",
        "data_search",
        {"query": "building permits Ottawa", "limit": 10},
        lambda data: "arcgis_hub:ottawa" in {hit["source"] for hit in data["results"]},
    ),
    # StatCan SDMX. 14100063's structure document is empty upstream (HTTP 200,
    # zero bytes), so its steps also prove the WDS fallback; the data steps
    # prove the newest observations come back by default.
    Step(
        "statcan/sdmx",
        "sdmx_get_structure",
        {"product_id": 14100063},
        lambda data: len(data["dimensions"]) == 6,
    ),
    Step(
        "statcan/sdmx",
        "sdmx_get_structure",
        {"product_id": 98100002, "dimension_position": 1, "limit": 5},
        lambda data: (
            len(data["dimensions"][0]["codes"]) == 5
            and "paged" in (data["provenance"]["limits"] or "")
        ),
    ),
    Step(
        "statcan/sdmx",
        "sdmx_get_key_for_dimension",
        {"product_id": 14100063, "dimension_position": 4},
        _non_empty("or_key"),
    ),
    Step(
        "statcan/sdmx",
        "sdmx_get_data",
        {"product_id": 18100004, "key": "2.2"},
        # The brief result writes the default 24 observations as CSV text
        # (six or more rows), whose last line starts with the newest period.
        lambda data: data["series"][0]["observations"]["csv"].strip().splitlines()[-1] >= "2026",
        brief=True,
    ),
    # Mortgage interest cost (85) is published for Canada (2) only: Ontario
    # (14) must be named as missing, and Toronto (16) alone is a NotFound that
    # says where the product is published (live 2026-11-09).
    Step(
        "statcan/sdmx",
        "sdmx_get_data",
        {"product_id": 18100004, "key": "2+14.85", "last_n_observations": 1},
        lambda data: "14 (Ontario)" in (data["provenance"]["limits"] or ""),
    ),
    Step(
        "statcan/sdmx",
        "sdmx_get_data",
        {"product_id": 18100004, "key": "16.85", "last_n_observations": 1},
        # SDMX names where the series is published; behind StatCan's captcha (since
        # November 2026) the tool answers from WDS, which refuses the same series in
        # its own words (2026-11-20, locally and on Azure).
        expect_error=(
            "series only for: 2 (Canada)",
            "does not publish a series for this combination",
        ),
    ),
    Step(
        "statcan/sdmx",
        "sdmx_get_vector_data",
        {"vector_id": 41690973, "last_n_observations": 3},
        lambda data: data["row_count"] == 3,
    ),
    # StatCan RDaaS
    Step(
        "statcan/rdaas", "rdaas_search_classifications", {"query": "NAICS"}, _non_empty("results")
    ),
    Step(
        "statcan/rdaas",
        "rdaas_search_classifications",
        {"query": "NAICS", "status": ["RELEASED"], "limit": 3},
        lambda data: all(r["status"] == "RELEASED" for r in data["results"]),
    ),
    Step(
        "statcan/rdaas",
        "rdaas_get_search_filters",
        {"kind": "classification"},
        _non_empty("filters"),
    ),
    Step(
        "statcan/rdaas",
        "rdaas_get_search_filters",
        {"kind": "concordance"},
        _non_empty("filters"),
    ),
    Step(
        "statcan/rdaas",
        "rdaas_get_classification",
        lambda ctx: {"classification_id": ctx["rdaas_search_classifications"]["results"][0]["id"]},
        _non_empty("levels"),
    ),
    # NAICS 2017.3.0 (the current NAICS 2022 has no detailed categories upstream).
    Step(
        "statcan/rdaas",
        "rdaas_get_classification_categories_detailed",
        {"classification_id": "S049Pjk4RIUgw6j2", "limit": 5},
        lambda data: len(data["categories"]) == 5 and data["total_count"] > 5,
    ),
    Step(
        "statcan/rdaas",
        "rdaas_get_classification_exclusions",
        {"classification_id": "P1PiDASifm2o9oHQ"},
        _non_empty("exclusions"),
    ),
    Step(
        "statcan/rdaas",
        "rdaas_get_term_exclusion",
        lambda ctx: {
            "term_exclusion_id": ctx["rdaas_get_classification_exclusions"]["exclusions"][0]["id"]
        },
        _non_empty("term"),
    ),
    # NAICS 2022's index is 8 MB: the paged call must stay small.
    Step(
        "statcan/rdaas",
        "rdaas_get_classification_indexes",
        {"classification_id": "MJRdRiFsfmJAprtT", "query": "bakery", "limit": 5},
        lambda data: 0 < len(data["entries"]) <= 5 and data["total_count"] >= len(data["entries"]),
    ),
    Step(
        "statcan/rdaas",
        "rdaas_get_classification_index_entry",
        lambda ctx: {
            "classification_id": "MJRdRiFsfmJAprtT",
            "index_id": ctx["rdaas_get_classification_indexes"]["entries"][0]["index_id"],
        },
        _non_empty("primary_term"),
    ),
    Step(
        "statcan/rdaas",
        "rdaas_search_concordances",
        {"query": "NAICS", "limit": 3},
        _non_empty("results"),
    ),
    Step(
        "statcan/rdaas",
        "rdaas_get_concordance",
        lambda ctx: {"concordance_id": ctx["rdaas_search_concordances"]["results"][0]["id"]},
        _non_empty("source_id"),
    ),
    Step(
        "statcan/rdaas",
        "rdaas_get_concordance_maps",
        lambda ctx: {"concordance_id": ctx["rdaas_search_concordances"]["results"][0]["id"]},
        _non_empty("maps"),
    ),
    # NOC 2016 V1.3 to NOC 2021 V1.0 (about 97,000 characters whole): one code's rows.
    Step(
        "statcan/rdaas",
        "rdaas_get_concordance_maps",
        {"concordance_id": "IydGI6CpZT3Y7GuA", "code": "21231"},
        _non_empty("maps"),
    ),
    # StatCan PUMFs (range reads inside the ZIPs)
    Step("statcan/pumf", "statcan_pumf_search", {"query": "labour"}, _non_empty("products")),
    Step(
        "statcan/pumf",
        "statcan_pumf_list_files",
        {"catalogue_number": "98M0001X"},
        _non_empty("files"),
    ),
    Step(
        "statcan/pumf",
        "statcan_pumf_list_zip",
        lambda ctx: {"url": ctx["statcan_pumf_list_files"]["files"][0]["url"]},
        _non_empty("codebook_files"),
    ),
    Step(
        "statcan/pumf",
        "statcan_pumf_get_codebook",
        lambda ctx: {"url": ctx["statcan_pumf_list_files"]["files"][0]["url"], "query": "tenure"},
        _non_empty("weight_variables"),
    ),
    Step(
        "statcan/pumf",
        "statcan_pumf_tabulate",
        {
            "url": "https://www150.statcan.gc.ca/n1/pub/89m0025x/2022001/2024.zip",
            "rows": ["GENDER"],
        },
        lambda data: (
            data["weight"] == "WTPM"
            and {
                c["groups"][0]["code"]: (
                    c["unweighted_n"],
                    round(c["estimate"], 2),
                    round(c["standard_error"], 2),
                )
                for c in data["cells"]
            }
            == {"1": (2657, 3185183.84, 49671.54), "2": (4340, 4440731.39, 50480.80)}
        ),
    ),
    # LFS: no bootstrap weights shipped; the guide's Poisson bootstrap gives SEs.
    Step(
        "statcan/pumf",
        "statcan_pumf_tabulate",
        {
            "url": "https://www150.statcan.gc.ca/n1/pub/71m0001x/2021001/hist/2024-CSV.zip",
            "data_file": "pub0124.csv",
            "rows": ["PROV"],
            "filters": {"LFSSTAT": ["3"]},
        },
        lambda data: (
            len(data["cells"]) == 10
            and all(c["standard_error"] and c["quality"] for c in data["cells"])
        ),
    ),
    # Published average hourly wage, March 2017 (14-10-0063, unadjusted): $26.81.
    Step(
        "statcan/pumf",
        "statcan_pumf_tabulate",
        {
            "url": "https://www150.statcan.gc.ca/n1/pub/71m0001x/2021001/hist/2017-CSV.zip",
            "data_file": "pub0317.csv",
            "rows": [],
            "statistic": "mean",
            "value_variable": "HRLYEARN",
        },
        lambda data: round(data["cells"][0]["estimate"], 2) == 26.81,
    ),
    # Median hourly wage, March 2017 (14-10-0063): $23.00; annual 2025 (14-10-0064): $30.77.
    Step(
        "statcan/pumf",
        "statcan_pumf_tabulate",
        {
            "url": "https://www150.statcan.gc.ca/n1/pub/71m0001x/2021001/hist/2017-CSV.zip",
            "data_file": "pub0317.csv",
            "rows": [],
            "statistic": "median",
            "value_variable": "HRLYEARN",
        },
        lambda data: data["cells"][0]["estimate"] == 23.0,
    ),
    Step(
        "statcan/pumf",
        "statcan_pumf_tabulate",
        {
            "url": "https://www150.statcan.gc.ca/n1/pub/71m0001x/2021001/hist/2025-CSV.zip",
            "data_file": "all",
            "rows": [],
            "statistic": "median",
            "value_variable": "HRLYEARN",
        },
        lambda data: data["cells"][0]["estimate"] == 30.77,
    ),
    # A public Borealis CSV ZIP with no codebook of its own (CIS 2015).
    Step(
        "statcan/pumf",
        "statcan_pumf_tabulate",
        {
            "url": "https://borealisdata.ca/api/access/datafile/1024232",
            "rows": ["HLEV2G"],
            "statistic": "median",
            "value_variable": "WGSAL",
        },
        lambda data: (
            [c["estimate"] for c in data["cells"]] == [0.0, 8000.0, 25000.0, 31000.0, 2600.0]
        ),
    ),
    # Census income: the Census Profile gives 46,560 (women+) and 62,650 (men+) among
    # recipients; with the unlabelled 99999999 in the mean it was near 20 million.
    Step(
        "statcan/pumf",
        "statcan_pumf_tabulate",
        {
            "url": "https://www150.statcan.gc.ca/n1/pub/98m0001x/2023001/"
            "cen21_ind_98m0001x_part_rec21.zip",
            "rows": ["GENDER"],
            "statistic": "mean",
            "value_variable": "TOTINC",
        },
        lambda data: (
            {c["groups"][0]["code"]: round(c["estimate"]) for c in data["cells"]}
            == {"1": 46535, "2": 62505}
        ),
    ),
    # CCPI 2022 ships only a .sas7bdat: codebook and table come from that file.
    Step(
        "statcan/pumf",
        "statcan_pumf_get_codebook",
        {"url": "https://www150.statcan.gc.ca/n1/pub/34-25-0001/2025001/2022.zip"},
        lambda data: "CWEIGHT" in data["weight_variables"],
    ),
    Step(
        "statcan/pumf",
        "statcan_pumf_tabulate",
        {
            "url": "https://www150.statcan.gc.ca/n1/pub/34-25-0001/2025001/2022.zip",
            "rows": ["PR"],
            "statistic": "mean",
            "value_variable": "VALUE",
            "filters": {"CELLID": ["C0A03101"]},
        },
        _non_empty("cells"),
    ),
    # Reproduction code (argument-based and provenance-based)
    Step(
        "reproduce",
        "reproduce_code",
        {"tool_name": "boc_get_observations", "arguments": {"series_names": ["FXUSDCAD"]}},
        _non_empty("scripts"),
    ),
    Step(
        "reproduce",
        "reproduce_code",
        {"tool_name": "cer_list_datasets", "arguments": {"query": "keystone"}, "language": "stata"},
        _non_empty("scripts"),
    ),
    # Recorded request: the station filter must reach the script.
    Step(
        "reproduce",
        "reproduce_code",
        {
            "tool_name": "eccc_query_items",
            "arguments": {
                "collection_id": "climate-daily",
                "filters": {"CLIMATE_IDENTIFIER": "3031093"},
                "limit": 5,
            },
            "language": "python",
        },
        lambda data: "CLIMATE_IDENTIFIER=3031093" in data["scripts"][0]["code"],
    ),
    # File filtered by the tool itself: the script repeats the filters.
    Step(
        "reproduce",
        "reproduce_code",
        {
            "tool_name": "ircc_list_express_entry_rounds",
            "arguments": {"program": "Canadian Experience Class"},
        },
        lambda data: "experience" in data["scripts"][1]["code"].lower(),
    ),
    # StatCan blocks its SDMX service for scripts (November 2026): no script is
    # written, and the note says why and names the WDS tool to use instead.
    Step(
        "reproduce",
        "reproduce_code",
        {
            "tool_name": "sdmx_get_data",
            "arguments": {"product_id": 18100004, "key": "2.2", "last_n_observations": 3},
            "language": "excel",
        },
        lambda data: (
            data["scripts"] == []
            and any("No script: Statistics Canada blocks" in n for n in data["notes"])
        ),
    ),
    # Excel: a Power Query reading the series, and a formatted workbook.
    Step(
        "reproduce",
        "reproduce_code",
        {
            "tool_name": "boc_get_observations",
            "arguments": {"series_names": ["FXUSDCAD"], "recent": 5},
            "language": "excel",
        },
        lambda data: "Web.Contents" in data["scripts"][0]["code"],
    ),
    Step(
        "reproduce",
        "reproduce_workbook",
        {
            "tool_name": "boc_get_observations",
            "arguments": {"series_names": ["FXUSDCAD"], "recent": 5},
            "delivery": "base64",
        },
        lambda data: bool(data["workbook_base64"]) and "Source" in data["sheets"],
    ),
    # Provincial salary disclosures: BC "Other Employees" over $75,000, then Alberta and
    # Ontario below. The
    # whole-range summary reads every fiscal-year file (20 on 2026-12-11, 201,486
    # rows); the later steps reuse the parsed years from the cache.
    Step(
        "salary_disclosure",
        "salary_list_disclosures",
        {"jurisdiction": "bc"},
        lambda data: (
            data["jurisdictions"][0]["first_fiscal_year"] == 2007
            and len(data["jurisdictions"][0]["years"]) >= 20
            and not data["jurisdictions"][0]["years"][0]["has_position_titles"]
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_summarize",
        {"jurisdiction": "bc"},
        lambda data: (
            data["groups"][0]["fiscal_year"] == 2007
            and len(data["groups"]) >= 20
            and all(g["count"] > 4000 and g["min"] >= 75000 for g in data["groups"])
            and data["total_count"] >= 201_486
            and any("never been indexed" in c for c in data["provenance"]["caveats"])
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_search",
        {"jurisdiction": "bc", "position_title": "crown counsel", "fiscal_year": 2026, "limit": 3},
        lambda data: (
            len(data["rows"]) == 3
            and data["rows"][0]["amount"] >= data["rows"][-1]["amount"]
            and all(r["inferred_category"] == "Legal & Tribunals" for r in data["rows"])
        ),
    ),
    # Rows leave names out unless include_names is true (since 2026-12-24).
    Step(
        "salary_disclosure",
        "salary_search",
        {
            "jurisdiction": "bc",
            "position_title": "crown counsel",
            "fiscal_year": 2026,
            "include_names": True,
            "limit": 1,
        },
        lambda data: ", " in data["rows"][0]["name"],
    ),
    Step(
        "salary_disclosure",
        "salary_search",
        lambda ctx: {
            "jurisdiction": "bc",
            "name": ctx["salary_search"]["rows"][0]["name"],
            "include_names": True,
            "sort": "fiscal_year_asc",
        },
        lambda data: data["total_matches"] >= 1 and ", " in data["rows"][0]["name"],
    ),
    Step(
        "salary_disclosure",
        "salary_summarize",
        {"jurisdiction": "bc", "group_by": "inferred_category", "fiscal_year": 2026, "lang": "fr"},
        lambda data: (
            sum(g["count"] for g in data["groups"]) == data["total_count"]
            and any(g["category_label"] == "Non classé" for g in data["groups"])
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_search",
        {"jurisdiction": "bc", "fiscal_year_from": 2020, "fiscal_year_to": 2010},
        expect_error="is after",
    ),
    # The website's table: rows without names; a name filter then is refused.
    Step(
        "salary_disclosure",
        "salary_search",
        {"jurisdiction": "bc", "fiscal_year": 2026, "include_names": False, "limit": 5},
        lambda data: (
            len(data["rows"]) == 5
            and all(r.get("name") is None for r in data["rows"])
            and data["include_names"] is False
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_search",
        {"jurisdiction": "bc", "name": "smith", "include_names": False},
        expect_error="include_names",
    ),
    # Salary distribution: 10,000-dollar bands starting at 70,000 (75,000 is in 70-80k).
    Step(
        "salary_disclosure",
        "salary_summarize",
        {"jurisdiction": "bc", "group_by": "salary_band", "fiscal_year": 2026},
        lambda data: (
            data["band_width"] == 10000
            and data["groups"][0]["band_from"] == 70000
            and data["groups"][0]["band_to"] == 80000
            and all(g["band_from"] % 10000 == 0 for g in data["groups"])
            and sum(g["count"] for g in data["groups"]) == data["total_count"]
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_summarize",
        {"jurisdiction": "bc", "group_by": "fiscal_year_and_salary_band", "band_width": 25000},
        lambda data: (
            data["groups"][0]["fiscal_year"] == 2007
            and data["groups"][0]["band_from"] == 75000
            and len({g["fiscal_year"] for g in data["groups"]}) >= 20
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_summarize",
        {"jurisdiction": "bc", "group_by": "salary_band", "band_width": 500},
        expect_error="band_width",
    ),
    # Alberta: one CSV for every calendar year from 2019, no names, ministry as sector.
    Step(
        "salary_disclosure",
        "salary_list_disclosures",
        {"jurisdiction": "ab"},
        lambda data: (
            data["jurisdictions"][0]["first_fiscal_year"] == 2019
            and data["jurisdictions"][0]["has_names"] is False
            and data["jurisdictions"][0]["year_basis"] == "calendar"
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_summarize",
        {"jurisdiction": "ab", "group_by": "fiscal_year"},
        lambda data: (
            data["groups"][0]["fiscal_year"] == 2019
            and data["total_count"] >= 11_954
            # 2021-2024 counts match alberta.ca's own "employees disclosed".
            and {g["fiscal_year"]: g["count"] for g in data["groups"]}.get(2024) == 1782
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_search",
        {"jurisdiction": "ab", "employer": "justice", "fiscal_year": 2024, "limit": 3},
        lambda data: (
            len(data["rows"]) == 3
            and all(r["name"] is None and "Justice" in r["employer"] for r in data["rows"])
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_summarize",
        {"jurisdiction": "ab", "group_by": "sector", "fiscal_year": 2024},
        lambda data: sum(g["count"] for g in data["groups"]) == data["total_count"],
    ),
    Step(
        "salary_disclosure",
        "salary_search",
        {"jurisdiction": "ab", "name": "smith", "include_names": True},
        expect_error="no names",
    ),
    # Ontario: the search service behind ontario.ca's table, 2021 on.
    Step(
        "salary_disclosure",
        "salary_list_disclosures",
        {"jurisdiction": "on"},
        lambda data: (
            data["jurisdictions"][0]["first_fiscal_year"] == 2021
            and all((y["row_count"] or 0) > 200_000 for y in data["jurisdictions"][0]["years"])
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_summarize",
        {"jurisdiction": "on"},
        lambda data: (
            data["groups"][0]["fiscal_year"] == 2021
            and all(g["min"] >= 100_000 and g["count"] > 200_000 for g in data["groups"])
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_summarize",
        {"jurisdiction": "on", "group_by": "sector", "fiscal_year": 2025},
        # The sector phrases cover every row (404,922 in 2025).
        lambda data: sum(g["count"] for g in data["groups"]) == data["total_count"],
    ),
    Step(
        "salary_disclosure",
        "salary_search",
        {
            "jurisdiction": "on",
            "position_title": "deputy minister",
            "include_names": True,
            "limit": 3,
        },
        lambda data: (
            len(data["rows"]) == 3
            and data["rows"][0]["amount"] >= data["rows"][-1]["amount"]
            and all(r["sector"] and r["employer"] for r in data["rows"])
        ),
    ),
    Step(
        "salary_disclosure",
        "salary_search",
        lambda ctx: {
            "jurisdiction": "on",
            "name": ctx["salary_search"]["rows"][0]["name"].replace(",", ""),
            "include_names": True,
            "fiscal_year": ctx["salary_search"]["rows"][0]["fiscal_year"],
        },
        lambda data: data["total_matches"] >= 1,
    ),
    Step(
        "salary_disclosure",
        "salary_summarize",
        {
            "jurisdiction": "on",
            "group_by": "fiscal_year_and_salary_band",
            "band_width": 100000,
            "employer": "hospital",
        },
        lambda data: all(g["band_from"] % 100000 == 0 for g in data["groups"]),
    ),
    Step(
        "salary_disclosure",
        "salary_search",
        {"jurisdiction": "on", "sort": "name", "include_names": True},
        expect_error="sort by name",
    ),
    # Transport Canada vehicle recalls
    Step(
        "tc_recalls",
        "tc_recalls_search",
        {"make": "Honda", "year_from": _TODAY.year - 3, "limit": 3},
        _non_empty("recalls"),
    ),
    Step(
        "tc_recalls",
        "tc_recalls_get",
        lambda ctx: {"recall_number": ctx["tc_recalls_search"]["recalls"][0]["recall_number"]},
    ),
    # A make-only search starts at the newest recall (it used to start in
    # 1975) and reports the total.
    Step(
        "tc_recalls",
        "tc_recalls_search",
        {"make": "Ford", "limit": 2},
        lambda data: (
            data["total_matched"] > 1000
            and data["has_more"]
            and data["recalls"][0]["recall_date"] >= f"{_TODAY.year - 1}"
        ),
    ),
]

COVERED_MODULES = frozenset(step.module for step in STEPS)


def _first_row(rows: Any) -> dict[str, Any]:
    # Brief results write six or more rows as {"csv": "..."} instead of a list.
    if isinstance(rows, dict) and "csv" in rows:
        return next(csv.DictReader(io.StringIO(rows["csv"])))
    return rows[0]


def _first_notice_url(issue: dict[str, Any]) -> str:
    for value in issue.values():
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict) and item.get("url"):
                    return item["url"]
    raise KeyError("no notice url in gazette_get_issue result")


def _first_table_key(tables: dict[str, Any]) -> str:
    for value in tables.values():
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict) and item.get("table_key"):
                    return item["table_key"]
    raise KeyError("no table_key in nrcan_energy_use_list_tables result")


def _text(result: Any) -> str:
    for block in result.content:
        if isinstance(block, TextContent):
            return block.text
    return ""


async def _eps_reloading() -> bool:
    """True while EPS empties its load-date table to reload (2026-09-28, 2026-11-02).

    The occurrence tools still answer then, but without a load date, so the checks
    that read provenance.as_of would fail for a reason that is EPS's, not ours.
    """
    from maplestats_mcp.modules.eps import client as eps_client
    from maplestats_mcp.shared.errors import UpstreamUnavailable

    try:
        await eps_client.get_last_load_date()
    except UpstreamUnavailable:
        return True
    return False


def quick_steps(steps: list[Step]) -> list[Step]:
    """One step per tool that answers, in STEPS order, and one per module without any.

    Per tool, not per module: a module's tools often read different files or hosts
    (aer's six tools, six AER reports), and one blocked only from Azure must show.
    A module with no such step keeps its first refusal. Only steps with fixed
    arguments, so none needs an earlier step's result.
    """
    fixed = [step for step in steps if not callable(step.args)]
    chosen: dict[str, Step] = {}
    for step in fixed:
        if step.expect_error is None:
            chosen.setdefault(step.tool, step)
    covered = {step.module for step in chosen.values()}
    for step in fixed:
        if step.module not in covered:
            chosen.setdefault(step.tool, step)
            covered.add(step.module)
    picked = {id(step) for step in chosen.values()}
    return [step for step in steps if id(step) in picked]


async def main(modules: set[str], url: str | None = None, *, quick: bool = False) -> int:
    ctx: Context = {}
    steps = quick_steps(STEPS) if quick else STEPS
    failures: list[str] = []
    # Outages seen during this run: reported as SKIPPED (not a pass), never as FAILED.
    skipped: list[str] = []
    if (not modules or "eps" in modules) and await _eps_reloading():
        print("SKIP eps: EPS is reloading its data (its load-date table is empty)")
        DOWN_MODULES["eps"] = "EPS is reloading its data"
        skipped.append("eps")
    # A hosted run reaches ourcommons.ca from the host, not from this runner.
    if not url and (not modules or "ourcommons" in modules):
        reason, outage = await _ourcommons_down_on_ci()
        if reason:
            print(f"SKIP ourcommons: {reason}")
            DOWN_MODULES["ourcommons"] = reason
        if outage:
            skipped.append("ourcommons")
            note_skipped_host("www.ourcommons.ca")
    step_tools = {step.tool for step in STEPS}
    # Tools whose step met a Cloudflare challenge on a GitHub runner: like that step,
    # the steps that read its result are the runner's block, not counted as outages.
    blocked: set[str] = set()
    async with _HostedClient(url) if url else Client(mcp) as client:
        for step in steps:
            if modules and step.module not in modules:
                continue
            if step.module in DOWN_MODULES or step.tool in DOWN_TOOLS:
                reason = DOWN_MODULES.get(step.module) or DOWN_TOOLS[step.tool]
                print(f"SKIP {step.tool}: {reason}")
                continue
            label = step.tool
            try:
                args = step.args(ctx) if callable(step.args) else step.args
            except (KeyError, IndexError, TypeError) as exc:
                # An earlier step that was skipped or failed left nothing in ctx: that
                # step is already counted, so this one is a skip. An earlier result
                # that lacks the field this step reads is a regression.
                if isinstance(exc, KeyError) and exc.args and exc.args[0] in blocked:
                    print(f"SKIP {label}: no input; {exc.args[0]} is blocked on this runner")
                elif (
                    isinstance(exc, KeyError)
                    and exc.args
                    and exc.args[0] in step_tools - ctx.keys()
                ):
                    skipped.append(label)
                    print(f"SKIP {label}: no input from an earlier step ({exc!r})")
                else:
                    failures.append(label)
                    print(f"FAIL {label}: earlier result has no input for it ({exc!r})")
                continue
            request = {"name": step.tool, "arguments": args}
            if not step.brief:
                request["detail"] = "full"
            # A step that fails must not leave the same tool's earlier result for the
            # steps after it: on Azure (2026-11-20) the French cihi_search_indicators
            # met a refusal, and the next step read the English search's result and
            # failed its check, a second failure for one cause. Without an entry, a
            # dependent step is skipped ("no input from an earlier step"). A step that
            # must be refused stores nothing, so it keeps the earlier result: clearing
            # it there left senate_get_vote's wrong-session check with no input on
            # every run from 2026-11-21 to 2026-11-28.
            if step.expect_error is None:
                ctx.pop(step.tool, None)
            result = await client.call_tool("call_tool", request, raise_on_error=False)
            text = _text(result)
            if step.expect_error is not None:
                wanted = (
                    (step.expect_error,)
                    if isinstance(step.expect_error, str)
                    else step.expect_error
                )
                if result.is_error and any(w in text for w in wanted):
                    print(f"OK   {label} {args} (refused as expected)")
                elif result.is_error and text.startswith("[data_locked]"):
                    # StatCan locks its tables from 12am to 8:30am ET, before the refusal
                    # is decided (four calc_ steps on the 1:56am ET deploy, 2026-12-04).
                    skipped.append(label)
                    print(f"SKIP {label}: {text[:200]}")
                elif (
                    os.environ.get("GITHUB_ACTIONS") == "true"
                    and result.is_error
                    and (
                        "could not be reached" in text
                        or "[upstream_unavailable]" in text
                        or "[upstream_paused]" in text
                    )
                ):
                    # The refusal is decided from the feed itself, so a feed the runner
                    # cannot reach (STM's zip, 2026-10-05 and 2026-11-23; it downloads
                    # fine elsewhere) leaves nothing to check. Never skipped off CI.
                    print(f"SKIP {label}: upstream not reachable from this GitHub runner")
                else:
                    failures.append(label)
                    # What came back instead, so the run log says why.
                    print(
                        f"FAIL {label} {args}: expected an error with {step.expect_error!r}; "
                        f"got {'an error' if result.is_error else 'a success'}: {text[:300]!r}"
                    )
                continue
            if result.is_error:
                # A Cloudflare challenge on a GitHub runner is that runner's block, not
                # the module's fault (api.economicdata.alberta.ca answers the same call
                # from other networks, 2026-10-04); never skipped off CI.
                if (
                    os.environ.get("GITHUB_ACTIONS") == "true"
                    and "Cloudflare bot challenge" in text
                ):
                    print(f"SKIP {label}: Cloudflare challenge for this GitHub runner")
                    blocked.add(step.tool)
                    continue
                # The server codes an outage (a timeout, a 5xx, a source that is down)
                # as [upstream_unavailable] and StatCan's 12am-8:30am ET lock as
                # [data_locked]: a skip, not a regression.
                if text.startswith(
                    ("[upstream_unavailable]", "[upstream_paused]", "[data_locked]")
                ):
                    skipped.append(label)
                    print(f"SKIP {label}: {text[:200]}")
                    continue
                failures.append(label)
                print(f"FAIL {label} {args}: {text[:300]}")
                continue
            data = json.loads(text)
            if step.source_down is not None and step.source_down(data):
                skipped.append(label)
                print(f"SKIP {label}: the source did not answer: {text[:200]}")
                continue
            ctx[step.tool] = data
            blocked.discard(step.tool)
            try:
                passed = step.check(data)
            # A check that cannot read the result fails that step, not the whole run.
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                passed = False
                print(f"     {label}: check raised {exc!r}")
            if not passed:
                failures.append(label)
                print(f"FAIL {label} {args}: check failed on {text[:300]}")
                continue
            print(f"OK   {label} {args}")
    print()
    if failures:
        print(f"MODULES SMOKE TEST FAILED ({len(failures)}): {', '.join(failures)}")
        return 1
    if skipped:
        print(f"MODULES SMOKE TEST SKIPPED ({', '.join(skipped)} unavailable): not a pass")
        return SKIPPED_EXIT
    print("MODULES SMOKE TEST PASSED")
    return 0


if __name__ == "__main__":
    argv = sys.argv[1:]
    hosted_url = None
    if "--url" in argv:
        at = argv.index("--url")
        hosted_url = argv[at + 1]
        del argv[at : at + 2]
    quick = "--quick" in argv
    if quick:
        argv.remove("--quick")
    # A name that matches no module would filter out every step and pass having
    # called nothing (`--help` did, 2026-12-04).
    unknown = set(argv) - {step.module for step in STEPS}
    if unknown:
        sys.exit(f"smoke_test_modules.py: no such module: {', '.join(sorted(unknown))}")
    sys.exit(asyncio.run(main(set(argv), hosted_url, quick=quick)))
