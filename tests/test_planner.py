"""Tests for the plan_query planner.

Lives in tests/, not modules/planner/__tests__/: it imports the server,
and the server's FileSystemProvider imports every file under modules/.
"""

from __future__ import annotations

import re

import pytest

from maplestats_mcp.modules.arcgis_hub.constants import PORTALS as ARCGIS_PORTALS
from maplestats_mcp.modules.ckan.constants import PORTALS as CKAN_PORTALS
from maplestats_mcp.modules.planner import client, topics_fr
from maplestats_mcp.modules.planner.places import (
    CITIES,
    CITY_PROVINCES,
    CITY_SHADOWS,
    PROVINCE_ALIASES,
    PROVINCES,
)
from maplestats_mcp.modules.planner.topics import (
    CROSS_BORDER_TERMS,
    FALLBACK_STEPS,
    FOREIGN_PLACES,
    FOREIGN_SHADOWS,
    TOPICS,
)
from maplestats_mcp.modules.socrata.constants import PORTALS as SOCRATA_PORTALS
from maplestats_mcp.server import mcp
from maplestats_mcp.shared.errors import InvalidInput
from tests.gis_profiles import hides, server_for


def _all_steps():
    for topic in TOPICS:
        yield from topic.steps
    yield from FALLBACK_STEPS
    for _, steps in (*PROVINCES.values(), *CITIES.values()):
        yield from steps


async def test_every_planned_tool_is_registered(profile: str):
    # The maps name every tool the planner can send a question to. Under MAPLE_GIS=0 the
    # tools the profile hides are the only ones not registered, and plan() drops their steps
    # (test_a_hidden_tool_is_never_planned, in test_gis_profile.py).
    registered = {tool.name for tool in await server_for(profile)._list_tools()}
    planned = {step.tool for step in _all_steps()}
    missing = {tool for tool in planned - registered if not hides(profile, tool)}
    assert not missing, f"plan names unregistered tools: {sorted(missing)}"


def test_every_planned_portal_exists():
    portals = {
        "ckan_search_datasets": CKAN_PORTALS,
        "arcgis_hub_search_datasets": ARCGIS_PORTALS,
        "socrata_search_datasets": SOCRATA_PORTALS,
    }
    for step in _all_steps():
        if step.tool in portals and "portal='" in step.purpose:
            key = step.purpose.split("portal='", 1)[1].split("'", 1)[0]
            assert key in portals[step.tool], (step.tool, key)


def test_cross_source_question_gets_topics_and_place():
    result = client.plan("How have rents and mortgage rates changed in Calgary since 2020?")
    assert result.topics[0].topic == "housing"
    assert [p.place for p in result.places] == ["Calgary"]
    assert result.places[0].steps[0].tool == "socrata_search_datasets"
    assert not result.fallback_steps


def test_french_question_and_accents():
    result = client.plan("Quel est le taux de chômage et le loyer moyen à Montréal ?")
    keys = {t.topic for t in result.topics}
    assert {"labour", "housing"} <= keys
    assert [p.place for p in result.places] == ["Montreal"]


def test_quebec_city_versus_province():
    city = client.plan("crime in Quebec City")
    assert [p.place for p in city.places] == ["Quebec City"]
    province = client.plan("hospital wait times in Quebec")
    assert [p.place for p in province.places] == ["Quebec"]


def test_short_terms_do_not_match_inside_words():
    # "car" must not match "career", nor "age" "average".
    result = client.plan("career average")
    assert "transport" not in {t.topic for t in result.topics}


def test_dairy_questions_in_both_languages():
    english = client.plan("butterfat price and milk quota")
    assert english.topics[0].topic == "dairy"
    assert english.topics[0].steps[0].tool == "cdc_query_market_data"
    french = client.plan("prix du beurre et gestion de l'offre")
    assert "dairy" in {t.topic for t in french.topics}


def test_no_topic_falls_back():
    result = client.plan("zebra migration")
    assert not result.topics and result.fallback_steps


def test_empty_question():
    with pytest.raises(InvalidInput):
        client.plan("  ")


def test_agriculture_routes_to_grain_and_agency_catalogues():
    result = client.plan("How much canola did Saskatchewan farmers deliver this crop year?")
    top = result.topics[0]
    assert top.topic == "agriculture"
    assert top.steps[0].tool == "cgc_weekly_query"
    french = client.plan("exportations de blé vers la Chine")
    assert "agriculture" in {t.topic for t in french.topics}


