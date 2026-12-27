"""The discovery findings of the second 2026-12-26 review: plan_query topics and search_tools.

The questions were written for this file; none comes from tests/maple_test or
tests/discovery_benchmark.
"""

from __future__ import annotations

import json
import re

import pytest

from maplestats_mcp import server
from maplestats_mcp.modules.planner import calls, client
from maplestats_mcp.modules.planner.places import CITIES, PROVINCES
from maplestats_mcp.modules.planner.topics import FALLBACK_STEPS, TOPICS
from maplestats_mcp.modules.planner.topics_fr import to_french
from maplestats_mcp.shared import path_health, search


def _tools(question: str, lang: str = "en") -> list[str]:
    return [step.tool for topic in client.plan(question, lang).topics for step in topic.steps]


def _all_steps(plan) -> list:
    groups = [t.steps for t in plan.topics] + [p.steps for p in plan.places]
    return [step for group in (*groups, plan.fallback_steps) for step in group]


# ---- The same question in English and in French ---------------------------------------


@pytest.mark.parametrize(
    ("english", "french", "topic"),
    [
        ("How much do houses cost in Regina?", "Combien coûtent les maisons à Regina ?", "housing"),
        (
            "Average price of houses in Halifax",
            "Prix moyen des maisons à Halifax",
            "housing",
        ),
        (
            "Vacancy in seniors' residences in Laval",
            "Places libres dans les résidences pour aînés à Laval",
            "housing",
        ),
        ("Water levels at Victoria", "Niveaux d'eau à Victoria", "environment"),
        ("Gold production in Nunavut", "Production d'or au Nunavut", "minerals"),
        ("Manitoba budget deficit", "Déficit budgétaire du Manitoba", "spending"),
        ("Quebec's public debt", "Dette publique du Québec", "spending"),
        (
            "Research and development spending by businesses",
            "Dépenses des entreprises en recherche et développement",
            "research_funding",
        ),
        ("Fish caught in New Brunswick", "Prises de poissons au Nouveau-Brunswick", "fisheries"),
        ("Manufacturing sales in Manitoba", "Ventes de la fabrication au Manitoba", "economy"),
        ("Deaths on the roads in Alberta", "Décès sur les routes en Alberta", "transport"),
        ("How much does gas cost in Winnipeg?", "Combien coûte l'essence à Winnipeg ?", "prices"),
        (
            "How many nurses work in Manitoba?",
            "Combien d'infirmières travaillent au Manitoba ?",
            "health_workforce",
        ),
        ("What does Canada export to Japan?", "Que peut exporter le Canada au Japon ?", "economy"),
        ("HS code for frozen blueberries", "Code SH des bleuets congelés", "economy"),
        ("Import duty on bicycles", "Tarif douanier sur les vélos", "economy"),
        (
            "Births in Manitoba by year",
            "Naissances au Manitoba par année",
            "vital_statistics",
        ),
        ("How many couples got married?", "Nombre de mariages par année", "vital_statistics"),
        ("Tuition fees in Nova Scotia", "Frais de scolarité en Nouvelle-Écosse", "education"),
        ("Families in poverty in Manitoba", "Familles pauvres : taux de pauvreté", "poverty"),
        ("Foreign visitors by month", "Visiteurs étrangers par mois", "tourism"),
        (
            "How many people live in Red Deer?",
            "Combien d'habitants compte Red Deer ?",
            "population",
        ),
        (
            "How many people speak French in Manitoba?",
            "Combien de personnes parlent français au Manitoba ?",
            "population",
        ),
        ("How many murders in Winnipeg?", "Nombre de meurtres à Winnipeg", "crime"),
    ],
)
def test_a_question_opens_the_same_topic_in_both_languages(english, french, topic):
    assert client.plan(english).topics[0].topic == topic
    assert client.plan(french, "fr").topics[0].topic == topic


@pytest.mark.parametrize(
    ("question", "lang", "absent"),
    [
        ("Population de Val-d'Or", "fr", "minerals"),
        ("Soins à la maison pour les aînés en Ontario", "fr", "housing"),
        ("What are the most important industries in Alberta?", "en", "trade"),
        ("Essences d'arbres récoltées au Québec", "fr", "prices"),
        ("How much does natural gas cost in Alberta?", "en", "prices"),
        ("Number of international students in Ontario", "en", "education"),
        ("Visitor visa processing time", "en", "tourism"),
        ("How do I import a StatCan CSV into R?", "en", "economy"),
        ("Share of residents born outside Canada in Brampton", "en", "vital_statistics"),
    ],
)
def test_an_everyday_word_does_not_open_the_wrong_topic(question, lang, absent):
    assert absent not in {t.topic for t in client.plan(question, lang).topics}


