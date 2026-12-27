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


def _places(question: str) -> set[str]:
    return {place.place for place in client.plan(question).places}


def _topics(question: str, lang: str = "en") -> set[str]:
    return {match.topic for match in client.plan(question, lang=lang).topics}


# Places named after a French elision ("l'Alberta", "d'Edmonton"), in the official hyphenated
# form ("Terre-Neuve-et-Labrador") or abbreviated with dots and hyphens ("C.-B."). Until
# 2026-11-28 none of these named a place, so the province and city steps and the
# province-only tools (ab_economic_) were dropped from the plan.
PLACE_QUESTIONS = [
    ("Quel est le taux de chômage de l'Alberta?", {"Alberta"}),
    ("Quel est le taux de chômage en Alberta?", {"Alberta"}),
    ("PIB de l'Ontario", {"Ontario"}),
    ("Loyer moyen d'Edmonton", {"Edmonton"}),
    ("Population de Terre-Neuve-et-Labrador", {"Newfoundland and Labrador"}),
    ("Population de Terre Neuve et Labrador", {"Newfoundland and Labrador"}),
    ("Incendies de forêt en C.-B.", {"British Columbia"}),
    (
        "Taux de chômage de l'Alberta et de la Colombie-Britannique",
        {"Alberta", "British Columbia"},
    ),
    ("Population de l’Alberta", {"Alberta"}),
    ("Population d’Edmonton", {"Edmonton"}),
    ("La population qu'Edmonton a gagnée", {"Edmonton"}),
    ("Population de la Colombie Britannique", {"British Columbia"}),
    ("Loyers à Trois Rivières", {"Trois-Rivieres"}),
    ("Loyers à Trois-Rivières", {"Trois-Rivieres"}),
    ("Population de L'Île-du-Prince-Édouard", {"Prince Edward Island"}),
    ("Population de l'Ile du Prince Edouard", {"Prince Edward Island"}),
    ("Population de la Nouvelle Écosse", {"Nova Scotia"}),
    ("Population du Nouveau Brunswick", {"New Brunswick"}),
    ("Population des Territoires du Nord Ouest", {"Northwest Territories"}),
    ("Population de T.-N.-L.", {"Newfoundland and Labrador"}),
    ("Chômage à l'Î.-P.-É.", {"Prince Edward Island"}),
    ("Chômage au N.-B.", {"New Brunswick"}),
    ("Chômage en N.-É.", {"Nova Scotia"}),
    ("Population des T.N.-O.", {"Northwest Territories"}),
    ("Population de la C.-B. et de l'Alberta", {"British Columbia", "Alberta"}),
    # Two places joined by a hyphen are both named.
    ("Alberta-Saskatchewan border crossings", {"Alberta", "Saskatchewan"}),
    ("Edmonton-Calgary corridor traffic", {"Edmonton", "Calgary"}),
    # Forms that worked before keep working.
    ("Unemployment in B.C.", {"British Columbia"}),
    ("Rent in Prince Edward Island", {"Prince Edward Island"}),
    ("Alberta's population", {"Alberta"}),
    ("Loyers dans la ville de Québec", {"Quebec City"}),
    ("rent in Victoria, BC", {"Victoria", "British Columbia"}),
]


@pytest.mark.parametrize(("question", "expected"), PLACE_QUESTIONS)
def test_places_after_an_elision_or_in_hyphenated_and_dotted_forms(question, expected):
    assert _places(question) == expected
    assert {place.place for place in client.places_named(question)} == expected


@pytest.mark.parametrize(
    "question",
    [
        # A key never matches inside another word, with or without an elision.
        "Les albertains et l'ontarien",
        "Les bcn et l'abc de la peinture",
        "Le prix de la peinture et du bois de chauffage",
        "Taux de chômage de l'unité et de l'équipe",
        "Population de l'Ontarienne",
        # A bank's name and a compass quadrant are not places.
        "Toronto-Dominion Bank earnings",
        "Toronto Dominion Bank earnings",
        "Trees planted in the N.E. quadrant",
    ],
)
def test_short_place_keys_do_not_match_inside_other_words(question):
    assert _places(question) == set()


def test_alberta_after_an_elision_brings_the_alberta_dashboard():
    # The point of naming the place: province-only tools stay in the plan.
    plan = client.plan("Quel est le taux de chômage de l'Alberta?", lang="fr")
    tools = [step.tool for match in plan.topics for step in match.steps]
    assert "ab_economic_list_tables" in tools
    assert [place.place for place in plan.places] == ["Alberta"]