def test_animal_disease_questions_reach_the_cfia_tools():
    for question in (
        "How many farms had avian influenza in British Columbia this year?",
        "chronic wasting disease detections in Saskatchewan elk herds",
        "maladies à déclaration obligatoire chez les animaux terrestres",
        "cas de grippe aviaire au Québec",
        "influenza aviaire dans les élevages de volailles",
    ):
        result = client.plan(question)
        topic = next((t for t in result.topics if t.topic == "agriculture"), None)
        assert topic is not None, question
        tools = [s.tool for s in topic.steps]
        assert {"cfia_reportable_diseases", "cfia_avian_influenza"} <= set(tools), question
        # CKAN stays for rabies, aquatic diseases and food testing.
        ckan = [s for s in topic.steps if s.tool == "ckan_search_datasets"]
        assert "cfia-acia" in ckan[-1].purpose and "rabies" in ckan[-1].purpose


def test_committee_questions_route_to_committee_tools():
    english = client.plan("Which witnesses appeared at the finance committee meeting last week?")
    assert english.topics[0].topic == "committees"
    tools = [s.tool for s in english.topics[0].steps]
    assert tools == ["ourcommons_list_members", "ourcommons_get_member_roles"]
    # Meetings and testimony have no tool; the caveat says so.
    assert "not covered" in english.topics[0].caveats[0]
    french = client.plan("Qui a témoigné devant le comité de la santé ?")
    assert french.topics[0].topic == "committees"
    assert {"temoign", "comite"} <= set(french.topics[0].matched_terms)
    huis_clos = client.plan("réunions à huis clos du comité permanent des finances")
    assert "committees" in {t.topic for t in huis_clos.topics}


def test_typographic_apostrophes_and_ligatures():
    # The typographic apostrophe used to be dropped: "d’épargne" became "depargne".
    assert client._normalize("Compte d’épargne") == "compte d'epargne"
    assert client._normalize("Producteurs d’Œufs") == "producteurs d'oeufs"
    savings = client.plan("Quel compte d’épargne offre le meilleur taux ?")
    assert "banking" in {t.topic for t in savings.topics}
    eggs = client.plan("production d’œufs au Canada")
    assert "agriculture" in {t.topic for t in eggs.topics}
    offre = client.plan("prix du lait et gestion de l’offre")
    dairy = next(t for t in offre.topics if t.topic == "dairy")
    assert "gestion de l'offre" in dairy.matched_terms


def test_french_banking_spellings():
    for question in (
        "frais d'un compte chèque sans frais",
        "comparer les cartes de crédit au Québec",
        "forfait bancaire à la caisse populaire",
    ):
        result = client.plan(question)
        assert result.topics[0].topic == "banking", question


def test_english_possessive_still_names_the_place():
    # "Alberta's" missed Alberta until 2026-09-27 (the cross-source demo question).
    result = client.plan("Did Alberta's population boom tighten its rental market?")
    assert [p.place for p in result.places] == ["Alberta"]
    assert {t.topic for t in result.topics} >= {"housing", "population"}


def test_rate_hikes_reach_the_rates_topic():
    result = client.plan("What did the Bank of Canada's rate hikes do to new housing prices?")
    assert result.topics[0].topic == "rates"
    french = client.plan("Qu'ont fait les hausses des taux de la Banque du Canada au logement?")
    assert "rates" in {t.topic for t in french.topics}


def test_every_planner_string_has_french():
    # A step, caveat or label added in English only would show in English in a
    # French plan; fr() covers it through FR or the "search with portal=" rule.
    missing = sorted(
        {step.purpose for step in _all_steps() if topics_fr.fr(step.purpose) is None}
        | {topic.label for topic in TOPICS if topics_fr.fr(topic.label) is None}
        | {c for topic in TOPICS for c in topic.caveats if topics_fr.fr(c) is None}
        | {
            label
            for label, _ in (*PROVINCES.values(), *CITIES.values())
            if topics_fr.fr(label, place=True) is None
        }
    )
    assert not missing, missing


