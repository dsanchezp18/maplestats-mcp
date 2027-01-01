"""Regression questions for plan_query: realistic English and French questions
and the first tool each plan must start with, plus checks that every planned
step can run (its required arguments are named or come from an earlier step)
and a report of the modules no plan reaches.

Lives in tests/, not modules/planner/__tests__/: it imports the server.
"""

from __future__ import annotations

import warnings

import pytest

from maplestats_mcp.catalogue import tool_enabled, tool_module
from maplestats_mcp.modules.planner import client
from maplestats_mcp.modules.planner.places import CITIES, PROVINCES
from maplestats_mcp.modules.planner.topics import FALLBACK_STEPS, TOPICS
from tests.gis_profiles import hides, server_for

# (question, expected topic, expected first tool of that topic)
QUESTIONS: list[tuple[str, str, str]] = [
    (
        "Average hourly wages by education level in Canada",
        "wages_by_education",
        "wds_get_data_from_cube_coord",
    ),
    ("What is the vacancy rate for apartments in Calgary?", "housing", "cmhc_list_categories"),
    ("Taux de chômage au Royaume-Uni", "united_kingdom", "ons_get_indicator"),
    ("Bank of Canada policy rate history", "rates", "boc_search_series"),
    ("US executive orders on Canadian goods", "us_trade_measures", "us_register_search"),
    ("Exports of lobster to the United States by province", "economy", "cimt_search_commodities"),
    # Census figures for Canada, provinces and metro areas start with the WDS 98-10 tables,
    # which answer in under a second; the census profile (33 to 47 s a request) follows
    # for what they lack. Until 2026-11-17 this one started with the profile's search.
    ("Median age in Saskatoon from the census", "population", "wds_get_data_from_cube_coord"),
    ("Latest Express Entry draw CRS cutoff", "immigration", "ircc_list_express_entry_rounds"),
    (
        "Patented medicine prices compared with other countries",
        "drug_prices",
        "pmprb_list_report_tables",
    ),
    ("Daily streamflow of the Bow River", "environment", "eccc_search_collections"),
    (
        "Main estimates for the Department of National Defence",
        "spending",
        "pbo_search_publications",
    ),
    (
        "Who donated to candidates in the 2021 federal election?",
        "elections",
        "elections_financial_returns_list_elections",
    ),
    ("Police-reported crime in Edmonton", "crime", "eps_summarize_occurrences"),
    (
        "Canada's progress on the sustainable development goals",
        "sdg",
        "statcan_sdg_search_indicators",
    ),
    # A bare productId counts only next to the word "table"; a French plural on a
    # non-final word ("tableaux complets") used to miss the topic.
    ("Get table 3610022201", "statcan_tables", "wds_search_cubes"),
    ("Ontario Energy Board SAIDI reliability by distributor", "energy", "oeb_list_datasets"),
    ("Drug product database lookup by DIN", "health_products", "hc_drug_search_products"),
    (
        "Who is registered for the simplified GST/HST?",
        "taxation",
        "cra_digital_economy_registry_search",
    ),
    (
        "Which tables did StatCan update in today's delta file?",
        "statcan_updates",
        "statcan_delta_list_files",
    ),
    (
        "Dons aux partis politiques en 2021",
        "elections",
        "elections_financial_returns_list_elections",
    ),
    ("Séismes récents en Colombie-Britannique", "environment", "earthquakes_search"),
    (
        "Business licences issued in Edmonton",
        "business_licences",
        "socrata_query_dataset_rows",
    ),
    (
        "Population of the Annex neighbourhood in Toronto in the 2016 census",
        "population",
        "toronto_get_neighbourhood_profile",
    ),
    ("Rezoning applications in Calgary", "planning_applications", "socrata_query_dataset_rows"),
    (
        "Bank of Canada Banking and Financial Statistics chartered bank assets",
        "rates",
        "boc_search_groups",
    ),
    ("Numéro d'enquête de l'EPA dans la BMDI", "survey_metadata", "statcan_surveys_search_surveys"),
]

OUT_OF_SCOPE = ["US unemployment rate", "Weather in Paris next week", "Inflation en France"]