def test_edmonton_after_d_brings_edmonton_police_steps():
    plan = client.plan("Infractions déclarées par le Service de police d'Edmonton", lang="fr")
    tools = [step.tool for place in plan.places for step in place.steps]
    assert "eps_summarize_occurrences" in tools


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


def test_naics_question_in_both_languages_reaches_the_classification_tool():
    english = client.plan("What is the North American Industry Classification System code?")
    french = client.plan(
        "Quel est le code du Système de classification des industries de l'Amérique du Nord?",
        lang="fr",
    )
    assert english.topics
    assert french.topics


# Job vacancies are labour, not CMHC's rental vacancy; bare "home" is not housing.
@pytest.mark.parametrize(
    "question",
    [
        "How many job vacancies in Canada?",
        "job vacancy rate in BC",
        "job openings in Ontario",
        "job losses in manufacturing",
        "Combien de postes vacants au Canada?",
        "Combien d'emplois vacants au Canada?",
        "Offres d'emploi en Ontario",
        "Pertes d'emploi dans le secteur manufacturier",
    ],
)
def test_job_vacancies_openings_and_losses_are_labour_not_housing(question):
    topics = _topics(question)
    assert "labour" in topics
    assert "housing" not in topics


@pytest.mark.parametrize(
    ("question", "lang"),
    [
        ("How many job vacancies in Canada?", "en"),
        ("job openings in Ontario", "en"),
        ("Combien de postes vacants au Canada?", "fr"),
        ("Combien d'emplois vacants au Canada?", "fr"),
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


@pytest.mark.parametrize(
    "question",
    ["What is the unemployment rate in Canada?", "Taux de chômage au Canada", "Wages in Alberta"],
)
def test_other_labour_questions_do_not_get_the_vacancy_step(question):
    plan = client.plan(question)
    steps = [step for match in plan.topics for step in match.steps]
    assert not [step for step in steps if "job vacanc" in step.purpose]


@pytest.mark.parametrize(
    "question",
    [
        "What is the rental vacancy rate in Calgary?",
        "Vacancy rate for apartments in Toronto",
        "Taux d'inoccupation à Montréal",
    ],
)
def test_rental_vacancy_stays_housing(question):
    assert "housing" in _topics(question)


@pytest.mark.parametrize(
    "question",
    [
        "How many people work from home in Calgary?",
        "Number of home care workers in Ontario",
        "Nursing homes in Ontario",
        "Combien de personnes travaillent à domicile à Calgary?",
    ],
)
def test_home_alone_is_not_a_housing_cue(question):
    assert "housing" not in _topics(question)


@pytest.mark.parametrize(
    "question",
    [
        "Home prices in Hamilton",
        "Home sales in Toronto last year",
        "How many new homes were built in Ottawa?",
        "How many homes were built in Calgary in 2023?",
        "Homeowners in Alberta",
        "Home ownership rate by province",
        "Homebuyers in Vancouver",
    ],
)
def test_home_prices_sales_and_ownership_stay_housing(question):
    assert "housing" in _topics(question)


def test_work_from_home_is_labour_in_both_languages():
    assert "labour" in _topics("How many people work from home in Calgary?")
    assert "labour" in _topics("Combien de personnes font du télétravail à Calgary?")


# A French question must plan like the same English one. The plural rule used to add -s/-es
# to the last word only, so a French term whose first word or adjective pluralises
# ("tremblements de terre", "conseils tribaux") never matched.
PAIRS = [
    ("retail sales in Canada", "ventes au détail au Canada"),
    ("earthquakes in Canada", "tremblements de terre au Canada"),
    ("average weekly earnings in Canada", "rémunération hebdomadaire moyenne au Canada"),
    ("international students in Canada", "étudiants étrangers au Canada"),
    ("international students in Canada", "étudiants internationaux au Canada"),
    ("federal government spending", "dépenses du gouvernement fédéral"),
    ("tribal councils in Canada", "conseils tribaux au Canada"),
    ("city councillors in Toronto", "conseillers municipaux de Toronto"),
    ("how many job vacancies in Canada", "combien de postes vacants au Canada"),
    ("unemployment rate in Alberta", "taux de chômage de l'Alberta"),
]


@pytest.mark.parametrize(("english", "french"), PAIRS)
def test_english_and_french_questions_give_the_same_topics(english, french):
    topics = _topics(english)
    assert topics
    assert _topics(french, lang="fr") == topics
    assert _topics(french) == topics


@pytest.mark.parametrize(
    ("term", "text"),
    [
        ("conseil tribal", "conseils tribaux"),
        ("conseiller municipal", "conseillers municipaux"),
        ("tremblement de terre", "tremblements de terre"),
        ("tableau de bord", "tableaux de bord"),
        ("etudiant international", "etudiants internationaux"),
        ("reseau social", "reseaux sociaux"),
        ("bijou rare", "bijoux rares"),
        ("poste vacant", "postes vacants"),
        ("earthquake", "earthquakes"),
        ("job vacancy", "job vacancies"),
        ("retail sale", "retail sales"),
        ("policy", "policies"),
    ],
)
def test_every_word_of_a_term_may_be_plural(term, text):
    assert client._matches(term, text)


@pytest.mark.parametrize(
    ("term", "text"),
    [
        ("car", "career"),
        ("conseil tribal", "conseilstribal"),
        ("conseil tribal", "reconseil tribal"),
        ("rent", "current"),
        ("home", "homeless"),
    ],
)
def test_plural_forms_do_not_make_a_term_match_inside_another_word(term, text):
    assert not client._matches(term, text)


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
    for group, steps, caveats in _groups():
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


def test_the_nunavut_and_lobbying_steps_pass_query_to_ckan_search_datasets():
    nunavut = client.plan("Nunavut population")
    steps = [step for place in nunavut.places for step in place.steps]
    ckan = next(step for step in steps if step.tool == "ckan_search_datasets")
    assert "query='Nunavut'" in ckan.purpose
    assert "q='" not in ckan.purpose
    french = client.plan("Population du Nunavut", lang="fr")
    ckan_fr = next(
        step
        for place in french.places
        for step in place.steps
        if step.tool == "ckan_search_datasets"
    )
    assert "query='Nunavut'" in ckan_fr.purpose
    assert "q='" not in ckan_fr.purpose
    for lang, question in (("en", "lobbying in Canada"), ("fr", "lobbyistes au Canada")):
        lobbying = client.plan(question, lang=lang)
        match = next(topic for topic in lobbying.topics if topic.topic == "lobbying")
        federal = next(step for step in match.steps if step.tool == "ckan_search_datasets")
        assert "query='lobbyists registry'" in federal.purpose
        assert "q='" not in federal.purpose


# The words of a phrase join with a space or a hyphen, whichever the term or the question
# used: "work from home" is "work-from-home" and "nord-americain" is "nord americain".
@pytest.mark.parametrize(
    ("question", "topic"),
    [
        ("work-from-home in Ottawa", "labour"),
        ("job-vacancy rate in Canada", "labour"),
        ("Job-openings in Ontario", "labour"),
        ("long term care homes in Ontario", "health"),
        ("home-care workers in Ontario", "health"),
    ],
)
def test_hyphenated_and_spaced_phrases_match_the_same_topic(question, topic):
    topics = _topics(question)
    assert topic in topics
    assert "housing" not in topics


@pytest.mark.parametrize(
    "question",
    [
        "North-American Industry Classification System code for trucking",
        "Quel est le code du système de classification des industries nord américain?",
        "Quel est le code du système de classification des industries nord-américain?",
    ],
)
def test_north_american_in_any_joining_is_not_a_foreign_place(question):
    assert client.plan(question).out_of_scope is None


@pytest.mark.parametrize(
    ("term", "text"),
    [
        ("work from home", "work-from-home"),
        ("work-from-home", "work from home"),
        ("nord-americain*", "nord americains"),
        ("part-time", "part time"),
        ("job vacancy", "job-vacancies"),
    ],
)
def test_a_space_and_a_hyphen_join_the_words_of_a_term_alike(term, text):
    assert client._matches(term, text)


@pytest.mark.parametrize(
    ("term", "text"),
    [("work from home", "workfromhome"), ("job vacancy", "jobvacancy"), ("job vacancy", "job-")],
)
def test_the_joins_of_a_term_are_not_optional(term, text):
    assert not client._matches(term, text)


# Dashes and non-breaking hyphens a word processor types name the place like a hyphen.
_NON_BREAKING = chr(0x2011)
_EN_DASH = chr(0x2013)
_EM_DASH = chr(0x2014)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (f"Population de la Colombie{_NON_BREAKING}Britannique", {"British Columbia"}),
        (
            f"Population de Terre{_NON_BREAKING}Neuve{_NON_BREAKING}et{_NON_BREAKING}Labrador",
            {"Newfoundland and Labrador"},
        ),
        (f"Colombie{chr(0x2010)}Britannique", {"British Columbia"}),
        (f"Nouvelle{chr(0x2012)}Écosse", {"Nova Scotia"}),
        (f"Alberta{_EN_DASH}Saskatchewan border crossings", {"Alberta", "Saskatchewan"}),
        (f"Alberta{_EM_DASH}Saskatchewan border crossings", {"Alberta", "Saskatchewan"}),
        (f"Loyers à Trois{_NON_BREAKING}Rivières", {"Trois-Rivieres"}),
    ],
)
def test_non_breaking_hyphens_and_dashes_do_not_break_place_names(question, expected):
    assert _places(question) == expected
    assert {place.place for place in client.places_named(question)} == expected