@pytest.mark.parametrize(
    ("question", "topic", "place"),
    [
        ("Quel est le taux de chômage à Montréal ?", "labour", "Montréal"),
        ("Loyers et mises en chantier dans la ville de Québec", "housing", "Ville de Québec"),
        ("feux de forêt en Colombie-Britannique cet été", "environment", "Colombie-Britannique"),
        ("indice des prix à la consommation en Nouvelle-Écosse", "prices", "Nouvelle-Écosse"),
        ("résultats des élections provinciales au Québec", "elections", "Québec"),
    ],
)
def test_french_plan_is_in_french(question, topic, place):
    english = client.plan(question)
    result = client.plan(question, lang="fr")
    assert result.topics[0].topic == english.topics[0].topic
    assert topic in {t.topic for t in result.topics}
    assert place in [p.place for p in result.places]
    # Same tools in the same order; only the wording changes.
    assert [s.tool for t in result.topics for s in t.steps] == [
        s.tool for t in english.topics for s in t.steps
    ]
    for match in result.topics:
        assert match.label == topics_fr.to_french(
            next(t.label for t in TOPICS if t.key == match.topic)
        )
    assert result.guidance[0].startswith("Exécutez")
    assert "search_tools" in (result.provenance.limits or "")
    assert result.provenance.reproduce.startswith("Pour obtenir")


def test_french_portal_step_and_fallback_and_scope():
    toronto = client.plan("données ouvertes de Toronto", lang="fr")
    assert toronto.places[0].steps[0].purpose == "recherche avec portal='toronto'"
    nothing = client.plan("xyzzy", lang="fr")
    assert nothing.fallback_steps[0].purpose.startswith("produits de données")
    abroad = client.plan("taux de chômage en France", lang="fr")
    assert abroad.out_of_scope is not None
    assert abroad.out_of_scope.startswith("La question porte sur")
    with pytest.raises(InvalidInput, match="ne doit pas"):
        client.plan(" ", lang="fr")


def test_english_plan_unchanged_by_default():
    result = client.plan("rents in Montreal")
    assert result.places[0].place == "Montreal"
    assert result.guidance[0].startswith("Run the steps")


def _every_term():
    for topic in TOPICS:
        groups = [topic.terms, topic.shadows, *(step.terms for step in topic.steps)]
        for term in (t for group in groups for t in group):
            yield topic.key, term
    for term in (*FOREIGN_PLACES, *CROSS_BORDER_TERMS, *FOREIGN_SHADOWS):
        yield "places", term
    for key in (*CITIES, *PROVINCES, *PROVINCE_ALIASES):
        yield "place keys", key
    for shadows in CITY_SHADOWS.values():
        for term in shadows:
            yield "city shadows", term


def test_every_term_is_written_as_the_question_is_normalized():
    # _normalize strips accents and turns "/" into a space before any term is tried,
    # so a term kept with an accent or a slash ("minéraux critiques", "gst/hst") can
    # never match; a trailing "*" marks a stem and is not part of the text.
    unmatchable = [
        (where, term)
        for where, term in _every_term()
        if client._normalize(term.rstrip("*")) != term.rstrip("*")
    ]
    assert not unmatchable, unmatchable


def test_no_topic_lists_a_term_twice_or_in_two_plural_forms():
    # Each term that matches is one hit and a topic's score is its hits, so a plural
    # listed beside its singular ("pesticide", "pesticides") counted one word twice.
    # A term's own pattern already takes an English or French plural on each of its words.
    repeated = []
    for topic in TOPICS:
        for term in topic.terms:
            if topic.terms.count(term) > 1:
                repeated.append((topic.key, term, "listed twice"))
            for other in topic.terms:
                found = client._pattern(term).search(other)
                if other != term and found and found.group(0) == other:
                    repeated.append((topic.key, term, other))
    assert not repeated, repeated


def test_every_portal_named_by_a_query_step_exists():
    # Admin-record steps (permits, licences, inspections) read a named dataset with the
    # family's query tool and may name several portals in one purpose; each must exist.
    families = {"ckan_": CKAN_PORTALS, "arcgis_hub_": ARCGIS_PORTALS, "socrata_": SOCRATA_PORTALS}
    for step in _all_steps():
        portals = next((p for prefix, p in families.items() if step.tool.startswith(prefix)), None)
        if portals is None:
            continue
        for key in re.findall(r"portal='([a-z_]+)'", step.purpose):
            assert key in portals, (step.tool, key)


@pytest.mark.parametrize(
    ("question", "absent"),
    [
        ("Work permits issued by country of citizenship", "building_permits"),
        ("Nombre de permis d'études délivrés", "building_permits"),
        ("Permis de conduire en Ontario", "building_permits"),
        ("Development permits in Edmonton", "building_permits"),
        ("Spectrum licences held by Rogers", "business_licences"),
        ("Open Government Licence terms", "business_licences"),
    ],
)
def test_other_permits_and_licences_stay_out_of_admin_topics(question, absent):
    assert absent not in {t.topic for t in client.plan(question).topics}