# Modules being added or removed elsewhere: reported, never failed on.
PENDING = {
    "intl_indicators",
    "nwt_stats",
    "drivebc",
    "federal_misc",
}
# Tools that are not data sources.
# check_answer is reached through every plan's guidance, not a step.
# Not data sources: the plan's guidance names check_answer and the calc_ tools.
NOT_SOURCES = {
    "plan_query",
    # A search over the other sources, not one of its own.
    "data_search",
    "reproduce_code",
    "reproduce_workbook",
    "check_answer",
    "calc_ratio",
    "calc_rank",
    "calc_cagr",
    "calc_count_changes",
    "calc_summary",
    "calc_deflate",
    "docs_list_resources",
    "docs_read_resource",
    "docs_find_data_documentation",
    "feedback_draft_issue",
}


@pytest.mark.parametrize(("question", "topic", "first_tool"), QUESTIONS)
def test_question_routes_to_first_tool(profile: str, question: str, topic: str, first_tool: str):
    # Under MAPLE_GIS=0 a plan starts with the same tool, or never names a hidden one.
    result = client.plan(question)
    assert result.out_of_scope is None, question
    assert result.topics, question
    if hides(profile, first_tool):
        assert first_tool not in [s.tool for t in result.topics for s in t.steps], question
        return
    assert result.topics[0].topic == topic, (question, [t.topic for t in result.topics])
    assert result.topics[0].steps[0].tool == first_tool, question


@pytest.mark.parametrize("question", OUT_OF_SCOPE)
def test_foreign_questions_are_out_of_scope(question: str):
    result = client.plan(question)
    assert result.out_of_scope and not result.topics and not result.fallback_steps


@pytest.mark.parametrize(
    ("question", "topic"),
    [
        ("How many permanent residents came from India in 2025?", "immigration"),
        ("Visa processing time from Mexico", "immigration"),
        ("Canadian sanctions on Russia", "sanctions"),
    ],
)
def test_people_and_measures_between_canada_and_a_country_are_in_scope(question: str, topic: str):
    # Until 2026-12-25 naming the country was enough to refuse the question.
    result = client.plan(question)
    assert result.out_of_scope is None, question
    assert topic in {t.topic for t in result.topics}, question


def test_uk_questions_outside_the_ons_presets_stay_out_of_scope():
    for question in ("Rents in Manchester, England", "Weather in England next week"):
        assert client.plan(question).out_of_scope, question


def test_british_columbia_is_not_the_united_kingdom():
    for question in (
        "Unemployment rate in British Columbia",
        "Séismes récents en Colombie-Britannique",
    ):
        result = client.plan(question)
        assert result.out_of_scope is None
        assert "united_kingdom" not in {t.topic for t in result.topics}, question


def test_cross_border_questions_stay_in_scope():
    for question in (
        "Canadian exports to the US in 2024",
        "Compare unemployment in Canada and the US",
        "Immigrants from India by province",
        "Paris, Ontario population",
    ):
        assert client.plan(question).out_of_scope is None, question


@pytest.mark.parametrize(
    ("question", "absent"),
    [
        ("How did the House of Commons vote on the budget?", "housing"),
        ("Population on 20-10-2010 by province", "statcan_tables"),
        ("Communiqué de la Ville de Montréal sur le déneigement", "statcan_daily"),
    ],
)
def test_false_positive_terms(question: str, absent: str):
    assert absent not in {t.topic for t in client.plan(question).topics}, question


@pytest.mark.parametrize(
    "question",
    [
        "Reconcile my workbook of vectors with the published table",
        "Which table does a StatCan vector belong to?",
        "Téléchargement en bloc de Statistique Canada",
    ],
)
def test_statcan_tables_cues_still_match(question: str):
    assert "statcan_tables" in {t.topic for t in client.plan(question).topics}, question


@pytest.mark.parametrize("question", ["v41690973", "Latest values for v41690973 and v2062815"])
def test_a_bare_vector_id_starts_with_a_vector_tool(question: str):
    # The usual way to write a vector ID has no word "vector" in it.
    topic = next(t for t in client.plan(question).topics if t.topic == "statcan_tables")
    assert topic.steps[0].tool == "wds_get_series_info", question
    assert "v41690973" in topic.matched_terms


def test_a_vector_id_beside_the_word_vector_counts_once():
    # The ID is the cue; "vector" next to it adds no second, independent hit.
    topic = next(
        t
        for t in client.plan("Latest value of vector v41690973").topics
        if t.topic == "statcan_tables"
    )
    assert topic.matched_terms == ["v41690973"]