# "N.-E." is the French abbreviation for nord-est; only the accented "N.-É." is Nova Scotia.
@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Population des quartiers du secteur N.-E. de Calgary", {"Calgary"}),
        ("Population du secteur N.-E. de Halifax", {"Halifax"}),
        ("Population de la N.E. de Calgary", {"Calgary"}),
        ("Chômage en N.-É.", {"Nova Scotia"}),
        (f"Chômage en N.-E{chr(0x301)}.", {"Nova Scotia"}),  # typed as E and a combining accent
        ("Chômage à Halifax, N.-É.", {"Halifax", "Nova Scotia"}),
    ],
)
def test_nova_scotias_dotted_code_needs_its_accent(question, expected):
    assert _places(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        "Number of home care workers in Ontario",
        "nursing home beds in Ontario",
        "retirement homes in Quebec",
        "Ontario open data on long-term care homes",
        "Nursing homes in Ontario",
        "soins à domicile au Québec",
        "foyers de soins de longue durée en Ontario",
        "Nombre de places en CHSLD au Québec",
        "maisons de retraite en Ontario",
    ],
)
def test_care_home_and_home_care_questions_are_health_not_housing(question):
    topics = _topics(question)
    assert "health" in topics
    assert "housing" not in topics


# "Delta variant", "Kingston upon Hull" and the like are not Canadian cities.
@pytest.mark.parametrize(
    "question",
    [
        "Delta variant cases in Canada",
        "Delta-variant cases in Canada",
        "Cas du variant Delta au Canada",
        "Population of Kingston upon Hull",
        "Population of Kingston-upon-Thames",
    ],
)
def test_phrases_that_hold_a_city_name_do_not_name_the_city(question):
    assert _places(question) == set()


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Population of Kingston, Ontario", {"Kingston", "Ontario"}),
        ("Cases in Delta, BC", {"Delta (BC)", "British Columbia"}),
    ],
)
def test_the_cities_themselves_are_still_named(question, expected):
    assert _places(question) == expected


