"""Live smoke test for the who module: calls the real WHO Global Health Observatory OData API
(not mocks) for every client function and every tool, per AGENTS.md's "lesson from auditing
the StatCan module".

Usage:
    uv run python scripts/smoke_test_who.py

The values checked are ranges around what WHO published on 2026-11-29 (life expectancy at
birth, Canada, 2023: 81.4 both sexes, 83.4 female, 79.3 male; Japan 83.9, the United States
78.5), wide enough to survive WHO's revisions, so a failure means the API changed shape.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime

from _smoke_common import skip_outage, verdict
from fastmcp import Client
from mcp.types import TextContent

from maplestats_mcp.modules.who import client, constants
from maplestats_mcp.server import mcp
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError


async def _expect_error(label: str, coro, exc_type: type[Exception]) -> bool:
    try:
        await coro
    except exc_type as exc:
        print(f"OK: {label} -> {type(exc).__name__}: {str(exc)[:140]}")
        return True
    except Exception as exc:  # noqa: BLE001 - smoke test wants to see everything
        print(f"FAIL: {label} -> {type(exc).__name__}: {exc}")
        return False
    print(f"FAIL: {label} -> no error")
    return False


async def main() -> bool:
    ok = True

    # who_search_indicators: 3,093 indicators on 2026-11-29 (156 archived, left out).
    for query, expected in (
        ("life expectancy", "WHOSIS_000001"),
        ("suicide rate", "MH_12"),
        ("obesity adults", "NCD_BMI_30A"),
        ("alcohol per capita", None),
        ("Canada life expectancy", "WHOSIS_000001"),
    ):
        found = await client.search_indicators(query, limit=10)
        codes = [i.code for i in found.indicators]
        print(f"OK: search {query!r} -> {found.total_matches} matches, top {codes[:3]}")
        ok &= bool(codes) and (expected is None or expected in codes)
    ok &= (await client.search_indicators("life", lang="fr")).provenance.lang == "fr"

    # who_get_indicator: Canada by default, with sex, bounds and WHO's published text.
    series = await client.get_indicator("WHOSIS_000001", start_year=2022, end_year=2023)
    latest = {o.sex: o for o in series.observations if o.year == 2023}
    print(
        "OK: life expectancy Canada 2023 ->",
        {sex: (o.value, o.low, o.high) for sex, o in latest.items()},
        "| as of",
        series.provenance.as_of,
    )
    both = latest.get("Both sexes")
    ok &= both is not None and both.value is not None and 78 < both.value < 85
    # The bounds are fields of the row, around its value (never rows of their own).
    low, value, high = (both.low, both.value, both.high) if both else (None, None, None)
    ok &= low is not None and value is not None and high is not None and low < value < high
    ok &= set(latest) == {"Both sexes", "Female", "Male"}
    ok &= bool(series.citation) and series.provenance.commercial_use == "not_allowed"

    for country, expected_kind in (
        ("United States", "country"),
        ("AMR", "region"),
        ("GLOBAL", "global"),
        ("WB_HI", "income_group"),
    ):
        other = await client.get_indicator(
            "WHOSIS_000001", country=country, most_recent=1, sex="both"
        )
        print(
            f"OK: {country} -> {other.place.name} {other.observations[0].year} "
            f"{other.observations[0].value}"
        )
        ok &= other.place.kind == expected_kind and other.observations[0].value is not None

    text = await client.get_indicator("NCD_CCS_AlcPlan")
    print(f"OK: text answers -> {[(o.year, o.value_text) for o in text.observations[:3]]}")
    ok &= all(o.value is None and o.value_text for o in text.observations)

    # Projections are flagged, and most_recent counts observed years only: the latest figure
    # was 2030, "This is a projection", before.
    everything = await client.get_indicator("M_Est_tob_curr", sex="both")
    ok &= any(o.projection and "projection" in (o.comment or "") for o in everything.observations)
    print(
        f"OK: projections flagged -> latest observed {everything.latest_year}, "
        f"projected {everything.projected_years}"
    )
    this_year = datetime.now(UTC).year
    ok &= everything.latest_year is not None and everything.latest_year <= this_year
    ok &= bool(everything.projected_years)
    latest = await client.get_indicator("M_Est_tob_curr", sex="both", most_recent=1)
    print(f"OK: most_recent=1 -> {[(o.year, o.projection) for o in latest.observations]}")
    ok &= all(not o.projection for o in latest.observations)
    ok &= [o.year for o in latest.observations] == [latest.latest_year]
    future = await client.get_indicator(
        "M_Est_tob_curr", sex="both", most_recent=1, include_projections=True
    )
    ok &= all(o.projection for o in future.observations)
    ok &= future.latest_year == latest.latest_year

    split = await client.get_indicator(
        "NCD_BMI_30A", most_recent=1, breakdown={"Age Group": "18+"}, sex="female"
    )
    print(
        f"OK: obesity breakdown -> {split.observations[0].sex}, {split.observations[0].breakdown}"
    )
    ok &= split.observations[0].breakdown is not None and len(split.observations) == 1

    big = await client.get_indicator("NCD_BMI_MEANC")
    print(f"OK: 564-row series -> {big.returned_count} rows, limits {big.provenance.limits}")
    ok &= big.returned_count > 100

    # who_compare_countries: one reference year, ranked, with Canada among the peers.
    comparison = await client.compare_countries("WHOSIS_000001")
    ranks = [(v.rank, v.place.code, v.value) for v in comparison.ranked]
    print(
        f"OK: compare default peers {comparison.reference_year} -> {ranks[:3]} ... "
        f"Canada rank {comparison.canada_rank} of {comparison.ranked_countries}"
    )
    ok &= comparison.canada_rank is not None and comparison.ranked_countries >= 10
    ok &= len({v.year for v in comparison.ranked}) == 1
    top = comparison.ranked[0]
    ok &= top.place.code == "JPN" and 80 < (top.value or 0) < 87
    ok &= comparison.breakdown == "Sex: Both sexes"

    women = await client.compare_countries(
        "WHOSIS_000001", ["G7", "Australia", "South Korea"], year=2019, sex="female"
    )
    print(f"OK: compare G7+ women 2019 -> {[(v.place.code, v.value) for v in women.ranked]}")
    ok &= women.reference_year == 2019 and women.breakdown == "Sex: Female"

    oecd = await client.compare_countries("WHOSIS_000001", ["OECD"], year=2021)
    print(f"OK: compare OECD 2021 -> {oecd.ranked_countries} ranked, Canada {oecd.canada_rank}")
    ok &= oecd.ranked_countries >= 35

    mixed = await client.compare_countries(
        "WHOSIS_000001", ["USA", "Europe", "GLOBAL", "WB_HI"], year=2021
    )
    ok &= {v.place.code for v in mixed.reference_values} == {"EUR", "GLOBAL", "WB_HI"}

    # Without a year only observations are ranked; a projected peer value is listed apart.
    tobacco = await client.compare_countries("M_Est_tob_curr", ["USA", "JPN", "FRA", "GBR"])
    print(
        f"OK: tobacco reference year {tobacco.reference_year}, "
        f"{tobacco.ranked_countries} ranked, not ranked "
        f"{[(v.place.code, v.projection) for v in tobacco.not_ranked]}"
    )
    ok &= tobacco.reference_year <= 2025 and not any(v.projection for v in tobacco.ranked)
    projected_year = await client.compare_countries("M_Est_tob_curr", ["USA", "JPN"], year=2030)
    ok &= all(v.projection for v in projected_year.ranked)

    # order: rank 1 is the highest value by default and the lowest with order="asc".
    mortality = await client.compare_countries("MDG_0000000007", order="asc")
    values = [v.value for v in mortality.ranked if v.value is not None]
    print(
        f"OK: under-five mortality, lowest first -> {[v.place.code for v in mortality.ranked][:3]}"
    )
    ok &= mortality.order == "asc" and values == sorted(values) and mortality.ranked[0].rank == 1
    highest = await client.compare_countries("MDG_0000000007")
    ok &= highest.order == "desc" and highest.ranked[0].value == max(
        v.value or 0 for v in highest.ranked
    )

    # A row with no sex split beside rows split by sex (SA_0000001443) was a dead end.
    fires = await client.compare_countries("SA_0000001443", ["USA", "GBR"])
    print(f"OK: no-sex row beside sex rows -> {fires.breakdown}, year {fires.reference_year}")
    ok &= fires.breakdown == "Sex: Both sexes" and fires.canada_rank is not None

    # With a year, peers are read for that year alone.
    one_year = await client.compare_countries("WHOSIS_000001", ["OECD"], year=2021)
    ok &= one_year.ranked_countries >= 35

    age = await client.compare_countries(
        "NCD_BMI_MEANC", ["USA", "JPN"], breakdown={"AGEGROUP": "18+"}
    )
    print(f"OK: mean BMI {age.breakdown} -> {[(v.place.code, v.value) for v in age.ranked]}")
    sanitation = await client.compare_countries("WSH_SANITATION_BASIC", ["USA", "JPN"])
    print(f"OK: total chosen -> {sanitation.breakdown}")
    ok &= "Total" in sanitation.breakdown

    # who_list_dimensions: all, one dimension's values by code, narrowed, and an indicator's own.
    dims = await client.list_dimensions(query="age")
    print(f"OK: dimensions about age -> {[(d.code, d.name) for d in dims.dimensions]}")
    ok &= any(d.code == "AGEGROUP" for d in dims.dimensions)
    sexes = await client.list_dimensions(dimension="SEX")
    ok &= {v.code for v in sexes.values} >= {"SEX_BTSX", "SEX_FMLE", "SEX_MLE"}
    sixty = await client.list_dimensions(dimension="AGEGROUP", query="60", limit=3)
    print(f"OK: AGEGROUP '60' -> {sixty.total} values, first {[v.code for v in sixty.values]}")
    ok &= sixty.total >= 3 and len(sixty.values) == 3
    sources = await client.list_dimensions(dimension="DATASOURCE", limit=3)
    ok &= len(sources.values) == 3 and sources.total > 1000
    country = await client.list_dimensions(dimension="COUNTRY", query="canada")
    ok &= [v.code for v in country.values] == ["CAN"]
    # WHO's own contains() is accent-exact: the accented and the plain spelling both match here.
    # A query also reaches a value's code ("mle" is SEX_MLE, labelled "Male").
    by_code = await client.list_dimensions(dimension="SEX", query="mle")
    ok &= {v.code for v in by_code.values} >= {"SEX_MLE"}
    for spelling in ("Türkiye", "turkiye"):
        turkiye = await client.list_dimensions(dimension="COUNTRY", query=spelling)
        print(f"OK: COUNTRY {spelling!r} -> {[(v.code, v.label) for v in turkiye.values]}")
        ok &= [v.code for v in turkiye.values] == ["TUR"]
    own = await client.list_dimensions(indicator="NCD_BMI_MEANC", lang="fr")
    print(f"OK: breakdowns of NCD_BMI_MEANC -> {[d.code for d in own.dimensions]}")
    ok &= {d.code for d in own.dimensions} == {"AGEGROUP", "SEX"}
    return ok


async def errors() -> bool:
    ok = True
    ok &= await _expect_error(
        "unknown indicator (HTTP 404, empty body)",
        client.get_indicator("NOT_AN_INDICATOR"),
        NotFound,
    )
    ok &= await _expect_error(
        "unknown place", client.get_indicator("WHOSIS_000001", country="Atlantis"), InvalidInput
    )
    ok &= await _expect_error(
        "years with no data",
        client.get_indicator("WHOSIS_000001", start_year=2090, end_year=2095),
        NotFound,
    )
    ok &= await _expect_error(
        "several breakdowns, none chosen",
        client.compare_countries("NCD_BMI_MEANC", ["USA"]),
        InvalidInput,
    )
    ok &= await _expect_error(
        "text answers cannot be ranked",
        client.compare_countries("NCD_CCS_AlcPlan", ["USA"]),
        NotFound,
    )
    ok &= await _expect_error(
        "unknown dimension", client.list_dimensions(dimension="NOPE"), InvalidInput
    )
    ok &= await _expect_error(
        "French error", client.get_indicator("NOT_AN_INDICATOR", lang="fr"), NotFound
    )
    for name in ("Korea", "America"):
        ok &= await _expect_error(
            f"ambiguous name {name!r}",
            client.get_indicator("WHOSIS_000001", country=name),
            InvalidInput,
        )
    ok &= await _expect_error(
        "years from a start alone",
        client.get_indicator("WHOSIS_000001", country="USA", start_year=2090),
        NotFound,
    )
    # The row cap refuses 14,112 rows after one page, with the French digits grouped and the
    # sentence's own comma kept.
    try:
        await client._rows("WHOSIS_000001", None, "fr")
        print("FAIL: an unfiltered read of 14,112 rows was not refused")
        ok = False
    except InvalidInput as exc:
        print(f"OK: row cap in French -> {str(exc)[:150]}")
        ok &= "requête, plus que" in str(exc)
    # WHO's own refusal of $top above 1000 is what the page size is built around: one page
    # of the ceiling must still be accepted.
    ok &= constants.PAGE_ROWS == 1000
    try:
        rows, _, _ = await client._rows("WHOSIS_000001", "SpatialDim eq 'USA'", "en")
        print(f"OK: USA life expectancy -> {len(rows)} rows in pages of {constants.PAGE_ROWS}")
        ok &= len(rows) > 50
    except UpstreamError as exc:
        print(f"FAIL: paged read -> {exc}")
        ok = False
    return ok


async def through_server() -> bool:
    """Every tool once through call_tool, as a client reaches it."""
    ok = True
    calls = [
        ("who_search_indicators", {"query": "life expectancy"}),
        ("who_get_indicator", {"indicator": "WHOSIS_000001", "most_recent": 2, "sex": "both"}),
        ("who_compare_countries", {"indicator": "WHOSIS_000001", "countries": ["USA", "JPN"]}),
        ("who_list_dimensions", {"dimension": "SEX"}),
    ]
    async with Client(mcp) as session:
        for name, args in calls:
            result = await session.call_tool("call_tool", {"name": name, "arguments": args})
            text = next(c.text for c in result.content if isinstance(c, TextContent))
            data = json.loads(text)
            print(f"OK: call_tool({name}) -> {sorted(data)[:6]}")
            ok &= not result.is_error
    return ok


async def guarded() -> int:
    ok = True
    try:
        ok = await main()
        ok &= await errors()
        ok &= await through_server()
        print("ALL OK" if ok else "SOME CHECKS FAILED")
    except Exception as exc:  # noqa: BLE001
        skip_outage("ghoapi.azureedge.net", exc)
    return verdict("WHO", ok)


if __name__ == "__main__":
    sys.exit(asyncio.run(guarded()))
