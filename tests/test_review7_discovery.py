"""The discovery findings of the second 2026-12-26 review: plan_query topics and search_tools.

The questions were written for this file; none comes from tests/maple_test or
tests/discovery_benchmark.
"""

from __future__ import annotations

import json

import pytest

from maplestats_mcp import server
from maplestats_mcp.modules.planner import client
from maplestats_mcp.modules.planner.topics import TOPICS
from maplestats_mcp.shared import search

# ---- The same question in English and in French ---------------------------------------


# ---- Trade, jobs and pay in the singular ----------------------------------------------


# ---- Public salaries, and topics with no step for the place ---------------------------


@pytest.mark.parametrize(
    "question",
    [
        "Who is on Ontario's sunshine list?",
        "Public sector salaries in British Columbia",
        "sunshine list",
    ],
)
def test_public_salaries_cover_the_three_provinces(question):
    topic = client.plan(question).topics[0]
    assert topic.topic == "public_salaries"
    assert [s.tool for s in topic.steps] == ["salary_summarize", "salary_search"]
    # jurisdiction defaults to BC in the tool, so the call has to ask for one.
    for step in topic.steps:
        assert json.loads(step.call or "") == {"jurisdiction": "<bc|ab|on>"}
    assert "$75,000" in topic.caveats[0] and "$100,000" in topic.caveats[0]


@pytest.mark.parametrize("place", ["", "Halifax", "Yukon"])
def test_no_topic_is_returned_without_a_step(place):
    # A topic whose every step serves another place used to be returned empty, and its match
    # also removed the fallback steps.
    for topic in TOPICS:
        term = next((t for t in topic.terms if not t.endswith("*")), None)
        if term is None:
            continue
        plan = client.plan(f"{term} {place}")
        # A step two topics share is listed once, under the first, so only the first is sure.
        if plan.topics:
            assert plan.topics[0].steps, (term, place)
        elif plan.out_of_scope is None:
            assert plan.fallback_steps, (term, place)


# ---- Vehicles and road deaths ---------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "lang", "table"),
    [
        ("How many hybrid cars were sold in Manitoba?", "en", "20-10-0085"),
        ("Combien de camions ont été vendus en Alberta ?", "fr", "20-10-0085"),
        ("How many people died in car accidents?", "en", "13-10-0156"),
    ],
)
def test_vehicle_figures_start_with_statistics_canada(question, lang, table):
    topic = client.plan(question, lang).topics[0]
    assert topic.topic == "transport"
    assert topic.steps[0].tool == "wds_search_cubes" and table in topic.steps[0].purpose


# ---- French calls ---------------------------------------------------------------------


# ---- search_tools ---------------------------------------------------------------------


@pytest.fixture(scope="module")
async def transform():
    tools = [
        t for t in await server.mcp._list_tools() if t.name not in server.SEARCH_ALWAYS_VISIBLE
    ]
    return server.AnnotatedBM25SearchTransform(max_results=5, mode="bm25"), tools


async def _found(transform, query: str) -> list[str]:
    ranker, tools = transform
    return [tool.name for tool in await ranker._search(tools, query)]


async def test_another_provinces_electricity_tools_stay_behind(transform):
    found = await _found(transform, "Average price of a house in Kamloops")
    assert not [name for name in found if name.startswith("electricity_")]


@pytest.mark.parametrize(
    ("query", "tool", "scaled"),
    [
        ("Combien de mariages y a-t-il eu au Canada ?", "eurostat_compare", True),
        ("EU inflation", "eurostat_compare", False),
        # All in lower case, the case says nothing: the code still counts.
        ("us interest rates", "fed_get_indicator", False),
    ],
)
def test_us_and_eu_are_places_only_in_capitals(query, tool, scaled):
    assert (0 in search.place_factors(query, [tool])) is scaled


@pytest.mark.parametrize(
    "question",
    [
        "Public servants pay in British Columbia",
        "Salary of deputy ministers in British Columbia",
        "Salaire des sous-ministres en Ontario",
    ],
)
def test_a_provincial_public_pay_question_starts_with_the_pay_list(question: str) -> None:
    first = client.plan(question).topics[0]
    assert first.topic == "public_salaries"
    assert [step.tool for step in first.steps] == ["salary_summarize", "salary_search"]
