"""Regression tests for the fifth review of plan_query: places after a French elision or in
their hyphenated and dotted forms, "North American" as a foreign place, job vacancies and
"home" as housing cues, French terms whose first word or adjective pluralises, and plan text
that names an argument a tool does not have.

Lives in tests/, not modules/planner/__tests__/: it imports the server.
"""

from __future__ import annotations

import re

import pytest

from maplestats_mcp.modules.planner import client
from maplestats_mcp.modules.planner.calls import schemas
from maplestats_mcp.modules.planner.places import CITIES, PROVINCES
from maplestats_mcp.modules.planner.topics import FALLBACK_STEPS, TOPICS
from maplestats_mcp.retired import is_retired


def _topics(question: str, lang: str = "en") -> set[str]:
    return {match.topic for match in client.plan(question, lang=lang).topics}


# "North American" (the NAICS name, the free-trade area) is not a foreign place; "American"
# alone still is. Until 2026-11-28 the English NAICS question was declared out of scope while
# the French one planned normally.
@pytest.mark.parametrize(
    "question",
    [
        "What is the North American Industry Classification System code for trucking?",
        (
            "Quel est le code du Système de classification des industries nord-américain "
            "pour le camionnage?"
        ),
        "Which North American Product Classification codes cover lumber?",
    ],
)
def test_north_american_is_not_a_foreign_place(question):
    assert client.plan(question).out_of_scope is None


@pytest.mark.parametrize(
    "question",
    [
        "What is the average American salary?",
        "Quel est le salaire américain moyen?",
        "Latin American unemployment",
    ],
)
def test_american_alone_is_still_a_foreign_place(question):
    assert client.plan(question).out_of_scope is not None


@pytest.mark.parametrize(
    ("question", "lang"),
    [
        ("How many job vacancies in Canada?", "en"),
        ("Combien de postes vacants au Canada?", "fr"),
        ("Offres d'emploi en Ontario", "fr"),
    ],
)
def test_job_vacancy_question_starts_with_the_vacancy_survey_not_the_lfs(question, lang):
    # Job vacancies come from the Job Vacancy and Wage Survey; every other labour step is
    # about the Labour Force Survey.
    plan = client.plan(question, lang=lang)
    labour = next(match for match in plan.topics if match.topic == "labour")
    first = labour.steps[0]
    assert first.tool == "wds_search_cubes"
    assert "job vacancies" in first.purpose
    assert "unemployment" not in first.purpose
    assert ("EPVS" if lang == "fr" else "JVWS") in first.purpose


# A plan purpose names an argument as `name=value`; it must be one the step's tool has, or
# one the purpose gives to another tool it names, or one a later step of the same group
# passes it on to. ckan_search_datasets takes `query`, not `q`: two plans told the model to
# pass `q=` (the Nunavut place step and the lobbying topic) until 2026-11-28.
_ARGUMENT = re.compile(r"(?<![\w.'-])([a-z][a-z0-9_]*)=")


def _groups():
    for topic in TOPICS:
        yield topic.key, topic.steps, topic.caveats
    yield "fallback", FALLBACK_STEPS, ()
    for label, steps in (*PROVINCES.values(), *CITIES.values()):
        yield label, steps, ()


def test_plan_text_names_only_arguments_the_tools_have():
    parameters = {name: set(spec.get("properties", {})) for name, spec in schemas().items()}
    unknown = []
    for group, all_steps, caveats in _groups():
        steps = [step for step in all_steps if not is_retired(step.tool)]
        group_arguments = set().union(*(parameters[step.tool] for step in steps))
        for text in [*(step.purpose for step in steps), *caveats]:
            named = {tool for tool in parameters if re.search(rf"\b{tool}\b", text)}
            allowed = group_arguments.union(*(parameters[tool] for tool in named))
            unknown += [
                (group, argument, text[:80])
                for argument in _ARGUMENT.findall(text)
                if argument not in allowed
            ]
    assert not unknown, unknown


@pytest.mark.parametrize(
    "question",
    [
        "Number of home care workers in Ontario",
        "Nursing homes in Ontario",
        "maisons de retraite en Ontario",
    ],
)
def test_care_home_and_home_care_questions_are_health_not_housing(question):
    topics = _topics(question)
    assert "health" in topics
    assert "housing" not in topics