def test_admin_topics_in_french():
    result = client.plan("Inspections des restaurants à Montréal", lang="fr")
    topic = result.topics[0]
    assert topic.topic == "food_inspections"
    assert topic.label == "Inspections des restaurants et des établissements alimentaires"
    assert topic.steps[0].purpose.startswith("contrevenants et amendes")
    assert "portal='montreal'" in topic.steps[0].purpose
    permits = client.plan("Building permits issued in Halifax", lang="fr").topics[0]
    assert permits.label == "Permis de bâtir et construction"
    assert permits.steps[0].purpose.startswith("registres de permis d'Halifax")


@pytest.mark.parametrize(
    "question",
    [
        "How much did ESDC spend in 2023-24 and how many employees",
        (
            "Combien Emploi et Développement social Canada a-t-il dépensé en 2023-2024 et "
            "quels sont ses effectifs?"
        ),
        "How many FTEs does the Canada Revenue Agency have",
        "federal government spending by department",
    ],
)
def test_department_spending_and_headcount_go_to_gc_infobase(question: str):
    result = client.plan(question)
    assert result.topics[0].topic == "spending", [t.topic for t in result.topics]
    assert result.topics[0].steps[0].tool == "gc_infobase_list_files"


@pytest.mark.parametrize(
    "question",
    [
        "number of employees in manufacturing in Ontario",
        "average weekly earnings of employees in Alberta",
        "how much do households spend on food",
        "federal contracts by department",
    ],
)
def test_spend_and_employees_alone_do_not_mean_department_totals(question: str):
    spending = [t for t in client.plan(question).topics if t.topic == "spending"]
    assert not spending or spending[0].steps[0].tool != "gc_infobase_list_files"


@pytest.mark.parametrize(
    ("question", "french"),
    [
        ("Quel est le taux de chômage à Montréal ?", True),
        ("Combien de logements ont été mis en chantier à Québec?", True),
        ("unemployment rate in Trois-Rivières and Rivière-du-Loup", False),
        ("What is the population of La Tuque?", False),
        ("average rent in Montréal", False),
    ],
)
def test_looks_french(question: str, french: bool):
    assert client.looks_french(question) is french


async def test_plan_query_answers_a_french_question_in_french_without_lang():
    from fastmcp import Client

    async with Client(mcp) as session:
        result = await session.call_tool(
            "plan_query", {"question": "Quel est le taux de chômage à Montréal ?"}
        )
    assert result.structured_content is not None
    assert result.structured_content["provenance"]["lang"] == "fr"
    assert result.structured_content["guidance"][0].startswith("Exécutez")


async def test_plan_query_reads_a_bounded_question(monkeypatch):
    # A 1 MB question ran for minutes on the event loop and stalled the whole server.
    from maplestats_mcp.modules.planner import tools

    seen: list[str] = []
    real_plan = client.plan

    def spy(question: str, lang: str):
        seen.append(question)
        return real_plan(question, lang)

    monkeypatch.setattr(client, "plan", spy)
    plan = await tools.plan_query("rents in Calgary " * 100_000)
    assert len(seen[0]) == tools.MAX_QUESTION_CHARS
    assert plan.topics


def _topic_tools(question: str) -> list[str]:
    return [step.tool for topic in client.plan(question).topics for step in topic.steps]


def test_one_citys_tools_stay_out_of_a_plan_for_other_places():
    """Issue #265: an Edmonton and Calgary rent question was given Toronto's tools,
    and an Ottawa restaurant question started with Toronto's DineSafe."""
    rents = _topic_tools("How have rents moved in Edmonton and Calgary since 2020?")
    assert not [tool for tool in rents if tool.startswith("toronto_")]
    assert "toronto_search_dinesafe" not in _topic_tools("restaurant inspections in Ottawa")
    assert "ets_get_service_alerts" not in _topic_tools("transit alerts in Calgary")
    # The city, its province, or no place at all keep them.
    assert "ets_get_service_alerts" in _topic_tools("transit alerts in Edmonton")
    assert "toronto_summarize_short_term_rentals" in _topic_tools("short-term rentals in Ontario")
    assert "toronto_summarize_short_term_rentals" in _topic_tools("short-term rentals")


def _province_tools(question: str) -> set[str]:
    return {
        prefix
        for prefix in client._PROVINCE_TOOLS
        for tool in _topic_tools(question)
        if tool.startswith(prefix)
    }