# ---- Trade, jobs and pay in the singular ----------------------------------------------


@pytest.mark.parametrize(
    ("question", "lang", "prefix"),
    [
        ("How much does Canada export to Japan?", "en", "cimt_"),
        ("How much does Canada import from Germany?", "en", "cimt_"),
        ("What is the HS code for frozen blueberries?", "en", "cimt_"),
        ("What is the import duty on bicycles?", "en", "cbsa_tariff_"),
        ("Quel est le tarif douanier sur les vélos ?", "fr", "cbsa_tariff_"),
        ("How many people in Nova Scotia have a job?", "en", "statcan_indicators_"),
        ("Average salary of an electrician in Manitoba", "en", "jobbank_"),
    ],
)
def test_a_step_cue_also_opens_its_topic(question, lang, prefix):
    assert any(tool.startswith(prefix) for tool in _tools(question, lang)), question


def test_grain_exports_start_with_the_grain_commission():
    assert _tools("How much barley did Canada export to Japan?")[0] == "cgc_exports_query"
    assert _tools("Exportations de lentilles vers l'Inde", "fr")[0] == "cgc_exports_query"


# ---- Public salaries, and topics with no step for the place ---------------------------


@pytest.mark.parametrize(
    "question",
    [
        "Who is on Ontario's sunshine list?",
        "Alberta public sector salary disclosure",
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


@pytest.mark.parametrize("place", ["", "Montreal", "Halifax", "Ontario", "Nova Scotia", "Yukon"])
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


def test_development_applications_in_an_uncovered_city_get_the_fallback():
    plan = client.plan("Development applications in Montreal")
    assert _all_steps(plan)


# ---- Vehicles and road deaths ---------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "lang", "table"),
    [
        ("How many hybrid cars were sold in Manitoba?", "en", "20-10-0085"),
        ("New vehicles registered in Manitoba", "en", "20-10-0025"),
        ("Combien de camions ont été vendus en Alberta ?", "fr", "20-10-0085"),
        ("How many people died in car accidents?", "en", "13-10-0156"),
    ],
)
def test_vehicle_figures_start_with_statistics_canada(question, lang, table):
    topic = client.plan(question, lang).topics[0]
    assert topic.topic == "transport"
    assert topic.steps[0].tool == "wds_search_cubes" and table in topic.steps[0].purpose


def test_a_transit_question_gets_no_vehicle_table():
    topic = client.plan("When does the next bus leave this stop?").topics[0]
    assert topic.steps[0].tool.startswith("transit_")
    assert "wds_search_cubes" not in [s.tool for s in topic.steps]


# ---- French calls ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "Taux de chômage au Manitoba",
        "Loyer moyen à Sherbrooke",
        "Exportations vers le Japon",
        "Naissances par année",
        "une question sans sujet connu",
    ],
)
def test_a_french_plan_asks_every_tool_for_french(question):
    schemas = calls.schemas()
    steps = _all_steps(client.plan(question, "fr"))
    assert steps
    for step in steps:
        if "lang" in schemas[step.tool]["properties"]:
            assert step.call is not None and step.call.count('"lang":"fr"') == 1, step
    assert not any('"lang"' in (s.call or "") for s in _all_steps(client.plan(question)))


# Tools that match the titles of the language asked for, so that an English example in a
# French purpose finds nothing once the call says lang='fr' (read live 2026-12-26).
_ONE_LANGUAGE_SEARCHES = {
    "statcan_indicators_get_indicators",
    "statcan_census_profile_search_characteristic",
    "statcan_reference_search_documents",
    "sdmx_space_search",
}


def test_a_french_purpose_gives_french_words_to_a_tool_that_reads_one_language():
    checked = set()
    for step in (s for t in TOPICS for s in t.steps):
        examples = re.findall(r"query='([^']+)'", step.purpose)
        if step.tool in _ONE_LANGUAGE_SEARCHES and examples:
            checked.add(step.tool)
            french = to_french(step.purpose)
            assert not [e for e in examples if f"'{e}'" in french], (step.tool, french)
    assert checked == _ONE_LANGUAGE_SEARCHES


