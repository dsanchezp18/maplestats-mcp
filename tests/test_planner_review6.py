"""The planner findings of the 2026-12-26 review."""

from __future__ import annotations

import json

import pytest

from maplestats_mcp.modules.planner import client


def _steps(question: str, topic: str, lang: str = "en"):
    found = next(t for t in client.plan(question, lang).topics if t.topic == topic)
    return found.steps


def _call(steps, tool: str) -> dict:
    return json.loads(next(step.call for step in steps if step.tool == tool))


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
    assert json.loads(steps[petrinex[0]].call or "")["jurisdiction"] == jurisdiction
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
        ("What is the current population of Winnipeg?", "en"),
        ("Population actuelle de Sherbrooke", "fr"),
    ],
)
def test_a_recent_population_starts_with_the_estimates(question, lang):
    first = _steps(question, "population", lang)[0]
    assert "17-10-0148" in first.purpose and "17-10-0009" in first.purpose


# ---- The city of Québec ---------------------------------------------------------------


# ---- A question about another country ------------------------------------------------


# ---- Steps of another province or subject --------------------------------------------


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
