"""The planner findings of the 2026-12-26 review."""

from __future__ import annotations

import json

import pytest

from maplestats_mcp.modules.answer_check.client import _asked_places
from maplestats_mcp.modules.planner import client


def _steps(question: str, topic: str, lang: str = "en"):
    found = next(t for t in client.plan(question, lang).topics if t.topic == topic)
    return found.steps


def _call(steps, tool: str) -> dict:
    return json.loads(next(step.call for step in steps if step.tool == tool))


def _places(question: str) -> list[tuple[str, str]]:
    return [(p.place, p.kind) for p in client.places_named(question)]


# ---- Oil and electricity of another province ----------------------------------------


@pytest.mark.parametrize(
    ("question", "lang", "jurisdiction"),
    [
        ("Oil production in Saskatchewan", "en", "SK"),
        ("Production de pétrole en Saskatchewan", "fr", "SK"),
        ("Oil production in Alberta", "en", "AB"),
    ],
)
def test_petrinex_reads_the_province_the_question_names(question, lang, jurisdiction):
    steps = _steps(question, "energy", lang)
    petrinex = [i for i, s in enumerate(steps) if s.tool == "petrinex_summarize_production"]
    assert len(petrinex) == 1 and petrinex[0] <= 1
    assert json.loads(steps[petrinex[0]].call or "") == {"jurisdiction": jurisdiction}
    others = ("oeb_", "electricity_ontario_", "electricity_quebec_")
    assert not [s.tool for s in steps if s.tool.startswith(others)]


def test_electricity_steps_stay_for_their_own_province_and_for_no_place():
    ontario = {s.tool for s in _steps("Electricity demand in Ottawa", "energy")}
    assert "electricity_ontario_get_hourly_demand" in ontario
    assert "electricity_quebec_get_demand" not in ontario
    anywhere = {s.tool for s in _steps("Electricity demand", "energy")}
    assert {"electricity_ontario_get_hourly_demand", "electricity_quebec_get_demand"} <= anywhere


# ---- Population after the census ----------------------------------------------------


@pytest.mark.parametrize(
    ("question", "lang"),
    [
        ("Population of Calgary in 2024", "en"),
        ("Population of Halifax in 2023", "en"),
        ("What is the current population of Winnipeg?", "en"),
        ("Population de Montréal en 2024", "fr"),
        ("Population actuelle de Sherbrooke", "fr"),
    ],
)
def test_a_recent_population_starts_with_the_estimates(question, lang):
    first = _steps(question, "population", lang)[0]
    assert "17-10-0148" in first.purpose and "17-10-0009" in first.purpose


@pytest.mark.parametrize(
    "question",
    [
        "Population of Calgary",
        "Population of Calgary in 2021",
        "Population and income in the current census for Calgary",
        "Median household income in Calgary in 2024",
        "Revenu de la population active en 2024",
    ],
)
def test_other_population_questions_keep_the_census_first(question):
    assert "17-10-0148" not in _steps(question, "population")[0].purpose


# ---- The city of Québec ---------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "Quel est le taux de chômage à Québec ?",
        "À Québec, quel est le loyer moyen ?",
        "Population de la RMR de Québec",
        "Le chômage dans la région de Québec",
        "Le chômage dans la région métropolitaine de Québec",
        "Loyer moyen dans la ville de Québec",
        "Average rent in Quebec City",
    ],
)
def test_the_city_of_quebec_is_read_as_the_city(question):
    assert _places(question) == [("Quebec City", "city")]
    # check_answer reads its places the same way.
    assert _asked_places(question) == [("Quebec City", "city")]


@pytest.mark.parametrize(
    "question",
    [
        "Taux de chômage au Québec",
        "La population du Québec",
        "Le Québec compte combien d'habitants ?",
        "Les régions du Québec",
        "Is Hydro a Quebec company?",
        "Unemployment in Quebec",
    ],
)
def test_the_province_of_quebec_stays_the_province(question):
    assert _places(question) == [("Quebec", "province")]


def test_the_city_and_the_province_can_both_be_named():
    named = _places("Le chômage à Québec et dans le reste du Québec")
    assert named == [("Quebec City", "city"), ("Quebec", "province")]