def test_every_french_call_stays_short():
    steps = [s for t in TOPICS for s in t.steps] + list(FALLBACK_STEPS)
    steps += [s for _, group in (*PROVINCES.values(), *CITIES.values()) for s in group]
    for step in steps:
        line = calls.in_french(step.tool, calls.call_for(step))
        # The CMHC data recipe is the one long line, as in tests/test_planner_calls.py.
        if step.tool != "cmhc_get_table_data":
            assert line is not None and len(line) <= calls.MAX_CALL_CHARS, (step.tool, line)


def test_the_working_route_of_a_blocked_path_is_asked_in_french(monkeypatch):
    monkeypatch.setattr(path_health, "challenged_now", lambda: frozenset({"cimt"}))
    topic = client.plan("Exportations par marchandise du SH", "fr").topics[0]
    assert topic.steps[0].tool == "wds_get_cube_metadata"
    assert json.loads(topic.steps[0].call or "") == {"product_id": "12-10-0011-01", "lang": "fr"}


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


async def test_how_many_does_not_rank(transform):
    assert search.tokenize("How many nurses, and how much?") == ["nurse", "and"]
    assert (await _found(transform, "How many nurses work in Manitoba?"))[0].startswith(
        "cihi_workforce_"
    )


def test_search_knows_every_one_province_family_of_the_planner():
    for prefix, province in client._PROVINCE_TOOLS.items():
        assert search.tool_place(f"{prefix}x") == ["p", province], prefix


async def test_another_provinces_electricity_tools_stay_behind(transform):
    found = await _found(transform, "Average price of a house in Kamloops")
    assert not [name for name in found if name.startswith("electricity_")]


@pytest.mark.parametrize(
    ("query", "tool", "scaled"),
    [
        ("Combien de mariages y a-t-il eu au Canada ?", "eurostat_compare", True),
        ("Tell us the population of Moncton", "fed_get_indicator", True),
        ("EU inflation", "eurostat_compare", False),
        ("US interest rates", "fed_get_indicator", False),
        # All in lower case, the case says nothing: the code still counts.
        ("us interest rates", "fed_get_indicator", False),
    ],
)
def test_us_and_eu_are_places_only_in_capitals(query, tool, scaled):
    assert (0 in search.place_factors(query, [tool])) is scaled


async def test_a_plain_query_reads_no_description_for_identifiers(transform, monkeypatch):
    # Reading them was two thirds of a search's time, for a result that is always empty.
    read: list[str] = []
    real = search.identifier_kinds
    monkeypatch.setattr(search, "identifier_kinds", lambda t: read.append(t.name) or real(t))
    await _found(transform, "births by province")
    assert not read
    assert "wds_get_cube_metadata" in await _found(transform, "14-10-0287 metadata")
    assert read


def test_the_page_and_the_server_share_the_capital_cues():
    from pathlib import Path

    js = (Path(__file__).parents[1] / "site" / "assets" / "site.js").read_text("utf-8")
    codes = re.search(r"for \(const code of \[(.*?)\]\) if \(!typed", js)
    assert codes is not None
    assert set(re.findall(r'"(\w+)"', codes[1])) == set(search._CAPITAL_CUES.values())


@pytest.mark.parametrize(
    "question", ["Food truck licences in Vancouver", "Permis de camion de cuisine à Montréal"]
)
def test_a_food_truck_is_not_a_transport_question(question: str) -> None:
    assert "transport" not in [topic.topic for topic in client.plan(question).topics]


@pytest.mark.parametrize(
    "question",
    [
        "Public servants pay in British Columbia",
        "How much are public servants paid in Alberta?",
        "Salary of deputy ministers in British Columbia",
        "How much do deputy ministers earn? What is their salary in Ontario?",
        "Salaire des sous-ministres en Ontario",
    ],
)
def test_a_provincial_public_pay_question_starts_with_the_pay_list(question: str) -> None:
    first = client.plan(question).topics[0]
    assert first.topic == "public_salaries"
    assert [step.tool for step in first.steps] == ["salary_summarize", "salary_search"]


@pytest.mark.parametrize(
    "question",
    [
        "How many federal public servants are there?",
        "Salary of federal deputy ministers",
        "Salary of deputy ministers in Manitoba",
        "Salary of nurses in British Columbia",
    ],
)
def test_other_pay_questions_do_not_open_the_pay_lists(question: str) -> None:
    assert "public_salaries" not in [topic.topic for topic in client.plan(question).topics]
