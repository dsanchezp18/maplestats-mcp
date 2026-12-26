"""Regression questions for plan_query: realistic English and French questions
and the first tool each plan must start with, plus checks that every planned
step can run (its required arguments are named or come from an earlier step)
and a report of the modules no plan reaches.

Lives in tests/, not modules/planner/__tests__/: it imports the server.
"""

from __future__ import annotations

import warnings

import pytest

from maplestats_mcp.catalogue import tool_module
from maplestats_mcp.modules.planner import client
from maplestats_mcp.modules.planner.places import CITIES, PROVINCES
from maplestats_mcp.modules.planner.topics import FALLBACK_STEPS, TOPICS
from tests.gis_profiles import hides, server_for

# (question, expected topic, expected first tool of that topic)
QUESTIONS: list[tuple[str, str, str]] = [
    ("What is the vacancy rate for apartments in Calgary?", "housing", "cmhc_list_categories"),
    ("How many housing starts were there in Toronto last year?", "housing", "cmhc_list_categories"),
    ("Average rent for a two-bedroom in Vancouver", "housing", "cmhc_list_categories"),
    # United Kingdom comparators (ONS), 2026-11-08.
    ("UK inflation rate", "united_kingdom", "ons_get_indicator"),
    ("Unemployment rate in the United Kingdom", "united_kingdom", "ons_get_indicator"),
    ("Taux de chômage au Royaume-Uni", "united_kingdom", "ons_get_indicator"),
    ("How have new house prices changed since 2020?", "housing", "wds_search_cubes"),
    # Since 2026-10-27 building permits are their own topic; Halifax's permit layer comes
    # first because the question names the city.
    (
        "Building permits issued in Halifax",
        "building_permits",
        "arcgis_hub_query_feature_layer",
    ),
    ("What was the inflation rate last month?", "prices", "statcan_indicators_get_indicators"),
    ("What is the unemployment rate in Alberta?", "labour", "ab_economic_list_tables"),
    ("Employment by occupation in Canada", "labour", "rdaas_search_classifications"),
    ("Bank of Canada policy rate history", "rates", "boc_search_series"),
    ("USD to CAD exchange rate in 2024", "rates", "boc_search_series"),
    ("US 10-year Treasury yield", "united_states", "fed_get_indicator"),
    ("US federal funds rate", "united_states", "fed_get_indicator"),
    # US measures on trade (Federal Register), 2026-12-23.
    ("What U.S. tariffs apply to Canadian steel?", "us_trade_measures", "us_register_search"),
    ("US executive orders on Canadian goods", "us_trade_measures", "us_register_search"),
    (
        "Quels décrets présidentiels américains visent le Canada ?",
        "us_trade_measures",
        "us_register_search",
    ),
    ("US softwood lumber duties", "us_trade_measures", "us_register_search"),
    ("US antidumping notices about Canada", "us_trade_measures", "us_register_search"),
    ("ECB deposit facility rate compared with Canada", "international", "ecb_get_indicator"),
    ("Canada's GDP growth in the last quarter", "economy", "statcan_daily_get_releases"),
    ("Exports of lobster to the United States by province", "economy", "cimt_search_commodities"),
    ("Lobster landings in Nova Scotia in 2024", "fisheries", "dfo_landings_get_landings"),
    ("How much wheat did Canada export to China in 2023?", "agriculture", "cgc_exports_query"),
    ("interprovincial trade flows between provinces", "economy", "sdmx_space_search"),
    ("Population estimates for Nova Scotia", "population", "wds_search_cubes"),
    # Census figures for Canada, provinces and metro areas start with the WDS 98-10 tables,
    # which answer in under a second; the census profile (33 to 47 s a request) follows
    # for what they lack. Until 2026-11-17 this one started with the profile's search.
    ("Median age in Saskatoon from the census", "population", "wds_get_data_from_cube_coord"),
    (
        "Compare Kelowna's household income with BC and Canada",
        "population",
        "wds_get_data_from_cube_coord",
    ),
    ("Population density of Kelowna", "population", "wds_get_data_from_cube_coord"),
    (
        "Median monthly shelter cost for renters in Halifax",
        "housing",
        "wds_get_data_from_cube_coord",
    ),
    ("How many study permits were issued in 2024?", "immigration", "ircc_monthly_list_tables"),
    ("Latest Express Entry draw CRS cutoff", "immigration", "ircc_list_express_entry_rounds"),
    ("Emergency department wait times in Quebec", "health", "cihi_search_indicators"),
    (
        "How many registered nurses are there in Alberta?",
        "health_workforce",
        "cihi_workforce_list_workbooks",
    ),
    (
        "Physicians per 100,000 population by province",
        "health_workforce",
        "cihi_workforce_get_table",
    ),
    (
        "Nombre de médecins de famille par province",
        "health_workforce",
        "cihi_workforce_list_workbooks",
    ),
    ("Opioid overdose deaths in BC", "public_health", "phac_infobase_list_datasets"),
    (
        "Patented medicine prices compared with other countries",
        "drug_prices",
        "pmprb_list_report_tables",
    ),
    ("Earthquakes near Vancouver Island this year", "environment", "earthquakes_search"),
    ("Tide times at Halifax harbour", "environment", "dfo_iwls_search_stations"),
    (
        "How many wildfires are burning in Alberta right now?",
        "environment",
        "ab_wildfire_summarize_fires",
    ),
    ("Air quality in Montreal today", "environment", "eccc_search_collections"),
    ("Daily streamflow of the Bow River", "environment", "eccc_search_collections"),
    ("Ontario electricity prices yesterday", "energy", "electricity_ontario_get_prices"),
    ("Alberta electricity prices yesterday", "energy", "electricity_alberta_get_pool_price"),
    ("Oil production in Alberta in 2023", "energy", "aer_get_production_volumes_link"),
    ("Pipeline throughput on Trans Mountain", "energy", "cer_list_datasets"),
    (
        "Main estimates for the Department of National Defence",
        "spending",
        "pbo_search_publications",
    ),
    ("Who is my MP for postal code K1A 0A6?", "representatives", "represent_lookup_postcode"),
    ("Who are the ministers in the federal cabinet?", "representatives", "ourcommons_get_ministry"),
    (
        "Party standings in the House of Commons",
        "representatives",
        "ourcommons_get_party_standings",
    ),
    ("Who is the mayor of Winnipeg?", "representatives", "represent_search_representatives"),
    ("How did the Senate vote on Bill C-69?", "legislation", "senate_list_votes"),
    (
        "Who donated to candidates in the 2021 federal election?",
        "elections",
        "elections_financial_returns_list_elections",
    ),
    (
        "Saskatchewan provincial election results by riding",
        "elections",
        "elections_provincial_get_results",
    ),
    ("Is there a recall on my 2019 Honda Civic?", "recalls", "tc_recalls_search"),
    ("Food recalls for listeria this year", "recalls", "recalls_search"),
    ("Bus schedule at a stop in Ottawa", "transport", "transit_list_agencies"),
    ("Police-reported crime in Edmonton", "crime", "eps_summarize_occurrences"),
    (
        "Mergers reviewed by the Competition Bureau in 2024",
        "competition",
        "competition_bureau_search_mergers",
    ),
    ("Patents held by Shopify", "ip", "ised_ip_horizons_search_patents"),
    ("Lobbyists registered in British Columbia", "lobbying", "bc_lobbyists_search_registrations"),
    ("Greenhouse gas emissions by province", "emissions", "sdmx_space_search"),
    (
        "Canada's progress on the sustainable development goals",
        "sdg",
        "statcan_sdg_search_indicators",
    ),
    ("Quality of life indicators", "sdg", "sdmx_space_list_flows"),
    # Whole tables and vector IDs (2026-10-14): a plan for reconciling a workbook of
    # vectors against a published table once held only Alberta portals.
    (
        "Download the full table 36-10-0222 as a CSV",
        "statcan_tables",
        "wds_get_full_table_download",
    ),
    (
        (
            "I have a workbook of vector IDs and want to reconcile it with the published "
            "StatCan table 36-10-0222 for 1981 to 2024"
        ),
        "statcan_tables",
        "wds_get_full_table_download",
    ),
    ("Which table does a StatCan vector belong to?", "statcan_tables", "wds_get_series_info"),
    (
        "Télécharger le tableau complet 36-10-0222 en CSV",
        "statcan_tables",
        "wds_get_full_table_download",
    ),
    # A bare productId counts only next to the word "table"; a French plural on a
    # non-final word ("tableaux complets") used to miss the topic.
    ("Get table 3610022201", "statcan_tables", "wds_search_cubes"),
    ("Download table 14100287", "statcan_tables", "wds_get_full_table_download"),
    (
        "Je veux télécharger les tableaux complets du PIB",
        "statcan_tables",
        "wds_get_full_table_download",
    ),
    ("List of hospitals in Manitoba", "facilities", "statcan_lode_list_databases"),
    ("Forest harvest volumes by province", "forestry", "nfd_list_tables"),
    ("Ontario Energy Board SAIDI reliability by distributor", "energy", "oeb_list_datasets"),
    ("Regulated Price Plan time-of-use rates", "energy", "oeb_rates"),
    ("Air Quality Health Index in Kelowna", "environment", "bc_env_get_aqhi"),
    ("Groundwater levels in British Columbia", "environment", "bc_env_list_wells"),
    ("NPRI releases by facility in Alberta", "emissions", "eccc_datamart_npri_facilities"),
    ("Greenhouse gas large emitter facilities", "emissions", "eccc_datamart_ghgrp_facilities"),
    ("Drug product database lookup by DIN", "health_products", "hc_drug_search_products"),
    (
        "Side effects reported to Canada Vigilance",
        "health_products",
        "hc_vigilance_search_reactions",
    ),
    ("CRA T1 General personal income tax return statistics", "taxation", "ckan_search_datasets"),
    ("T1 final statistics by tax year", "taxation", "ckan_search_datasets"),
    (
        "Statistiques de l'Agence du revenu du Canada sur les déclarations de revenus",
        "taxation",
        "ckan_search_datasets",
    ),
    (
        "Who is registered for the simplified GST/HST?",
        "taxation",
        "cra_digital_economy_registry_search",
    ),
    ("Credit cards with no annual fee in Ontario", "banking", "fcac_search_credit_cards"),
    ("Milk production by province and butterfat quota", "dairy", "cdc_query_market_data"),
    ("Canola deliveries this crop year", "agriculture", "cgc_weekly_query"),
    ("Avian influenza outbreaks in BC poultry farms", "agriculture", "cfia_avian_influenza"),
    (
        "Which tables did StatCan update in today's delta file?",
        "statcan_updates",
        "statcan_delta_list_files",
    ),
    (
        "Show me the Note to readers for the latest LFS release",
        "statcan_daily",
        "statcan_daily_get_releases",
    ),
    (
        "Note aux lecteurs du communiqué de Statistique Canada sur le PIB",
        "statcan_daily",
        "statcan_daily_get_releases",
    ),
    ("Taux de chômage au Québec", "labour", "statcan_indicators_get_indicators"),
    ("Prix des loyers à Montréal", "housing", "cmhc_list_categories"),
    ("Prévisions météo pour Ottawa demain", "environment", "eccc_search_collections"),
    (
        "Dons aux partis politiques en 2021",
        "elections",
        "elections_financial_returns_list_elections",
    ),
    ("Émissions de gaz à effet de serre par province", "emissions", "sdmx_space_search"),
    ("Nombre de permis d'études délivrés", "immigration", "ircc_monthly_list_tables"),
    ("Mises en chantier à Gatineau", "housing", "cmhc_list_categories"),
    (
        "Résultats des élections provinciales au Québec",
        "elections",
        "elections_provincial_get_results",
    ),
    ("Séismes récents en Colombie-Britannique", "environment", "earthquakes_search"),
    ("Qui est le ministre des Finances ?", "representatives", "ourcommons_get_ministry"),
    # Permits, licences, inspections and planning applications, 2026-10-27.
    ("Value of building permits by province", "building_permits", "wds_get_cube_metadata"),
    (
        "Calgary building permits issued this year",
        "building_permits",
        "calgary_summarize_building_permits",
    ),
    ("Permis de bâtir délivrés à Montréal", "building_permits", "ckan_datastore_search"),
    ("Valeur des permis de construction par province", "building_permits", "wds_get_cube_metadata"),
    (
        "Business licences issued in Edmonton",
        "business_licences",
        "socrata_query_dataset_rows",
    ),
    (
        "Licences d'entreprise à Vancouver",
        "business_licences",
        "opendatasoft_vancouver_query_records",
    ),
    ("Restaurant inspections in Toronto", "food_inspections", "toronto_search_dinesafe"),
    (
        "Which Toronto wards have the worst RentSafeTO apartment building scores?",
        "housing",
        "toronto_summarize_apartment_scores",
    ),
    (
        "How many Airbnb short-term rentals are registered in Toronto by ward?",
        "housing",
        "toronto_summarize_short_term_rentals",
    ),
    (
        "Population of the Annex neighbourhood in Toronto in the 2016 census",
        "population",
        "toronto_get_neighbourhood_profile",
    ),
    ("How many housing starts were there in Toronto last year?", "housing", "cmhc_list_categories"),
    (
        "Restaurant inspection results in Surrey",
        "food_inspections",
        "arcgis_hub_query_feature_layer",
    ),
    ("Inspections des restaurants à Montréal", "food_inspections", "ckan_datastore_search"),
    (
        "Development applications in Mississauga",
        "planning_applications",
        "arcgis_hub_query_feature_layer",
    ),
    ("Rezoning applications in Calgary", "planning_applications", "socrata_query_dataset_rows"),
    (
        "Demandes de changement de zonage à Toronto",
        "planning_applications",
        "ckan_datastore_search",
    ),
    # Economic-statistician exam gaps, 2026-11-09: each step now leads its plan.
    ("Latest CPI-trim and CPI-common", "prices", "boc_search_series"),
    ("Compare price levels across Canadian cities", "prices", "wds_search_cubes"),
    ("Inter-city index of retail price differentials", "prices", "wds_search_cubes"),
    (
        "How does StatCan use hedonic adjustment in price indexes?",
        "prices",
        "statcan_reference_search_documents",
    ),
    (
        "Bank of Canada Banking and Financial Statistics chartered bank assets",
        "rates",
        "boc_search_groups",
    ),
    (
        "Labour Force Survey definition of involuntary part-time",
        "labour",
        "statcan_reference_search_documents",
    ),
    ("IMDB survey id for the IPPI", "survey_metadata", "statcan_surveys_search_surveys"),
    ("Inflation fondamentale IPC-tronq et IPC-méd", "prices", "boc_search_series"),
    ("Écarts de prix entre les villes", "prices", "wds_search_cubes"),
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
    "reproduce_code",
    "reproduce_workbook",
    "check_answer",
    "calc_ratio",
    "calc_rank",
    "calc_cagr",
    "calc_count_changes",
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


def test_sixty_questions_cover_both_languages():
    assert len(QUESTIONS) >= 60


@pytest.mark.parametrize("question", OUT_OF_SCOPE)
def test_foreign_questions_are_out_of_scope(question: str):
    result = client.plan(question)
    assert result.out_of_scope and not result.topics and not result.fallback_steps


@pytest.mark.parametrize(
    ("question", "topic"),
    [
        ("How many permanent residents came from India in 2025?", "immigration"),
        ("Study permits issued to students from China", "immigration"),
        ("Résidents permanents venus de France", "immigration"),
        ("Visa processing time from Mexico", "immigration"),
        ("Refugee claims from Mexico", "refugee_claims"),
        ("Demandes d'asile du Mexique", "refugee_claims"),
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
        ("Population estimates by province", "spending"),
        ("StatCan release schedule for next week", "transport"),
        ("Greenhouse gas emissions from transport", "energy"),
        ("Patented medicine prices", "ip"),
        ("Don Valley traffic collisions", "elections"),
        ("Nuclear fusion research funding", "competition"),
        ("Food safety recall for peanut butter", "transport"),
        ("Product safety recalls on toys", "crime"),
        # statcan_tables (2026-10-14): "reconcile" and "vector" have other senses, and a
        # dd-mm-yyyy date has the shape of a table number.
        ("Truth and Reconciliation Commission calls to action", "statcan_tables"),
        ("Bank reconciliation for charities in BC", "statcan_tables"),
        ("Rapprochement entre le Canada et la France", "statcan_tables"),
        ("Lyme disease and other vector-borne diseases in Ontario", "statcan_tables"),
        ("Mosquito vector control programs in Manitoba", "statcan_tables"),
        ("maladies à vecteur comme la maladie de Lyme au Québec", "statcan_tables"),
        ("Elections held on 15-01-2024 in Ontario", "statcan_tables"),
        ("Immigrants who arrived 01-15-2023 by province", "statcan_tables"),
        ("Elections on 10-10-2023 in Ontario", "statcan_tables"),
        ("Births registered on 12-25-2023", "statcan_tables"),
        ("Population on 20-10-2010 by province", "statcan_tables"),
        ("Télécharger les données sur le logement à Montréal", "statcan_tables"),
        # 2026-10-16 review: a bare "vector" was a disease carrier or a GIS format, and a
        # table, series or spreadsheet near "reconcile" did not make it data work.
        ("Lyme disease tick vectors in Ontario", "statcan_tables"),
        ("Mosquito vectors of West Nile virus in Manitoba", "statcan_tables"),
        ("Maladies transmises par les vecteurs au Québec", "statcan_tables"),
        ("A table of vector-borne diseases by province", "statcan_tables"),
        ("Where can I get vector GIS data for Toronto neighbourhoods?", "statcan_tables"),
        ("Download vector boundary files for census divisions", "statcan_tables"),
        ("Reconciliation with First Nations: table of land claims", "statcan_tables"),
        ("Rapprochement des partis au Québec selon les séries de sondages", "statcan_tables"),
        ("Reconcile my household budget spreadsheet with CPI inflation", "statcan_tables"),
        ("V8 engine sales in Canada", "statcan_tables"),
        # A CSV or bulk download from a city or province is that portal's data.
        ("CSV download of Toronto building permits", "statcan_tables"),
        ("Bulk data on Calgary property assessments", "statcan_tables"),
        ("Téléchargement CSV des permis de bâtir de Montréal", "statcan_tables"),
        ("Bulk download of Ontario open data", "statcan_tables"),
        # statcan_daily (2026-11-04): "the daily", "le quotidien", press releases and
        # communiqués are mostly not StatCan's bulletin.
        ("What was the daily average temperature in Calgary?", "statcan_daily"),
        ("Le coût du panier d'épicerie dans le quotidien des familles", "statcan_daily"),
        ("Calgary police press release on impaired driving", "statcan_daily"),
        ("Communiqué de la Ville de Montréal sur le déneigement", "statcan_daily"),
    ],
)
def test_false_positive_terms(question: str, absent: str):
    assert absent not in {t.topic for t in client.plan(question).topics}, question


@pytest.mark.parametrize(
    "question",
    [
        "Reconcile my workbook of vectors with the published table",
        "Vectors I need to reconcile against StatCan",
        "Rapprochement des vecteurs avec le tableau 36-10-0222",
        "Réconcilier mon classeur avec le tableau 14-10-0287",
        "Table 98-10-0001-01 as a CSV",
        "Which table does vector v41690973 belong to?",
        "Which table does a StatCan vector belong to?",
        "Quel est le tableau du vecteur v41690973?",
        "Reconcile my numbers with the published table",
        "Download the full StatCan table as a CSV",
        "Download StatCan cubes as CSV",
        "Bulk download from StatCan",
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


def test_full_table_purpose_names_product_id_in_both_languages():
    # Reordering by term hits can put this step first, so it must say where product_id
    # comes from.
    for lang, text in (("en", "(the table number)"), ("fr", "(le numéro du tableau)")):
        topic = next(
            t
            for t in client.plan("Download table 14100287", lang).topics
            if t.topic == "statcan_tables"
        )
        step = next(s for s in topic.steps if s.tool == "wds_get_full_table_download")
        assert "product_id" in step.purpose and text in step.purpose, (lang, step.purpose)


@pytest.mark.parametrize(
    ("question", "place"),
    [
        ("Wildfires in BC", "British Columbia"),
        ("Rents in B.C. cities", "British Columbia"),
        ("Tourism in PEI", "Prince Edward Island"),
        ("Diamond mining in the NWT", "Northwest Territories"),
        ("Fishery jobs in NL", "Newfoundland and Labrador"),
        ("Hydro exports from QC", "Quebec"),
        ("Population of NU communities", "Nunavut"),
        ("Housing in Nunavut", "Nunavut"),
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
        steps = [step for step in all_steps if not hides(profile, step.tool)]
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
    "question",
    [
        "Gold production by province",
        "Prix de l'or et production d'or",
        "Le prix de l’or en 2024",
        "Minéraux critiques au Canada",
        "Production de mineraux critiques",
    ],
)
def test_minerals_still_match_in_both_languages(question: str):
    # "or" (gold) is now "l'or", and "minéraux critiques" was stored with its accent,
    # which the normalized question never has.
    assert "minerals" in _topic_keys(question), question


@pytest.mark.parametrize(
    ("question", "topic", "terms"),
    [
        ("Pesticides registered for canola", "pesticides", ["pesticide"]),
        ("Which herbicides contain glyphosate?", "pesticides", ["herbicide", "glyphosate"]),
        ("Where are the mines in Ontario?", "minerals", ["mine"]),
        ("Annual precipitation in Alberta", "environment", ["precipitation"]),
        ("Tax filers by province", "taxation", ["tax filer"]),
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
        "Government of Canada yield curve",
        "US dollar to Canadian dollar in 2024",
        "The loonie against the greenback",
        "Le dollar canadien en 2024",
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
        ("Victoria, Australia unemployment rate", "australia"),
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
        ("Victoria, BC rents", ["Victoria", "British Columbia"]),
        ("Population of London", ["London (Ontario)"]),
        ("Crime in Victoria", ["Victoria"]),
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