# A phrase scores one hit, however many terms it holds ("home affordability" is "affordab*",
# "new homes" is "homes"): a second term for the same words counted them twice.
@pytest.mark.parametrize(
    ("question", "term"),
    [
        ("Home affordability in Ontario", "affordab"),
        ("How many new homes were built in Ottawa?", "homes"),
        ("Home prices in Hamilton", "home price"),
    ],
)
def test_housing_terms_for_one_phrase_count_one_hit(question, term):
    housing = next(match for match in client.plan(question).topics if match.topic == "housing")
    assert housing.matched_terms == [term]


def test_no_housing_term_is_covered_by_another_housing_term():
    # The general check (tests/test_planner.py) catches a term that is another's plural or
    # hyphenated spelling; this one also catches a term whose every match, singular or plural,
    # holds another term's match ("home affordability" and "affordab*"). The four pairs left
    # are meant: a housing question that names starts, shelter cost or rentals scores twice.
    housing = next(topic for topic in TOPICS if topic.key == "housing")
    covered = {
        (term, other)
        for term in housing.terms
        for other in housing.terms
        if term != other
        and any(
            client._matches(other, sample) for sample in (term.rstrip("*"), term.rstrip("*") + "s")
        )
    }
    assert covered == {
        ("housing start", "housing"),
        ("dwelling start", "dwelling"),
        ("frais de logement", "logement"),
        ("short-term rental*", "rental"),
    }