def test_statcan_tables_reports_the_cue_word_not_the_span():
    question = "I have 300 vector IDs in an Excel workbook to reconcile against the published table"
    topic = next(t for t in client.plan(question).topics if t.topic == "statcan_tables")
    assert "reconcile" in topic.matched_terms
    assert all(len(term) <= 20 for term in topic.matched_terms), topic.matched_terms


@pytest.mark.parametrize(
    ("question", "place"),
    [
        ("Wildfires in BC", "British Columbia"),
        ("Fishery jobs in NL", "Newfoundland and Labrador"),
        ("Crime in St. Catharines", "St. Catharines"),
    ],
)
def test_place_abbreviations(question: str, place: str):
    assert place in [p.place for p in client.plan(question).places], question


def test_lowercase_two_letter_words_are_not_provinces():
    places = [p.place for p in client.plan("le chômage au Québec est nu en hiver").places]
    assert "Nunavut" not in places


def test_delta_file_is_not_delta_bc():
    result = client.plan("What is in today's Delta file?")
    assert "Delta (BC)" not in [p.place for p in result.places]
    assert result.topics[0].topic == "statcan_updates"
    assert "Delta (BC)" in [p.place for p in client.plan("crime in Delta").places]


def _module(tool) -> str:
    # FileSystemProvider imports tools as "<module>[.<sub>].tools".
    parts = tool_module(tool).removeprefix("maplestats_mcp.modules.").split(".")
    return "/".join(parts[:2]) if parts[0] == "statcan" else parts[0]


def _planned_steps():
    for topic in TOPICS:
        yield topic.steps
    yield FALLBACK_STEPS
    for _, steps in (*PROVINCES.values(), *CITIES.values()):
        yield steps


async def test_every_step_names_its_required_arguments(profile: str):
    # A step can run only if each required argument is named in its purpose or
    # comes from an earlier step of the same module in the same list. Under MAPLE_GIS=0 the
    # hidden tools' steps are dropped from every plan, so they are neither run nor an
    # earlier step another step could take its arguments from.
    tools = {tool.name: tool for tool in await server_for(profile)._list_tools()}
    missing = []
    for all_steps in _planned_steps():
        # A retired tool's step is dropped from every plan too (planner/client.py).
        steps = [s for s in all_steps if not hides(profile, s.tool) and tool_enabled(s.tool)]
        modules_before: set[str] = set()
        for step in steps:
            tool = tools[step.tool]
            module = _module(tool)
            if module not in modules_before:
                for arg in tool.parameters.get("required", []):
                    if arg not in step.purpose:
                        missing.append((step.tool, arg))
            modules_before.add(module)
    assert not missing, f"steps without their required arguments: {missing}"


# The census geography module's only planner step is the boundary-maps tool, a PURE one.
# Under MAPLE_GIS=0 its three spatial-layer tools (HYBRID: deprivation index, housing need,
# road network) are left with no plan step, and search_tools is how they are found.
UNROUTED_STATS_ONLY = {"statcan/geo"}


async def test_report_unrouted_modules(profile: str):
    tools = [
        tool for tool in await server_for(profile)._list_tools() if tool.name not in NOT_SOURCES
    ]
    planned = {
        step.tool for steps in _planned_steps() for step in steps if not hides(profile, step.tool)
    }
    modules = {_module(tool) for tool in tools}
    routed = {_module(tool) for tool in tools if tool.name in planned}
    unrouted = sorted(modules - routed)
    pending = [m for m in unrouted if m.split("/")[-1] in PENDING or m in PENDING]
    if pending:
        warnings.warn(f"modules not yet in any plan (pending): {pending}", stacklevel=1)
    failing = [m for m in unrouted if m not in pending]
    expected = sorted(UNROUTED_STATS_ONLY) if profile == "stats_only" else []
    assert failing == expected, f"modules no plan reaches: {failing} (expected {expected})"


# 2026-10-16 review (M-8): planner term data -------------------------------------------


def _topic_keys(question: str) -> set[str]:
    return {t.topic for t in client.plan(question).topics}


def _place_names(question: str) -> list[str]:
    return [p.place for p in client.plan(question).places]


@pytest.mark.parametrize(
    "question",
    [
        "rents or interest rates",
        "Quebec or Ontario population",
        "Employment or unemployment in Alberta",
    ],
)
def test_the_conjunction_or_is_not_a_mineral(question: str):
    assert "minerals" not in _topic_keys(question), question