def test_every_city_has_a_known_province():
    labels = {label for label, _ in CITIES.values()}
    assert labels == set(CITY_PROVINCES)
    assert set(CITY_PROVINCES.values()) <= {label for label, _ in PROVINCES.values()}


def test_province_tools_stay_out_of_a_plan_for_other_provinces():
    """Issue #275: "transit alerts in Calgary" listed BC Transit and DriveBC."""
    assert _province_tools("transit alerts in Calgary") == set()
    assert _province_tools("road closures in Calgary") == set()
    assert _province_tools("air quality in Toronto") == set()
    assert _province_tools("lobbyists registered in Ontario") == set()
    assert _province_tools("oil production in Saskatchewan") == set()
    assert _province_tools("wildfires in Vancouver") == {"bc_env_", "bcgw_"}
    assert _province_tools("wildfires in Ontario") == set()


def test_province_tools_stay_for_the_province_its_cities_or_no_place():
    # The province, one of its cities, or two places of which one is theirs.
    assert _province_tools("road closures in BC") == {"bc_transit_", "drivebc_"}
    assert _province_tools("transit alerts in Victoria") == {"bc_transit_", "drivebc_"}
    assert _province_tools("lobbyists registered in Vancouver") == {"bc_lobbyists_"}
    assert _province_tools("oil production in Alberta") == {"aer_", "electricity_alberta_"}
    assert _province_tools("oil production in Calgary") == {"aer_", "electricity_alberta_"}
    assert _province_tools("wildfires in Edmonton") == {"ab_wildfire_"}
    assert _province_tools("transit alerts in Calgary and Vancouver") == {
        "bc_transit_",
        "drivebc_",
    }
    # A question that names no place keeps every province's tools.
    assert _province_tools("lobbying activity") == {"bc_lobbyists_"}
    assert _province_tools("air quality") == {"ab_wildfire_", "bc_env_", "bcgw_"}


def test_a_place_without_a_known_province_keeps_province_tools(monkeypatch):
    """The filter never acts on a guess: with no province on record for Calgary, the
    question might be about anywhere, so BC Transit stays."""
    monkeypatch.setattr(
        client,
        "CITY_PROVINCES",
        {label: province for label, province in CITY_PROVINCES.items() if label != "Calgary"},
    )
    assert "bc_transit_get_stop_predictions" in _topic_tools("transit alerts in Calgary")
    assert "bc_transit_get_stop_predictions" not in _topic_tools("transit alerts in Toronto")


@pytest.mark.parametrize(
    "question",
    [
        "Is StatCan blocking scripts right now?",
        "statcan 403 cloudflare captcha on my download",
        "Statistique Canada bloque-t-il les scripts?",
    ],
)
def test_a_question_about_statcans_block_plans_the_access_check(question):
    plan = client.plan(question)
    assert "statcan_access" in {t.topic for t in plan.topics}


@pytest.mark.parametrize(
    ("question", "lang"),
    [
        ("What is the parent company of Loblaws Inc.?", "en"),
        ("Who owns Loblaws?", "en"),
        ("Subsidiaries of Royal Bank", "en"),
        ("Quelles sont les filiales de la Banque Royale?", "fr"),
        ("Quelle est la société mère de Loblaws?", "fr"),
    ],
)
def test_parents_and_subsidiaries_route_to_the_lei_tools(question, lang):
    match = next(
        t for t in client.plan(question, lang=lang).topics if t.topic == "corporate_ownership"
    )
    assert [step.tool for step in match.steps] == ["gleif_search_entities", "gleif_get_ownership"]
    assert match.caveats


def test_topics_past_the_fourth_are_named_not_dropped():
    question = (
        "How do housing starts, rents, inflation, wages, unemployment, immigration and "
        "population growth compare in Alberta and Ontario?"
    )
    result = client.plan(question)
    assert len(result.topics) == 4
    planned = {topic.topic for topic in result.topics}
    more = {topic.topic: topic for topic in result.more_topics}
    assert "immigration" in more and not planned & set(more)
    assert all(topic.tools for topic in more.values())
    french = client.plan(question, "fr")
    assert [m.topic for m in french.more_topics] == [m.topic for m in result.more_topics]
    assert [m.label for m in french.more_topics] != [m.label for m in result.more_topics]


def test_a_question_on_one_subject_has_no_more_topics():
    assert client.plan("What is the unemployment rate in Alberta?").more_topics == []
