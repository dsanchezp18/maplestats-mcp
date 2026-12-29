"""Place names mapped to the portal-specific tools that cover them.

Keys are accent-free lowercase aliases (English and French). Portal keys
match ckan/arcgis_hub/socrata constants.PORTALS; tests/test_planner.py
checks that each one exists.
"""

from __future__ import annotations

from maplestats_mcp.modules.planner import cues
from maplestats_mcp.modules.planner.topics import PlanStep


def _ckan(portal: str, extra: str = "") -> PlanStep:
    return PlanStep(
        "ckan_search_datasets", f"search with portal='{portal}'{extra}", args=(("portal", portal),)
    )


def _arcgis(portal: str, cue_words: tuple[str, ...] = ()) -> PlanStep:
    return PlanStep(
        "arcgis_hub_search_datasets",
        f"search with portal='{portal}'",
        args=(("portal", portal),),
        cues=cue_words,
    )


def _socrata(portal: str) -> PlanStep:
    return PlanStep(
        "socrata_search_datasets", f"search with portal='{portal}'", args=(("portal", portal),)
    )


def _qc_city(org: str) -> PlanStep:
    return _ckan("qc", f", fq='organization:{org}' (the city publishes on Donnees Quebec)")


PROVINCES: dict[str, tuple[str, tuple[PlanStep, ...]]] = {
    "ontario": (
        "Ontario",
        (
            _ckan("on"),
            PlanStep(
                "on_finance_get_population_projection",
                "Ontario Ministry of Finance population projections to 2051",
                cues=cues.PROJECTIONS,
            ),
            PlanStep(
                "on_finance_get_page_tables",
                "Ontario Economic Accounts and Fact Sheet tables",
                cues=cues.PROVINCIAL_ACCOUNTS,
            ),
            _arcgis("ontario_geohub"),
        ),
    ),
    "british columbia": (
        "British Columbia",
        (
            _ckan("bc"),
            PlanStep("bc_stats_list_files", "BC Stats Excel tables (labour, GDP, population)"),
            PlanStep("bcgw_query_layer", "BC Geographic Warehouse layers: type_name"),
            _arcgis("bc_energy_regulator", cues.ENERGY),
            PlanStep(
                "bcer_get_production",
                "BC Energy Regulator wells, production and drilling files",
                cues=cues.ENERGY,
            ),
        ),
    ),
    "alberta": (
        "Alberta",
        (
            PlanStep("ab_opendata_search_datasets", "Open Alberta Excel and CSV files"),
            _ckan("ab"),
            PlanStep("ab_economic_list_indicators", "Alberta Economic Dashboard"),
            PlanStep(
                "ab_opendata_get_budget_table",
                "Alberta budget fiscal plan and economic outlook tables",
                cues=cues.BUDGET,
            ),
            PlanStep(
                "aer_get_well_licences_daily", "Alberta Energy Regulator reports", cues=cues.ENERGY
            ),
        ),
    ),
    "quebec": (
        "Quebec",
        (
            _ckan("qc"),
            PlanStep(
                "isq_search_tables", "Institut de la statistique du Quebec tables: query=<topic>"
            ),
        ),
    ),
    "manitoba": (
        "Manitoba",
        (
            PlanStep(
                "mb_stats_list_indicators", "Manitoba Bureau of Statistics indicators and tables"
            ),
            _arcgis("mb"),
        ),
    ),
    # The provincial GeoHub is geospatial only; the two largest cities publish
    # their own catalogues.
    "saskatchewan": (
        "Saskatchewan",
        (
            PlanStep(
                "sk_stats_list_files",
                "Saskatchewan Bureau of Statistics tables (economic accounts, population, census)",
            ),
            PlanStep(
                "arcgis_hub_search_datasets",
                "search with portal='sk' (provincial GeoHub: geospatial layers only)",
                args=(("portal", "sk"),),
            ),
            PlanStep(
                "arcgis_hub_search_datasets",
                "search with portal='saskatoon' (city data)",
                args=(("portal", "saskatoon"),),
            ),
            PlanStep(
                "ckan_search_datasets",
                "search with portal='regina' (city data)",
                args=(("portal", "regina"),),
            ),
        ),
    ),
    "prince edward island": ("Prince Edward Island", (_arcgis("pe"),)),
    "nova scotia": ("Nova Scotia", (_socrata("ns"),)),
    "new brunswick": ("New Brunswick", (_socrata("nb"),)),
    "newfoundland": (
        "Newfoundland and Labrador",
        (
            PlanStep("nl_stats_list_files", "NL Statistics Agency Excel tables by topic"),
            PlanStep("nl_opendata_search_datasets", "provincial open-data catalogue"),
            PlanStep(
                "arcgis_hub_search_datasets",
                "search with portal='nl_geohub' (provincial GeoHub: geospatial layers only)",
                args=(("portal", "nl_geohub"),),
                cues=cues.NL_GEOHUB,
            ),
            _arcgis("nl_water", cues.NL_WATER),
        ),
    ),
    "northwest territories": (
        "Northwest Territories",
        (
            PlanStep(
                "nwt_stats_search_files", "NWT Bureau of Statistics Excel tables (query by words)"
            ),
            _ckan("nt"),
            _arcgis("ntgs"),
            _arcgis("ntgs_datahub"),
        ),
    ),
    # No Yukon portal is covered (open.yukon.ca answers scripts with a challenge);
    # the federal catalogue and StatCan tables carry its figures.
    "yukon": (
        "Yukon",
        (
            _ckan("federal", ", query='Yukon' (no Yukon portal is covered)"),
            PlanStep("wds_search_cubes", "StatCan tables with Yukon as a geography"),
        ),
    ),
    # No Nunavut portal is covered; the federal catalogue and StatCan tables
    # carry its figures.
    "nunavut": (
        "Nunavut",
        (
            _ckan("federal", ", query='Nunavut' (no Nunavut portal is covered)"),
            PlanStep("wds_search_cubes", "StatCan tables with Nunavut as a geography"),
        ),
    ),
}