# ---- A question about another country ------------------------------------------------


def test_the_refusal_points_to_the_international_tools():
    english = client.plan("GDP per capita in Japan").out_of_scope or ""
    french = client.plan("Taux de chômage en France", "fr").out_of_scope or ""
    assert "search_tools" in english and "Eurostat" in english
    assert "search_tools" in french and "Eurostat" in french
    assert "only, so no plan" not in english and "ne contient que" not in french


# ---- Steps of another province or subject --------------------------------------------


@pytest.mark.parametrize(
    "question", ["Wildfires burning in Manitoba now", "Feux de forêt au Québec en ce moment"]
)
def test_bc_wildfires_are_for_british_columbia(question):
    tools = {s.tool for s in _steps(question, "environment")}
    assert "bcgw_get_active_wildfires" not in tools


def test_bc_wildfires_stay_for_british_columbia():
    tools = {s.tool for s in _steps("Wildfires in Kelowna now", "environment")}
    assert "bcgw_get_active_wildfires" in tools


def test_forest_fires_are_not_municipal_finances():
    topics = [t.topic for t in client.plan("Forest fires in Ontario this summer").topics]
    assert "spending" not in topics
    steps = _steps("Police costs in the FIR", "spending")
    assert steps[0].tool == "on_fir_search_lines"


@pytest.mark.parametrize(
    "question", ["Prix des maisons à Trois-Rivières", "Loyer moyen à Rivière-du-Loup"]
)
def test_a_town_named_for_a_river_is_no_weather_question(question):
    assert "environment" not in [t.topic for t in client.plan(question, "fr").topics]
    river = client.plan("Débit de la rivière à Trois-Rivières", "fr")
    assert "environment" in [t.topic for t in river.topics]


# ---- Housing starts, and CMHC's names in French ----------------------------------------


def test_national_starts_begin_with_the_all_areas_table():
    steps = _steps("Housing starts in Canada, seasonally adjusted annual rate", "housing")
    assert _call(steps[:1], "wds_get_data_from_cube_coord")["product_id"] == "34-10-0158"
    assert "10,000" in steps[0].purpose
    data = _call(steps, "cmhc_get_table_data")
    assert data["category_level_2"] == "Starts (SAAR)" and data["column_field"] == "8"
    assert (data["geography_type"], data["geography_id"]) == ("Country", "1")


def test_a_city_or_a_province_gets_its_own_starts_call():
    city = _steps("Housing starts in Toronto, seasonally adjusted annual rate", "housing")
    assert "34-10-0158" not in "".join(step.call or "" for step in city)
    # CMHC's portal has no annual-rate table for a metropolitan area.
    data = _call(city, "cmhc_get_table_data")
    assert data["category_level_2"] == "Starts (Actual)" and data["geography_type"] == "CMA"
    province = _steps("Housing starts in Alberta", "housing")
    assert "34-10-0158" in (province[0].call or "")
    assert _call(province, "cmhc_get_table_options")["geography_type"] == "Province"


def test_a_rent_question_keeps_the_rent_call_and_no_starts_step():
    steps = _steps("Average rent in Halifax", "housing")
    assert _call(steps, "cmhc_get_table_data")["category_level_2"] == "Average Rent ($)"
    assert "34-10-0158" not in "".join(step.call or "" for step in steps)


@pytest.mark.parametrize(
    ("question", "names"),
    [
        ("Loyer moyen à Montréal", ("Marché locatif primaire", "Loyer moyen ($)")),
        (
            "Mises en chantier à Montréal",
            ("Marché du neuf", "Mises en chantier d’habitations (données réelles)"),
        ),
        (
            "Mises en chantier au Canada, taux annuel désaisonnalisé",
            ("Marché du neuf", "Mises en chantier d’habitations (DDA)"),
        ),
    ],
)
def test_a_french_plan_calls_cmhc_by_its_french_names(question, names):
    steps = _steps(question, "housing", "fr")
    for tool in ("cmhc_get_table_options", "cmhc_get_table_data"):
        call = _call(steps, tool)
        assert (call["category_level_1"], call["category_level_2"]) == names
        assert call["lang"] == "fr"