@pytest.mark.parametrize(
    ("question", "topic", "terms"),
    [
        ("Pesticides registered for canola", "pesticides", ["pesticide"]),
        ("Where are the mines in Ontario?", "minerals", ["mine"]),
        ("Registered charities in Manitoba", "taxation", ["registered charity"]),
    ],
)
def test_a_plural_is_one_hit_not_two(question: str, topic: str, terms: list[str]):
    # The singular's own pattern already matches the plural; a second entry for the
    # plural counted one word twice and put its topic ahead of the others.
    match = next(t for t in client.plan(question).topics if t.topic == topic)
    assert match.matched_terms == terms


@pytest.mark.parametrize(
    "question",
    [
        "canola yield in Saskatchewan",
        "Wheat yield per hectare",
        "Crop yield per hectare in Alberta",
    ],
)
def test_a_crop_yield_is_agriculture_not_rates(question: str):
    assert client.plan(question).topics[0].topic == "agriculture", question


def test_dollar_amounts_are_not_rates():
    question = "How many dollars did the federal government spend on defence?"
    assert "rates" not in _topic_keys(question)


@pytest.mark.parametrize(
    "question",
    [
        "Bond yield on 10-year Government of Canada bonds",
        "US dollar to Canadian dollar in 2024",
        "Cours du dollar américain",
    ],
)
def test_rates_questions_still_reach_rates(question: str):
    assert client.plan(question).topics[0].topic == "rates", question


@pytest.mark.parametrize(
    ("question", "term"),
    [("Who is registered for the simplified GST/HST?", "gst hst"), ("TPS/TVH inscrits", "tps tvh")],
)
def test_terms_with_a_slash_match_after_normalization(question: str, term: str):
    taxation = next(t for t in client.plan(question).topics if t.topic == "taxation")
    assert taxation.matched_terms == [term]


@pytest.mark.parametrize(
    ("question", "country"),
    [
        ("London, England population", "england"),
        ("Rents in London, UK", "UK"),
        ("Housing in Victoria, Australia", "australia"),
    ],
)
def test_a_shared_city_name_beside_a_foreign_place_is_out_of_scope(question: str, country: str):
    # "london" and "victoria" are Canadian aliases, so the foreign check was skipped
    # and an Ontario or BC portal was attached.
    result = client.plan(question)
    assert result.out_of_scope and country in result.out_of_scope, question
    assert not result.places and not result.topics and not result.fallback_steps


@pytest.mark.parametrize(
    ("question", "places"),
    [
        ("London, Ontario unemployment rate", ["London (Ontario)", "Ontario"]),
        ("Population of London", ["London (Ontario)"]),
        ("Paris, Ontario population", ["Ontario"]),
    ],
)
def test_shared_city_names_stay_canadian_without_a_foreign_place(question: str, places: list[str]):
    assert client.plan(question).out_of_scope is None, question
    assert _place_names(question) == places


def test_a_shared_city_name_beside_a_foreign_place_attaches_no_portal_when_in_scope():
    # Crossing the border keeps the question in scope, but London is England's.
    result = client.plan("Canadian exports to London, England")
    assert result.out_of_scope is None
    assert result.places == []
    assert "economy" in {t.topic for t in result.topics}


def test_dotted_province_codes_name_the_province():
    # "N.B." and "B.C." are the same codes as "NB" and "BC"; lower-case "n.b." is not.
    assert "New Brunswick" in _place_names("Housing starts in N.B. last year")
    assert "New Brunswick" in _place_names("Housing starts in NB")
    assert "New Brunswick" in _place_names("Housing starts in New Brunswick")
    assert "New Brunswick" not in _place_names("n.b. housing starts")
    assert "British Columbia" in _place_names("Rents in B.C. cities")


def test_exam_gap_steps_name_their_tables():
    # The step that leads must carry the table or query the exam agents lacked.
    cases = {
        "Compare price levels across Canadian cities": "18-10-0003-01",
        "Bank of Canada core inflation CPI-median": "CPI_MEDIAN",
        "IMDB survey id for the EICS": "4428 EICS",
    }
    for question, needle in cases.items():
        steps = [s for t in client.plan(question).topics for s in t.steps]
        assert any(needle in s.purpose for s in steps), (question, steps)


@pytest.mark.parametrize(
    "question",
    ["What is the unemployment rate?", "Bank of Canada policy rate history"],
)
def test_definition_and_bfs_steps_do_not_lead_plain_questions(question: str):
    first = client.plan(question).topics[0].steps[0]
    assert first.tool not in ("statcan_reference_search_documents", "boc_search_groups")