PROVINCE_ALIASES: dict[str, str] = {
    "colombie-britannique": "british columbia",
    "ile-du-prince-edouard": "prince edward island",
    "nouvelle-ecosse": "nova scotia",
    "nouveau-brunswick": "new brunswick",
    "terre-neuve": "newfoundland",
    "territoires du nord-ouest": "northwest territories",
    "labrador": "newfoundland",
    "bc": "british columbia",
    "b c": "british columbia",  # "B.C." after normalization
    "pei": "prince edward island",
    "p e i": "prince edward island",
    "ipe": "prince edward island",
    "nwt": "northwest territories",
    "tno": "northwest territories",
}

# Two-letter codes that are also ordinary words ("nu" in French, "on"):
# they count only when typed in capitals, as in "QC" or "NL".
PROVINCE_CODES: dict[str, str] = {
    "AB": "alberta",
    "BC": "british columbia",
    "SK": "saskatchewan",
    "MB": "manitoba",
    "QC": "quebec",
    "NS": "nova scotia",
    "NB": "new brunswick",
    "NL": "newfoundland",
    "PE": "prince edward island",
    "YT": "yukon",
    "NT": "northwest territories",
    "NU": "nunavut",
}

# The same codes written with dots count too, and so do the French ones ("C.-B.", "T.-N.-L.",
# "Î.-P.-É.", "N.-É.", "T.N.-O."), but only with their dots: bare "CB" or "NE" are too often
# something else. Keys are the capitals of the dotted form as typed, dots taken out and
# hyphens kept ("C.-B." is "C-B", "T.N.-O." is "TN-O"). Nova Scotia's is only "N-É", with
# its accent: "N.-E." is nord-est, and "N.E." a northeast.
DOTTED_CODES: dict[str, str] = {
    **PROVINCE_CODES,
    "C-B": "british columbia",
    "T-N-L": "newfoundland",
    "TNL": "newfoundland",
    "Î-P-É": "prince edward island",
    "I-P-E": "prince edward island",
    "IPE": "prince edward island",
    "PEI": "prince edward island",
    "N-B": "new brunswick",
    "N-É": "nova scotia",
    "NWT": "northwest territories",
    "T-N-O": "northwest territories",
    "TN-O": "northwest territories",
    "TNO": "northwest territories",
}

