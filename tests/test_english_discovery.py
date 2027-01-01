"""Realistic English questions must find the right tool through search_tools.

Clients see only search_tools, call_tool and plan_query, so a tool whose
docstring lacks the words people actually type is effectively invisible.
These are phrased the way a user asks, not the way a tool is named;
French is covered by test_discovery_benchmark.py. Several expectations
accept a reasonable neighbour (e.g. CPI from the Bank of Canada rather
than StatCan) because either answers the question.

Every case runs under both GIS profiles (tests/gis_profiles.py). With MAPLE_GIS=0 a
case whose tool the profile hides asserts that the tool is not offered, and the others
keep their real check.
"""

from __future__ import annotations

import asyncio
import re

import pytest
from fastmcp import Client

from tests.gis_profiles import PROFILES, STATS_ONLY, hides, profile_env, server_for

TOP_N = 3
# Where a case may sit with the 14 PURE tools out of the BM25 index. Dropping documents
# shifts the IDF of every word they hold: "CPI-common" ranked boc_search_series third
# with them and fourth without (measured 2026-11-17). The default profile still asks for
# the top 3; these are the cases the opt-in profile reads one place wider. "latest CPI
# inflation Canada" needed one more place from 2026-11-20 (a Bank of Canada tool tied
# with wds_get_data_from_vectors for third) until the same day, when that tool's
# keywords gained "CPI inflation" (rule 4 in AGENTS.md "Style"): it ranks first in both
# profiles since, 1.5 BM25 points ahead.
STATS_ONLY_TOP_N = {"CPI-common": 4}

CASES = [
    ("What is Canada's current unemployment rate?", "statcan_indicators_get_indicators"),
    ("average rent Toronto CMHC", "cmhc_get_table_data"),
    ("search federal open data datasets", "ckan_search_datasets"),
    ("cross-tabulate PUMF microdata", "statcan_pumf_tabulate"),
    ("STM scheduled departures at a stop", "transit_get_stop_departures"),
    ("Quebec electricity exports to New York", "electricity_quebec_get_trade"),
    ("Alberta general election winner electoral division", "elections_provincial_get_results"),
    ("minister travel expenses", "disclosure_search_travel"),
    ("completed access to information requests", "disclosure_search_access_requests"),
    ("briefing notes sent to a minister", "disclosure_search_briefing_notes"),
    ("question period notes on housing", "disclosure_search_question_period_notes"),
    (
        "federal transfer payments received by a recipient",
        "public_accounts_search_transfer_payments",
    ),
    ("foreign controlled corporations ultimate parent", "statcan_ownership_search_corporations"),
    ("how much does a two-bedroom apartment cost in Montreal", "cmhc_get_table_data"),
    ("patent search by keyword", "ised_ip_horizons_search_patents"),
    ("mining claims BC", "bcgw_get_mining_tenure"),
    ("hospital beds staffed by province", "cihi_search_indicators"),
    ("research data repository Canadian universities", "borealis_search_ivt"),
    ("how does Canada compare with G7 countries on GDP per capita", "worldbank_get_canada_series"),
    ("Bank for International Settlements datasets", "bis_list_datasets"),
    # US Federal Reserve Board releases, 2026-11-07.
    ("US federal funds rate compared with the Bank of Canada", "fed_get_indicator"),
    ("Ontario municipality MUNID upper tier lower tier", "on_fir_search_municipalities"),
    ("cell phone plan prices Canada", "telecom_get_plan_prices"),
    ("Bank of Canada Banking and Financial Statistics tables", "boc_search_groups"),
]

# Queries whose right tool must come first, not just within TOP_N.
FIRST = [
    ("federal government spending by department", "gc_infobase_query"),
    ("public servants employees count by department", "gc_infobase_query"),
    ("unemployment rate Toronto CMA", "wds_search_cubes"),
    ("GDP by industry monthly", "wds_search_cubes"),
    ("average hourly wage of registered nurses in Ontario", "jobbank_get_wages"),
]


@pytest.fixture(scope="module", params=PROFILES)
def top_names(request: pytest.FixtureRequest) -> tuple[str, dict[str, list[str]]]:
    """The profile and search_tools's names for every query, asked over one client session.

    One session serves every case instead of one session per case.
    """
    profile = request.param

    async def search_all() -> dict[str, list[str]]:
        found = {}
        async with Client(server_for(profile)) as client:
            for query, _ in [*CASES, *FIRST]:
                result = await client.call_tool("search_tools", {"query": query})
                text = " ".join(getattr(block, "text", "") for block in result.content)
                found[query] = re.findall(r'"name":\s*"([a-z0-9_]+)"', text)
        return found

    with profile_env(profile):
        return profile, asyncio.run(search_all())


@pytest.mark.parametrize(("query", "expected"), CASES)
def test_english_query_finds_tool(
    query: str, expected: str, top_names: tuple[str, dict[str, list[str]]]
):
    profile, found = top_names
    if hides(profile, expected):
        assert expected not in found[query], f"{expected} is switched off: {query!r}"
        return
    top_n = STATS_ONLY_TOP_N.get(query, TOP_N) if profile == STATS_ONLY else TOP_N
    names = found[query][:top_n]
    assert expected in names, f"{query!r} -> {names}"


@pytest.mark.parametrize(("query", "expected"), FIRST)
def test_english_query_ranks_tool_first(
    query: str, expected: str, top_names: tuple[str, dict[str, list[str]]]
):
    profile, found = top_names
    if hides(profile, expected):
        assert expected not in found[query], f"{expected} is switched off: {query!r}"
        return
    assert found[query][:1] == [expected], f"{query!r} -> {found[query][:TOP_N]}"
