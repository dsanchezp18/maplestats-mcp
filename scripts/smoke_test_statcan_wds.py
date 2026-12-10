"""Live smoke test for every tool of statcan/wds: calls the real Web Data
Service (not mocks), per AGENTS.md's "lesson from auditing the StatCan module".

Each of the 14 wds_ tools has at least one step (and the SDMX data tools'
transforms and flags), and the regressions found by
the 2026-10-02 live review are asserted against the real service: a changed
series asked for by table + coordinate never comes from another table, an
unknown table is NotFound (not a dead download link), one bad vector does not
fail a batch, and large tables come back capped.

Usage:
    uv run python scripts/smoke_test_statcan_wds.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta

from fastmcp import Client
from mcp.types import TextContent

from maplestats_mcp.modules.statcan.sdmx import tools as sdmx_tools
from maplestats_mcp.modules.statcan.wds import client, leaves, tools, vintage
from maplestats_mcp.server import mcp
from maplestats_mcp.shared.errors import DataLocked, InvalidInput, NotFound
from maplestats_mcp.shared.http import new_client

CPI_PID = 18100004
CPI_VECTOR = 41690973  # Canada, all-items, in table 18-10-0004
CPI_COORDINATE = "2.2"


def check(ok: bool, label: str, detail: object = "") -> bool:
    print(f"{'OK  ' if ok else 'FAIL'}: {label}" + (f" -> {detail}" if detail != "" else ""))
    return ok


async def raises(error: type[Exception], label: str, coro) -> bool:
    try:
        await coro
    except error as exc:
        return check(True, label, str(exc)[:110])
    except Exception as exc:  # noqa: BLE001 - report any other type as a failure
        return check(False, label, f"{type(exc).__name__}: {exc}"[:160])
    return check(False, label, "no error raised")


async def main() -> int:
    ok = True

    # wds_search_cubes: topic words, every way of writing a table number,
    # real-time flag, paging with a total.
    cpi = await client.search_cubes("consumer price index", limit=5)
    ok &= check(
        cpi.returned_count == 5 and cpi.total_count > 5, "search by words, capped", cpi.total_count
    )
    for form in ("18-10-0004", "18100004", "1810000401", "326-0020"):
        found = await client.search_cubes(form)
        ok &= check(
            [c.product_id for c in found.cubes] == [CPI_PID], f"search by table number {form}"
        )
    real_time = await client.search_cubes("real-time", limit=50)
    flagged = [c for c in real_time.cubes if c.real_time]
    ok &= check(len(flagged) >= 10, "real-time tables are flagged", len(flagged))
    page = await client.search_cubes(limit=10, offset=10)
    ok &= check(
        page.total_count > 8000 and page.returned_count == 10, "inventory pages", page.total_count
    )
    ok &= check(page.provenance.limits is not None, "truncation is stated", page.provenance.limits)

    # wds_get_cube_metadata: every form of the table number, caps, unknown table.
    meta = await client.get_cube_metadata("18-10-0004-01")
    ok &= check(
        meta.product_id == CPI_PID and len(meta.dimensions) >= 2, "metadata for 18-10-0004-01"
    )
    big = await client.get_cube_metadata(98100002)
    biggest = max(len(d.members) for d in big.dimensions)
    ok &= check(
        biggest <= 100 and big.dimensions[0].member_count > 100, "large table is capped", biggest
    )
    ok &= check(big.provenance.limits is not None, "metadata truncation is stated")
    ok &= await raises(NotFound, "unknown table is NotFound", client.get_cube_metadata(99999999))

    # wds_get_leaf_members: the three hierarchies it was checked on (2026-11-03).
    cpi_leaves = await leaves.get_leaf_members("18-10-0004", 2)
    ok &= check(
        cpi_leaves.selected_count > 200
        and 2 not in cpi_leaves.member_ids  # All-items
        and 284 in {x.member_id for x in cpi_leaves.flagged_leaves},  # All-items excl. food
        "CPI product leaves, special aggregates set aside",
        (cpi_leaves.selected_count, cpi_leaves.flagged_count),
    )
    cities = await leaves.get_leaf_members(CPI_PID, 1)
    ok &= check(
        16 in cities.member_ids and 14 not in cities.member_ids,  # Toronto, not Ontario
        "CPI geography leaves are cities",
        cities.geo_levels,
    )
    provinces = await leaves.get_leaf_members(14100287, 1)
    ok &= check(
        len(provinces.member_ids) == 10 and provinces.geo_levels == {"2": 10},
        "LFS geography leaves are the 10 provinces",
        provinces.member_ids_csv,
    )
    naics = await leaves.get_leaf_members(36100434, 4)
    ok &= check(
        1 not in naics.member_ids
        and any("special_aggregate" in x.flags for x in naics.flagged_leaves),
        "NAICS leaves without All industries or T-coded aggregates",
        (naics.selected_count, naics.flagged_count),
    )
    by_key = await sdmx_tools.sdmx_get_data(
        14100287, f"{provinces.sdmx_key_fragment}.7.1.1.1.1", last_n_observations=1
    )
    ok &= check(len(by_key.series) == 10, "leaf SDMX key fetches every province in one call")
    ok &= await raises(
        InvalidInput, "leaf members of a missing dimension", leaves.get_leaf_members(CPI_PID, 9)
    )

    # wds_get_series_info: both directions, the extra fields, an unknown vector.
    by_vector = await client.get_series_info_from_vector(CPI_VECTOR)
    by_coord = await client.get_series_info_from_cube_pid_coord(CPI_PID, CPI_COORDINATE)
    ok &= check(
        by_vector.vector_id == by_coord.vector_id == CPI_VECTOR, "vector <-> coordinate agree"
    )
    ok &= check(
        by_vector.series_title_en is not None and by_vector.frequency_code == 6,
        "series info keeps title and frequency",
        by_vector.series_title_en,
    )
    ok &= await raises(
        NotFound, "unknown vector is NotFound", client.get_series_info_from_vector(999999999)
    )

    # wds_get_data_from_vectors: a bad id is listed, not fatal.
    two = await client.get_data_from_vectors_and_latest_n_periods([CPI_VECTOR, 999999999], 2)
    ok &= check(
        len(two.series) == 1 and [f.vector_id for f in two.failed] == [999999999],
        "one bad vector does not fail the batch",
        two.failed,
    )

    # wds_get_data_from_cube_coord
    coord = await client.get_data_from_cube_pid_coord_and_latest_n_periods(
        CPI_PID, CPI_COORDINATE, 3
    )
    ok &= check(
        coord.vector_id == CPI_VECTOR and len(coord.observations) == 3, "latest 3 by coordinate"
    )

    # Q-39: the two aggregates are distinct. Compare coordinate and vector
    # paths at the same reference dates; do not pin revisable SEPH dollar values.
    pairs = {"6.2.2": 79311283, "7.2.2": 79311309, "10.2.2": 79311387, "11.2.2": 79311413}
    earnings = await tools.wds_get_data_from_cube_coord(
        14100223, coordinates=list(pairs), latest_n=2, lang="fr"
    )
    by_vector = await tools.wds_get_data_from_vectors(list(pairs.values()), latest_n=2, lang="en")
    via_vector = {
        s.vector_id: [(o.ref_period, o.value) for o in s.observations] for s in by_vector.series
    }
    via_coord = {
        s.vector_id: [(o.ref_period, o.value) for o in s.observations]
        for s in earnings.series or []
    }
    ok &= check(
        not earnings.failed
        and not by_vector.failed
        and set(via_coord) == set(pairs.values())
        and via_coord == via_vector
        and all(rows and rows[-1][1] is not None for rows in via_coord.values()),
        "SEPH headline: four published series agree by vector and coordinate",
        via_coord,
    )
    for child in pairs:
        parent = child.rsplit(".", 1)[0] + ".1"
        inclusive = await tools.wds_get_data_from_cube_coord(
            14100223, coordinate=parent, latest_n=1, lang="fr"
        )
        # The inclusive series might eventually be populated; only require
        # the hint when its latest observation has the actual unavailable flag.
        if inclusive.observations and inclusive.observations[-1].status_code == 1:
            ok &= check(
                inclusive.observations[-1].value is None
                and inclusive.context is not None
                and any(child + "." in note for note in inclusive.context.notes),
                f"SEPH missing inclusive series suggests {child} without substitution",
            )

    # wds_get_bulk_vector_data_by_range: a bare date is accepted, a bad one is not.
    bulk = await client.get_bulk_vector_data_by_range([CPI_VECTOR], "2024-01-01", "2024-02-01")
    ok &= check(bool(bulk.series and bulk.series[0].observations), "bulk by release date range")
    ok &= await raises(
        InvalidInput,
        "bulk rejects a malformed date",
        client.get_bulk_vector_data_by_range([CPI_VECTOR], "01/01/2024", "2024-02-01"),
    )

    # wds_get_data_by_reference_period_range
    window = await client.get_data_from_vector_by_reference_period_range(
        [CPI_VECTOR], "2024-01", "2024-03"
    )
    ok &= check(
        len(window.series[0].observations) == 3,
        "reference-period range (months widened)",
        len(window.series[0].observations),
    )

    # wds_get_series_as_of: CPI-trim (18-10-0256) as published 2026-03-16,
    # read from real-time table 18-10-0259; February 2026 was 2.3 then.
    past = await vintage.get_series_as_of(18100256, "1.3", "2026-03-20", 3)
    ok &= check(
        past.release_date.isoformat() == "2026-03-16"
        and past.observations[-1].ref_period.isoformat() == "2026-02-01"
        and past.observations[-1].value == 2.3,
        "series as of a past release (CPI-trim, 2026-03-16)",
        [(o.ref_period.isoformat(), o.value) for o in past.observations],
    )
    ok &= await raises(
        NotFound,
        "as_of on a table with no real-time pair",
        vintage.get_series_as_of(18100004, "1.2", "2025-01-01"),
    )

    # wds_query_series: annual averages of the CPI and the unemployment rate
    # (v2062815) computed on the server; a DROP and a file read are refused.
    # Placed before the changed-series steps, which return early overnight.
    annual_sql = (
        "SELECT vector_id, unit, year(ref_period) AS year, round(avg(value), 2) AS average, "
        "count(*) AS months FROM obs GROUP BY ALL ORDER BY vector_id, year"
    )
    averages = await tools.wds_query_series(
        [CPI_VECTOR, 2062815], annual_sql, start_ref_period="2023-01", end_ref_period="2025-12"
    )
    ok &= check(
        len(averages.rows) == 6
        and all(row[4] == 12 for row in averages.rows)
        and all(s.citation.startswith("Statistics Canada") for s in averages.series),
        "SQL annual averages of CPI and unemployment, 2023-2025",
        averages.rows,
    )
    ok &= await raises(
        InvalidInput, "SQL DROP is refused", tools.wds_query_series([CPI_VECTOR], "DROP TABLE obs")
    )
    ok &= await raises(
        InvalidInput,
        "SQL file read is refused",
        tools.wds_query_series([CPI_VECTOR], "SELECT * FROM read_csv('/etc/passwd')"),
    )
    async with Client(mcp) as server:
        result = await server.call_tool(
            "call_tool",
            {
                "name": "wds_query_series",
                "arguments": {"vector_ids": [CPI_VECTOR], "sql": "SELECT max(value) FROM obs"},
            },
            raise_on_error=False,
        )
        text = next((b.text for b in result.content if isinstance(b, TextContent)), "")
        ok &= check(
            not result.is_error and "rows" in json.loads(text), "server call wds_query_series"
        )

    # wds_query_table: the CPI table's full-table CSV (15 MB zipped) streamed and
    # filtered to all-items, one month; Canada summed with a province is refused.
    provinces = await tools.wds_query_table(
        18100004,
        "SELECT geography, value FROM obs WHERE geography IN ('Canada', 'Ontario') "
        "ORDER BY geography",
        members={"Products and product groups": ["All-items"]},
        start_period="2025-01",
        end_period="2025-01",
    )
    ok &= check(
        provinces.source in ("full-table file", "WDS by coordinate")
        and [row[0] for row in provinces.rows] == ["Canada", "Ontario"]
        and provinces.citation.startswith("Statistics Canada. Table 18-10-0004-01,"),
        "SQL over the CPI table's slice (all-items, 2025-01)",
        (provinces.source, provinces.rows),
    )
    ok &= await raises(
        InvalidInput,
        "SQL summing Canada with Ontario is refused",
        tools.wds_query_table(
            18100004,
            "SELECT sum(value) FROM obs WHERE geography IN ('Canada', 'Ontario')",
            members={"Products and product groups": ["All-items"]},
            start_period="2025-01",
            end_period="2025-01",
        ),
    )

    # wds_get_changed_series_list / wds_get_changed_series_data
    try:
        changed = await client.get_changed_series_list()
    except DataLocked as exc:
        # StatCan answers the changed-series methods with HTTP 409 from 12am to 8:30am ET,
        # and on a day with no release ("The product is not released yet", a Saturday,
        # 2026-11-21). Only these steps are skipped: until 2026-11-21 the script returned
        # here, and every later step (full-table links, code sets, ...) went unchecked.
        print(f"SKIP: changed series ({str(exc)[:90]})")
        changed = None
    if changed is not None:
        ok &= check(True, "changed series today", len(changed.series))
        if changed.series:
            first = changed.series[0]
            by_vec = await client.get_changed_series_data_from_vector(first.vector_id)
            by_pid = await client.get_changed_series_data_from_cube_pid_coord(
                first.product_id, first.coordinate
            )
            ok &= check(
                by_vec.vector_id == by_pid.vector_id == first.vector_id
                and by_pid.product_id == first.product_id,
                "changed data by coordinate is the same series",
            )
        # The review's reproduction: this used to return vector 74740 of another table.
        try:
            data = await client.get_changed_series_data_from_cube_pid_coord(CPI_PID, CPI_COORDINATE)
            ok &= check(
                data.product_id == CPI_PID, "changed data are from the asked table", data.product_id
            )
        except NotFound as exc:
            ok &= check(
                True, "unchanged series is NotFound, not another table's series", str(exc)[:90]
            )
        ok &= (
            await raises(
                NotFound,
                "unchanged vector is NotFound",
                client.get_changed_series_data_from_vector(CPI_VECTOR),
            )
            if not any(s.vector_id == CPI_VECTOR for s in changed.series)
            else True
        )

    # wds_get_changed_cube_list
    yesterday = (datetime.now(UTC) - timedelta(days=1)).date().isoformat()
    try:
        cubes = await client.get_changed_cube_list(yesterday)
        ok &= check(isinstance(cubes.cubes, list), f"changed cubes {yesterday}", len(cubes.cubes))
    except DataLocked as exc:
        # The same 409 as the changed series: a day with no release answers "The product
        # is not released yet" (a Saturday, checked 2026-11-22).
        print(f"SKIP: changed cubes {yesterday} ({str(exc)[:90]})")
    ok &= await raises(
        InvalidInput, "changed cubes rejects DD/MM/YYYY", client.get_changed_cube_list("16/09/2026")
    )

    # wds_get_full_table_download: a real link that answers, no link for an unknown table.
    csv = await client.get_full_table_download_csv("18-10-0004-01", "en")
    sdmx = await client.get_full_table_download_sdmx(CPI_PID)
    async with new_client(timeout=30.0, follow_redirects=True) as http:
        head = await http.head(csv.download_url)
    ok &= check(head.status_code == 200, "CSV link answers 200", csv.download_url)
    ok &= check(sdmx.download_url.startswith("https://"), "SDMX link", sdmx.download_url)
    ok &= await raises(
        NotFound, "unknown table has no download", client.get_full_table_download_csv(99999999)
    )
    # The file answers most networks, some get StatCan's captcha (November 2026): the
    # first note says what the scripts do there, and another how the WDS rebuild
    # script gets the table. Until 2026-11-20 the first note said no script relied on
    # the link.
    ok &= check(
        bool(csv.notes)
        and "captcha" in csv.notes[0]
        and "rebuild" in csv.notes[0]
        and any("WDS" in note for note in csv.notes[1:]),
        "full-table notes say the scripts rebuild through WDS at the captcha",
    )

    # wds_get_code_sets: capped, one category, filter.
    sets = await client.get_code_sets()
    ok &= check(
        len(sets.subject) <= 100
        and sets.counts["subject"] > 100
        and sets.provenance.limits is not None,
        "code sets capped",
        sets.counts["subject"],
    )
    scalar = await client.get_code_sets(category="scalar")
    ok &= check(any(e.description_en == "thousands" for e in scalar.scalar), "scalar factor codes")

    # Status codes are decoded (14-10-0325's small regions carry quality flags).
    flagged = await client.get_data_from_cube_pid_coord_and_latest_n_periods(14100325, "15.1", 4)
    ok &= check(
        all(o.status for o in flagged.observations)
        and any(
            o.status_code == 4 and o.status == "data quality: very good"
            for o in flagged.observations
        ),
        "status codes decoded from getCodeSets",
        [(o.status_code, o.status) for o in flagged.observations],
    )

    # Transforms: 12-month CPI inflation (The Daily, 2026-10-19: +3.1% in
    # September 2026) and the unemployment rate's change in points.
    yoy = await tools.wds_get_data_from_vectors(
        [CPI_VECTOR], latest_n=3, transform="yoy_pct_change"
    )
    computed = yoy.series[0].transformed
    ok &= check(
        computed is not None
        and len(computed.points) == 3
        and len(yoy.series[0].observations) == 3
        and all(p.value is not None for p in computed.points),
        "CPI yoy_pct_change, latest 3 months",
        computed and [(p.period, round(p.value or 0, 2)) for p in computed.points],
    )
    rate = await tools.wds_get_data_from_vectors([2062815], latest_n=2, transform="pct_change")
    computed = rate.series[0].transformed
    ok &= check(
        computed is not None and computed.transform == "diff" and "point" in computed.unit,
        "unemployment rate pct_change comes back in percentage points",
        computed and computed.notes,
    )
    annual = await tools.wds_get_data_by_reference_period_range(
        [CPI_VECTOR], "2024-01", "2025-12", transform="yoy_pct_change", frequency="annual"
    )
    computed = annual.series[0].transformed
    ok &= check(
        computed is not None and [p.period for p in computed.points] == ["2024", "2025"],
        "annual average CPI inflation over a reference range",
        computed and [(p.period, p.value) for p in computed.points],
    )
    sdmx_yoy = await sdmx_tools.sdmx_get_vector_data(
        CPI_VECTOR, last_n_observations=3, transform="yoy_pct_change"
    )
    ok &= check(
        sdmx_yoy.series[0].transformed is not None
        and [p.value for p in sdmx_yoy.series[0].transformed.points]
        == [p.value for p in yoy.series[0].transformed.points],  # type: ignore[union-attr]
        "SDMX gives the same CPI yoy as WDS",
    )
    sdmx_flags = await sdmx_tools.sdmx_get_data(14100325, "15.1", last_n_observations=4)
    ok &= check(
        any(o.status for o in sdmx_flags.series[0].observations),
        "SDMX observation STATUS_CAN decoded",
        [(o.period, o.status) for o in sdmx_flags.series[0].observations],
    )

    # The same tools through the server, as a client calls them: the union
    # product_id type and the BaseModel list results must survive the schema.
    async with Client(mcp) as server:
        for name, args in (
            ("wds_search_cubes", {"query": "18-10-0004"}),
            ("wds_get_cube_metadata", {"product_id": "18-10-0004-01", "member_limit": 3}),
            ("wds_get_data_from_vectors", {"vector_ids": [CPI_VECTOR], "latest_n": 1}),
        ):
            result = await server.call_tool(
                "call_tool", {"name": name, "arguments": args}, raise_on_error=False
            )
            text = next((b.text for b in result.content if isinstance(b, TextContent)), "")
            ok &= check(not result.is_error and bool(json.loads(text)), f"server call {name}")

    print("\nSTATCAN WDS SMOKE TEST PASSED" if ok else "\nSMOKE TEST FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