# Phrases in which a city name means something else: StatCan's Delta File
# is not Delta, British Columbia.
CITY_SHADOWS: dict[str, tuple[str, ...]] = {
    "delta": (
        "delta file",
        "delta files",
        "fichier delta",
        "fichiers delta",
        "statcan delta",
        # The covid variant (hyphenated or spaced) is no city.
        "delta variant",
        "variant delta",
        "variante delta",
    ),
    # The English cities, not Kingston, Ontario.
    "kingston": ("kingston upon hull", "kingston upon thames"),
    # The bank's name, hyphenated or spaced ("Toronto-Dominion Bank"), is not the city.
    "toronto": ("toronto dominion",),
    # The region is its own place; "Waterloo" alone is the city.
    "waterloo": ("region of waterloo", "waterloo region", "region de waterloo"),
}

# City aliases that are also well-known foreign cities. When the question names a
# foreign place as well ("London, England", "Victoria, Australia"), the name is
# the foreign city's, so it must not attach a Canadian portal.
SHARED_CITY_NAMES: frozenset[str] = frozenset({"london", "victoria"})

CITIES: dict[str, tuple[str, tuple[PlanStep, ...]]] = {
    "toronto": ("Toronto", (_ckan("toronto"), _arcgis("toronto_police", cues.POLICE))),
    "montreal": ("Montreal", (_ckan("montreal"),)),
    "regina": ("Regina", (_ckan("regina"),)),
    "quebec city": ("Quebec City", (_qc_city("ville-de-quebec"),)),
    "ville de quebec": ("Quebec City", (_qc_city("ville-de-quebec"),)),
    "laval": ("Laval", (_qc_city("ville-de-laval"),)),
    "gatineau": ("Gatineau", (_qc_city("ville-de-gatineau"),)),
    "longueuil": ("Longueuil", (_qc_city("ville-de-longueuil"),)),
    "sherbrooke": ("Sherbrooke", (_qc_city("ville-de-sherbrooke"),)),
    "trois-rivieres": ("Trois-Rivieres", (_qc_city("ville-de-trois-rivieres"),)),
    "calgary": (
        "Calgary",
        (
            _socrata("calgary"),
            PlanStep(
                "transit_rt_get_service_alerts",
                "Calgary Transit real-time: system='calgary'",
                args=(("system", "calgary"),),
                cues=cues.TRANSIT,
            ),
            PlanStep(
                "calgary_get_community_populations",
                "Calgary civic census population by community, 1968-2019",
                cues=cues.CIVIC_CENSUS,
            ),
        ),
    ),
    "edmonton": (
        "Edmonton",
        (
            _socrata("edmonton"),
            PlanStep(
                "eps_summarize_occurrences", "Edmonton Police Service occurrences", cues=cues.POLICE
            ),
            PlanStep("ets_get_service_alerts", "Edmonton Transit", cues=cues.TRANSIT),
            PlanStep(
                "epcor_get_daily_water_quality", "EPCOR drinking water quality", cues=cues.WATER
            ),
        ),
    ),
    "winnipeg": ("Winnipeg", (_socrata("winnipeg"),)),
    "vancouver": (
        "Vancouver",
        (
            PlanStep("opendatasoft_vancouver_search_datasets", "City of Vancouver open data"),
            _arcgis("metro_vancouver"),
        ),
    ),
    "ottawa": ("Ottawa", (_arcgis("ottawa"), _arcgis("ottawa_police", cues.POLICE))),
    "halifax": (
        "Halifax",
        (
            _arcgis("halifax"),
            PlanStep(
                "transit_rt_get_service_alerts",
                "Halifax Transit real-time: system='halifax'",
                args=(("system", "halifax"),),
                cues=cues.TRANSIT,
            ),
        ),
    ),
    "london": ("London (Ontario)", (_arcgis("london"),)),
    "kitchener": ("Kitchener", (_arcgis("kitchener"), _arcgis("waterloo_region"))),
    # "Waterloo" alone is the city; the region has its own aliases.
    "waterloo": ("Waterloo (Ontario)", (_arcgis("waterloo"), _arcgis("waterloo_region"))),
    "region of waterloo": ("Region of Waterloo", (_arcgis("waterloo_region"),)),
    "waterloo region": ("Region of Waterloo", (_arcgis("waterloo_region"),)),
    "region de waterloo": ("Region of Waterloo", (_arcgis("waterloo_region"),)),
    "windsor": ("Windsor", (_arcgis("windsor"),)),
    "saskatoon": ("Saskatoon", (_arcgis("saskatoon"),)),
    "victoria": ("Victoria", (_arcgis("victoria"),)),
    "surrey": ("Surrey", (_arcgis("surrey"),)),
    "mississauga": ("Mississauga", (_arcgis("mississauga"), _arcgis("peel"))),
    "brampton": ("Brampton", (_arcgis("brampton"), _arcgis("peel"))),
    "markham": ("Markham", (_arcgis("markham"), _arcgis("york"))),
    "lethbridge": ("Lethbridge", (_arcgis("lethbridge"),)),
    "red deer": ("Red Deer", (_arcgis("red_deer"),)),
    "medicine hat": ("Medicine Hat", (_arcgis("medicine_hat"),)),
    "oakville": ("Oakville", (_arcgis("oakville"),)),
    "burlington": ("Burlington (Ontario)", (_arcgis("burlington"),)),
    "milton": ("Milton (Ontario)", (_arcgis("milton"),)),
    "halton": ("Halton Region", (_arcgis("oakville"), _arcgis("burlington"), _arcgis("milton"))),
    "cochrane": ("Cochrane (Alberta)", (_arcgis("cochrane"),)),
    "okotoks": ("Okotoks", (_arcgis("okotoks"),)),
    "kingston": (
        "Kingston",
        (
            _arcgis("kingston"),
            PlanStep(
                "transit_rt_get_service_alerts",
                "Kingston Transit real-time: system='kingston'",
                args=(("system", "kingston"),),
                cues=cues.TRANSIT,
            ),
        ),
    ),
    # The full name only: "Prince Edward" alone is the island (PEI).
    "prince edward county": ("Prince Edward County", (_arcgis("prince_edward_county"),)),
    "kelowna": ("Kelowna", (_arcgis("kelowna"),)),
    "barrie": ("Barrie", (_arcgis("barrie"),)),
    "burnaby": ("Burnaby", (_arcgis("burnaby"),)),
    "fredericton": ("Fredericton", (_arcgis("fredericton"),)),
    "sudbury": ("Greater Sudbury", (_arcgis("greater_sudbury"),)),
    "greater sudbury": ("Greater Sudbury", (_arcgis("greater_sudbury"),)),
    "guelph": ("Guelph", (_arcgis("guelph"),)),
    "moncton": ("Moncton", (_arcgis("moncton"),)),
    "abbotsford": ("Abbotsford", (_arcgis("abbotsford"),)),
    "whitby": ("Whitby", (_arcgis("whitby"),)),
    "oshawa": ("Oshawa", (_arcgis("oshawa"),)),
    "niagara falls": ("Niagara Falls", (_arcgis("niagara_falls"), _arcgis("niagara_region"))),
    "niagara": (
        "Niagara Region",
        (
            _arcgis("niagara_region"),
            _arcgis("niagara_falls"),
            _arcgis("st_catharines"),
            _ckan("niagara", " (regional catalogue)"),
        ),
    ),
    # Keys are matched after normalization, which turns "St." into "st".
    "st catharines": ("St. Catharines", (_arcgis("st_catharines"),)),
    "saint catharines": ("St. Catharines", (_arcgis("st_catharines"),)),
    "thunder bay": ("Thunder Bay", (_arcgis("thunder_bay"),)),
    "peterborough": ("Peterborough", (_arcgis("peterborough"),)),
    "coquitlam": ("Coquitlam", (_arcgis("coquitlam"),)),
    "saanich": ("Saanich", (_arcgis("saanich"),)),
    "kamloops": ("Kamloops", (_arcgis("kamloops"),)),
    "prince george": ("Prince George", (_arcgis("prince_george"),)),
    "delta": ("Delta (BC)", (_arcgis("delta"),)),
    "yellowknife": ("Yellowknife", (_arcgis("yellowknife"),)),
    "cambridge": ("Cambridge (Ontario)", (_arcgis("cambridge"),)),
    "maple ridge": ("Maple Ridge", (_arcgis("maple_ridge"),)),
    "pickering": ("Pickering", (_arcgis("pickering"),)),
    "sarnia": ("Sarnia", (_arcgis("sarnia"),)),
    "saint john": ("Saint John (New Brunswick)", (_arcgis("saint_john"),)),
    "port moody": ("Port Moody", (_arcgis("port_moody"),)),
    "white rock": ("White Rock", (_arcgis("white_rock"),)),
    "penticton": ("Penticton", (_arcgis("penticton"),)),
    "new westminster": ("New Westminster", (_arcgis("new_westminster"),)),
    "nanaimo": ("Nanaimo", (_arcgis("nanaimo"),)),
    "orangeville": ("Orangeville", (_arcgis("orangeville"),)),
    "canmore": ("Canmore", (_arcgis("canmore"),)),
}

# The province each CITIES label is in, as PROVINCES labels it. It lives beside
# CITIES, not inside its values, so a question that names only cities can tell a
# province-only tool (BC Transit, Alberta wildfires) whether it belongs in the plan;
# tests/test_planner.py fails when a CITIES label has no entry here.
CITY_PROVINCES: dict[str, str] = {
    "Prince Edward County": "Ontario",
    "Toronto": "Ontario",
    "Montreal": "Quebec",
    "Regina": "Saskatchewan",
    "Quebec City": "Quebec",
    "Laval": "Quebec",
    "Gatineau": "Quebec",
    "Longueuil": "Quebec",
    "Sherbrooke": "Quebec",
    "Trois-Rivieres": "Quebec",
    "Calgary": "Alberta",
    "Edmonton": "Alberta",
    "Winnipeg": "Manitoba",
    "Vancouver": "British Columbia",
    "Ottawa": "Ontario",
    "Halifax": "Nova Scotia",
    "London (Ontario)": "Ontario",
    "Kitchener": "Ontario",
    "Waterloo (Ontario)": "Ontario",
    "Region of Waterloo": "Ontario",
    "Windsor": "Ontario",
    "Saskatoon": "Saskatchewan",
    "Victoria": "British Columbia",
    "Surrey": "British Columbia",
    "Mississauga": "Ontario",
    "Brampton": "Ontario",
    "Markham": "Ontario",
    "Lethbridge": "Alberta",
    "Red Deer": "Alberta",
    "Medicine Hat": "Alberta",
    "Oakville": "Ontario",
    "Burlington (Ontario)": "Ontario",
    "Milton (Ontario)": "Ontario",
    "Halton Region": "Ontario",
    "Cochrane (Alberta)": "Alberta",
    "Okotoks": "Alberta",
    "Kingston": "Ontario",
    "Kelowna": "British Columbia",
    "Barrie": "Ontario",
    "Burnaby": "British Columbia",
    "Fredericton": "New Brunswick",
    "Greater Sudbury": "Ontario",
    "Guelph": "Ontario",
    "Moncton": "New Brunswick",
    "Abbotsford": "British Columbia",
    "Whitby": "Ontario",
    "Oshawa": "Ontario",
    "Niagara Falls": "Ontario",
    "Niagara Region": "Ontario",
    "St. Catharines": "Ontario",
    "Thunder Bay": "Ontario",
    "Peterborough": "Ontario",
    "Coquitlam": "British Columbia",
    "Saanich": "British Columbia",
    "Kamloops": "British Columbia",
    "Prince George": "British Columbia",
    "Delta (BC)": "British Columbia",
    "Yellowknife": "Northwest Territories",
    "Cambridge (Ontario)": "Ontario",
    "Maple Ridge": "British Columbia",
    "Pickering": "Ontario",
    "Sarnia": "Ontario",
    "Saint John (New Brunswick)": "New Brunswick",
    "Port Moody": "British Columbia",
    "White Rock": "British Columbia",
    "Penticton": "British Columbia",
    "New Westminster": "British Columbia",
    "Nanaimo": "British Columbia",
    "Orangeville": "Ontario",
    "Canmore": "Alberta",
}
