"""Curated topic map for plan_query: which sources answer which questions.

Each topic lists trigger terms (English and French, matched without
accents) and the steps an agent should take, in order, across sources.
A term matches whole words, with an English or French plural on any of its
words ("rent" meets "rents", "industry" meets "industries", "conseil tribal"
meets "conseils tribaux"); a term ending in "*" is
a stem and matches any word it begins ("affordab*" meets
"affordability"). A step's own `terms` move it to the front of its
topic when the question used one of them, so an earthquake question
starts with the earthquake tool, not the first weather step. A topic's
`shadows` are phrases blanked out before its terms are tried ("house of
commons" is not housing); its `patterns` are regexes for cues no word list
can name, such as a table number. tests/test_planner.py checks that every tool
named here is registered, so a renamed tool cannot leave a plan pointing
at nothing, and that each step's required arguments are named in its
purpose or come from an earlier step of the same source.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PlanStep:
    tool: str
    purpose: str
    terms: tuple[str, ...] = ()
    # Regexes that, like `terms`, move the step first when the question matches.
    patterns: tuple[str, ...] = ()
    # Argument values the planner knows for this step (a place's portal), as name and
    # value pairs; they fill the step's `call` (modules/planner/calls.py).
    args: tuple[tuple[str, str | int | bool], ...] = ()
    # Places (labels as places.py names them) this step reads data for. A question that
    # names a place drops a step none of its places are, or whose province none are.
    places: tuple[str, ...] = ()
    # Words the question must use for this step to stay in a plan that matched a topic;
    # empty means always. A place's steps use it (an Edmonton rent question does not need
    # Edmonton Transit), and so may a topic's step that only one kind of question needs (the
    # job-vacancy tables); otherwise a topic's step cues are its `terms`, which order it.
    cues: tuple[str, ...] = ()
    # A table of Canada and the provinces only: dropped when a question names only cities.
    national: bool = False


@dataclass(frozen=True)
class Topic:
    key: str
    label: str
    terms: tuple[str, ...]
    steps: tuple[PlanStep, ...]
    caveats: tuple[str, ...] = ()
    shadows: tuple[str, ...] = ()
    # Regexes tried on the normalized question, for cues a word list cannot
    # name (a StatCan table number); each one that matches counts as a term hit,
    # reported as its first named group that matched, or else the whole match.
    patterns: tuple[str, ...] = ()


# "North American" (the industry classification, the free-trade area) includes Canada: it is
# neither a foreign place nor the United States comparator topic.
_NORTH_AMERICAN = ("north american", "nord-americain*")

# A country (or its adjective) other than Canada, as the planner's normalized text writes it.
_COUNTRY = (
    r"\b(?:united states|usa|america|mexico|united kingdom|uk|britain|british(?! columbia)"
    r"|england|france|french(?! immersion)|germany|german|italy|italian|spain|japan|japanese"
    r"|china|chinese|india|indian(?! act)|australia|australian|new zealand|korea|brazil|russia"
    r"|sweden|norway|denmark|netherlands|switzerland|etats-unis|mexique|royaume-uni|angleterre"
    r"|allemagne|italie|espagne|japon|chine|inde|australie|bresil|russie|suede|norvege|danemark"
    r"|pays-bas|suisse)\b"
)
# A comparison with a country: "Germany and Canada compared", "Canada vs Japan".
COUNTRY_COMPARISON = rf"(?=.*?(?P<country>{_COUNTRY}))(?=.*?\b(?:compar\w*|versus|vs|than)\b)"
_HEALTH_MEASURES = (
    "life expectancy",
    "health spending",
    "health expenditure",
    "spending on health",
    "esperance de vie",
    "depenses de sante",
)

# Job vacancies come from the Job Vacancy and Wage Survey, not the Labour Force Survey: the
# step for them reads as the question's own words and stays out of every other labour plan.
_MINIMUM_WAGE_TERMS = ("minimum wage", "minimum hourly", "salaire minimum")
_VACANCY_TERMS = (
    "job vacancy",
    "job opening",
    "vacant job",
    "vacant position",
    "emploi vacant",
    "poste vacant",
    "poste a pourvoir",
    "offre d'emploi",
)

# Pump prices: NRCan's retail prices by city answer these (nrcan_fuel_prices_), and the
# words also bring a question about them to the prices topic ("price of gas in Calgary").
_FUEL_PRICE_TERMS = (
    "price of gas",
    "gas cost",
    "cost of gas",
    "how much is gas",
    "diesel",
    "pump price*",
    "fuel price*",
    "essence",
    "prix de l'essence",
    "prix a la pompe",
    "prix du diesel",
    "carburant*",
)

# A department's total spending or headcount is GC InfoBase's, not proactive
# disclosure's: "How much did ESDC spend in 2023-24 and how many employees"
# got no plan at all before these words were spending cues. The unambiguous
# words are terms; "spend" and "employees" count only beside a federal
# department, so "how much do households spend" stays off this topic.
_DEPARTMENT_TOTALS = (
    "fte",
    "full-time equivalent*",
    "public servant*",
    "fonctionnaire*",
    "equivalents temps plein",
)
_DEPARTMENT_SPENDING = (
    r"^(?=.*?\b(?P<cue>spend|spent|employees|staff|headcount|depense\w*|effectifs)\b)"
    r"(?=.*?\b(?:federal department|department|ministry|ministere|agency|agence|esdc|edsc"
    r"|emploi et developpement social|ircc|cra|arc|dnd|mdn|pspc|spac|tbs|sct|rcmp|grc"
    r"|isc|sac|phac|aspc|ised|isde|eccc|dfo|mpo|nrcan|rncan|cbsa|asfc)\b)"
)

# These lists open the economy topic and order its steps, so that a word that points at a
# trade step also brings the question to it ("import duty" pointed at one and opened none).
_TRADE_TERMS = (
    "trade",
    "export*",
    # No stem: "import*" would meet "important".
    "import",
    "imported",
    "importe",
    "importent",
    "importation",
    "commodity",
    "tariff",
    "hs code",
    "code sh",
    "marchandise",
)
_DUTY_TERMS = (
    "duty rate",
    "customs duty",
    "import duty",
    "mfn",
    "droits de douane",
    "tarif douanier",
    "tarif des douanes",
)
_TARIFF_TERMS = ("tariff", *_DUTY_TERMS)
# US duties on Canadian goods are the Federal Register's (us_register_), not Canada's tariff
# or a Federal Reserve series: these phrases are blanked out of both topics.
US_TARIFF_TERMS = (
    "us tariff",
    "u s tariff",  # "U.S. tariffs", once the periods are gone
    "american tariff",
    "united states tariff",
    "us dut*",
    "american dut*",
    "tarif americain",
    "tarif douanier americain",
    "droit de douane americain",
    "surtaxe americaine",
)
US_MEASURE_TERMS = (
    *US_TARIFF_TERMS,
    "federal register",
    "presidential proclamation",
    "executive order",
    "section 232",
    "section 301",
    "section 338",
    "ieepa",
    "tariffs on canada",
    "tariffs on canadian",
    "softwood lumber dut*",
    "proclamation presidentielle",
    "proclamation americaine",
    "decret presidentiel",
    "decret americain",
    "droit sur le bois d'oeuvre",
)
# Exam agents asked for these on 2026-11-09 and got no plan step naming them.
# Bank of Canada core inflation measures, as Valet and StatCan spell them.
_CORE_INFLATION_TERMS = (
    "core inflation",
    "cpi-trim",
    "cpi-median",
    "cpi-common",
    "cpix",
    "cpi-xfet",
    "cpiw",
    "trimmed mean",
    "weighted median",
    "inflation fondamentale",
    "ipc-tronq",
    "ipc-med",
    "ipc-comm",
    "ipcx",
)
# Price levels between cities are the inter-city index, not the CPI.
_PRICE_LEVEL_TERMS = (
    "inter-city",
    "intercity",
    "price level",
    "price differential",
    "spatial price",
    "across cities",
    "between cities",
    "niveau des prix",
    "ecarts de prix",
    "entre les villes",
    "entre villes",
)
_QUALITY_CHANGE_TERMS = (
    "hedoni*",
    "quality adjustment",
    "quality change",
    "ajustement de la qualite",
    "changement de qualite",
)
_DEFINITION_TERMS = (
    "definition*",
    "concept*",
    "involuntary",
    "guide to the labour force survey",
    "involontaire*",
)
# Pay lists of named or titled public employees: the public_salaries topic's, not the wage
# tables' (the labour topic blanks them).
_PUBLIC_SALARY_TERMS = (
    "public service salar*",
    "public sector salar*",
    "public servant salar*",
    "public servants salar*",
    "public servants pay",
    "public servants paid",
    "public employees salar*",
    "government employees salar*",
    "salary disclosure*",
    "sunshine list",
    "salaires de la fonction publique",
    "salaires des fonctionnaires",
    "remuneration des fonctionnaires",
    "salaires du secteur public",
    "divulgation des salaires",
)
# Spending on research and development, which StatCan measures (27-10-0273).
_RD_TERMS = (
    "research and development",
    "r d",  # "R&D", once the ampersand is gone, and "R-D"
    "recherche et developpement",
    "recherche et le developpement",
)
# How the CPI and the national accounts are built: the guides' text answers these.
_PERSONAL_INFLATION_TERMS = (
    "personal inflation",
    "my inflation",
    "own inflation",
    "my spending",
    "inflation for renters",
    "inflation of renters",
    "renters inflation",
    "inflation for homeowners",
    "homeowners inflation",
    "tenant inflation",
    "inflation for owners",
    "inflation for tenants",
    "inflation personnelle",
    "inflation pour les locataires",
    "inflation pour les proprietaires",
    "mon inflation",
    "mes depenses",
    "inflation des locataires",
    "inflation des proprietaires",
)
_CPI_METHOD_TERMS = (
    "owned accommodation",
    "basket update",
    "basket weight*",
    "lowe index",
    "logement en propriete",
    "mise a jour du panier",
    "ponderation du panier",
)
# "gross output" and "factor incomes" are the provincial allocation methods,
# documented in 15-203-X (_PROVINCIAL_ALLOCATION_TERMS), not in these guides.
_ACCOUNTS_METHOD_TERMS = (
    "methodolog*",
    "sources and methods",
    "sources et methodes",
)
# The LFS supplementary unemployment rates (R1-R8): defined only in the footnotes
# of table 14-10-0077-01, not in the Guide to the Labour Force Survey (checked
# 2026-11-10 against every HTML edition and the 2006 PDF).
_SUPPLEMENTARY_RATE_TERMS = (
    "supplementary unemployment*",
    "supplementary rate*",
    "underutili*",
    "taux de chomage supplementaire*",
    "sous-utilisation",
)
# How national GDP by industry is split by province: 15-203-X's methodology
# (net output, gross output and selected factor incomes approaches).
_PROVINCIAL_ALLOCATION_TERMS = (
    "gross output approach",
    "factor income*",
    "allocat*",
    "net output",
    "production brute",
    "revenus de certains facteurs",
    "repartition provinciale",
)
# Banking and Financial Statistics (BFS): Valet groups named by table code.
_BFS_TERMS = (
    "banking and financial statistics",
    "bfs",
    "chartered bank*",
    "monetary aggregate*",
    "money supply",
    "statistiques bancaires et financieres",
    "banques a charte",
    "agregats monetaires",
    "masse monetaire",
)
_ELECTRICITY_PRICE_TERMS = (
    "electricity price",
    "power price",
    "hoep",
    "pool price",
    "prix du pool",
    "prix de l'electricite",
    "price of electricity",
)
# "Number of nurses" as people ask it: the health_workforce topic's, not the health system's.
_HOW_MANY_PROVIDERS = (
    "how many nurse*",
    "how many doctor*",
    "how many physician*",
    "number of doctors",
    "combien d'infirmi*",
    "combien de medecin*",
    "nombre d'infirmi*",
)
_WEATHER_TERMS = (
    "weather",
    "climate",
    "temperature",
    "precipitation",
    "rain",
    "snow",
    "air quality",
    "flood",
    "river",
    "streamflow",
    "hydrometric",
    "meteo",
    "climat",
    "qualite de l'air",
    "inondation",
    "riviere",
    "cours d'eau",
    "debit journalier",
    "weather forecast",
    "previsions meteo",
)
_DEBT_TERMS = (
    "federal debt",
    "provincial debt",
    "government debt",
    "public debt",
    "net debt",
    "dette federale",
    "dette provinciale",
    "dette publique",
    "dette nette",
)
_TRANSIT_TERMS = (
    "transit",
    "bus",
    "train",
    "autobus",
    "timetable",
    "bus schedule",
    "transit schedule",
    "train schedule",
    "departure",
    "horaire",
    "metro",
    "stop",
    "transport en commun",
    "transport collectif",
)
_VEHICLE_TERMS = (
    "vehicle",
    "car",
    "truck",
    "airbag",
    "vehicule",
    "voiture",
    "camion",
    "honda",
    "toyota",
    "ford",
    "chevrolet",
    "tesla",
    "nissan",
    "hyundai",
    "kia",
    "mazda",
    "subaru",
    "volkswagen",
    "jeep",
)
_ANIMAL_DISEASE_TERMS = (
    "animal disease",
    "reportable disease",
    "chronic wasting",
    "scrapie",
    "bovine tuberculosis",
    "bse",
    "maladie animale",
    "maladie a declaration obligatoire",
    "maladie debilitante chronique",
    "tremblante",
    "tuberculose bovine",
)
_FINANCE_TERMS = (
    "donation",
    "donor",
    "political contribution",
    "campaign",
    "financial return",
    "don politique",
    "dons aux partis",
    "contributions politiques",
    "financement des partis",
    "financement politique",
    "campagne",
)
_PROVINCIAL_TERMS = (
    "provincial",
    "provinciale",
    "quebec",
    "alberta",
    "british columbia",
    "colombie-britannique",
    "saskatchewan",
    "manitoba",
)
_TIDE_TERMS = ("tide", "water level", "maree", "niveau d'eau")
_FIRE_TERMS = ("wildfire", "fire", "forest fire", "feu de foret", "feux de foret", "incendie")


# Census figures for Canada, provinces, metro areas and agglomerations (and, where the
# step says so, municipalities, census divisions and tracts) are on the WDS as the
# 98-10 tables, which answer in under a second where the census profile takes 33 to
# 47 s. Each table, coordinate position and member id below was read with
# getCubeMetadata, and every figure was compared with the census profile's value for the
# same place on 2026-11-17 (all exactly equal): population and dwelling counts, average and
# median age, household income and shelter cost for Canada, six provinces and seven metro areas or
# agglomerations; the municipality and division tables for four municipalities and three
# divisions; the tract income medians for six tracts and two metro areas. NOT routed,
# because they differ from the profile by rounding: the counts and shares in 98-10-0252
# (households by shelter-cost-to-income ratio, Kamloops 36,700 against 36,695) and the
# household counts of 98-10-0058 (Vancouver 1,043,315 against 1,043,320).
# 98-10-0005, 98-10-0020 and 98-10-0061 list the same 174 geographies in the same order.
CENSUS_GEOGRAPHY_IDS = (
    "Canada 1, NL 2, PE 7, NS 10, NB 16, QC 26, ON 56, MB 104, SK 111, AB 121, BC 141, "
    "YT 170, NT 172, NU 174"
)
# Census geography lookups (codes, UIDs, names, small areas) for the GeoSuite and SGC steps.
_CENSUS_GEOGRAPHY_TERMS = (
    "geosuite",
    "census geograph*",
    "geographic code*",
    "geography code*",
    "census subdivision code*",
    "census tract*",
    "dissemination area*",
    "dissemination block*",
    "csduid",
    "dauid",
    "dbuid",
    "ctuid",
    "dguid",
    "geographie du recensement",
    "code geographique*",
    "codes geographiques",
    "secteur de recensement",
    "aire de diffusion",
    "ilot de diffusion",
)

CENSUS_COUNTS_STEP = (
    "2021 Census population and dwellings for Canada, provinces, metro areas and "
    "agglomerations (under 1 s): product_id=98-10-0005, coordinate=<geography id>.<count id> "
    "(count id 1 population 2021, 2 population 2016, 3 change, 4 private dwellings, 7 occupied "
    "dwellings, 10 land area, 11 density; geography ids as in the household income step); "
    "municipalities and census divisions: 98-10-0004 (count ids 1 to 4 as above, 5 occupied "
    "dwellings, 6 land area, 7 density)"
)
CENSUS_AGE_STEP = (
    "2021 Census average and median age for Canada, provinces, metro areas and agglomerations: "
    "product_id=98-10-0020, coordinate=<geography id>.1.<age id>.1 (age id 127 average age, 128 "
    "median age; geography ids as in the household income step); municipalities and census "
    "divisions: 98-10-0022 with the same coordinate"
)
CENSUS_INCOME_STEP = (
    "2021 Census household income (income year 2020) for Canada, provinces, metro areas and "
    "agglomerations (under 1 s): product_id=98-10-0061, coordinate=<geography id>.1.1.<statistic "
    "id> (statistic id 2 median total, 3 median after-tax, 5 average total, 7 average "
    "after-tax; geography ids: " + CENSUS_GEOGRAPHY_IDS + "; a metro area or agglomeration: "
    "wds_get_cube_metadata with dimension=1 and member_query=<name> gives its id); "
    "municipalities and census divisions: 98-10-0060, same coordinate, id by member_query; census tracts: "
    "98-10-0058 with coordinate=<tract id>.1.1.<statistic id> (3 median total, 5 median "
    "after-tax)"
)
CENSUS_SHELTER_STEP = (
    "2021 Census median and average monthly shelter cost by tenure for Canada, provinces, "
    "metro areas and agglomerations (under 1 s): product_id=98-10-0253, "
    "coordinate=<geography id>.1.1.1.1.<cost id>.<tenure id> (cost id 12 median, 11 average; "
    "tenure id 2 owner, 5 renter); geography ids in this table: Canada 1, NL 2, PE 7, NS 10, "
    "NB 16, QC 24, ON 54, MB 98, SK 105, AB 115, BC 133, YT 162, NT 164, NU 166; a metro area or "
    "agglomeration: wds_get_cube_metadata with dimension=1 and member_query=<name> gives its id. "
    "The share of households spending 30% or more of income on shelter is in the census "
    "profile only (the 98-10-0252 counts are rounded differently)"
)


# Ontario's Financial Information Return: a pattern, since a term also takes a plural and
# "fir" would meet "fires".
_FIR = r"\bfir\b"
_OIL_GAS_TERMS = (
    *("petrinex", "oil", "crude", "natural gas", "gas production", "wells"),
    *("petrole", "gaz naturel", "puits"),
)
# People counted by where they live, without the word "population". Poverty and care homes
# have topics of their own.
_PEOPLE_LIVING = (
    r"^(?!.*\b(?:poverty|care|pauvrete|soins)\b).*?\b(?P<cue>"
    r"(?:people|residents|canadians) (?:live|living|reside) in"
    r"|(?:how many|number of) (?:residents|inhabitants)"
    r"|(?:combien|nombre) d'habitants"
    r"|(?:gens|personnes|canadiens) (?:habitent|vivent|resident) (?:a|au|aux|en|dans)"
    r")\b"
)
_GRAIN_EXPORTS = (
    r"^(?=.*?\b(?:grains?|wheat|canola|barley|durum|lentils?|ble|orge|lentilles?|cereales?)\b)"
    r".*?\b(?P<cue>export\w*)\b"
)
_RD_SPENDING = (
    r"^(?=.*?\b(?:research and development|r[ -]d|recherche et (?:le )?developpement)\b)"
    r".*?\b(?P<cue>spend\w*|spent|expenditures?|depens\w+)\b"
)
# Vehicles counted, or people killed on the roads: Statistics Canada's figures, not the
# recall list or a transit schedule, which "car" and "bus" also bring.
_VEHICLE_FIGURE_TERMS = (
    "sold",
    "sale",
    "registered",
    "registration",
    "vendu",
    "vendue",
    "vente",
    "immatricul*",
)
_ROAD_DEATH_TERMS = (
    "killed",
    "died",
    "death",
    "fatal*",
    "deces",
    "mort",
    "mortel*",
    "tue",
    "tuee",
)
# A housing question about starts: its CMHC calls name the starts category (calls.py).
STARTS_TERMS = ("housing start", "dwelling start", "home start", "mise en chantier")
# The current population, or a year the 2021 Census cannot answer; "population active" is the
# labour force.
_RECENT_POPULATION = (
    r"^(?!.*\b(?:census|recensement)\b)(?=.*\bpopulation\b(?! active))"
    r".*\b(?:202[2-9]|20[3-9]\d|current|currently|now|today|latest|actuel\w*|aujourd'hui)\b"
)

# "Wages by education" needs both ideas: a wage word and a schooling word (#564).
_WAGE_BY_EDUCATION = (
    r"^(?=.*?\b(?:wages?|salar(?:y|ies)|earnings?|salaires?|remuneration)\b)"
    r".*?\b(?P<cue>(?:level of )?education|educational attainment|high school|bachelor\w*"
    r"|university degree|college diploma|niveau (?:de scolarite|d'etudes)|scolarite|diplom\w+"
    r"|baccalaureat|secondaire)\b"
)

# Words a wages-by-education question uses that would otherwise bring in the general labour,
# enrolment and school-location plans.
WAGES_BY_EDUCATION_COVERS = frozenset(
    {
        "wage",
        "salary",
        "earnings",
        "salaire",
        "school",
        "ecole",
        "education",
        "university",
        "universite",
        "college",
        "degree",
        "diploma",
        "diplome",
        "scolarite",
        "horaire",  # "salaire horaire": not a bus timetable
    }
)

TOPICS: tuple[Topic, ...] = (
    Topic(
        "wages_by_education",
        "Wages by education level",
        (),
        (
            PlanStep(
                "wds_get_data_from_cube_coord",
                "average OFFERED hourly wage of job vacancies by minimum education required "
                "(JVWS, quarterly from 2015, not wages people earn): product_id=14-10-0443, coordinate="
                "1.1.<id>.5 (id 6 high school diploma, 12 bachelor's degree)",
                args=(("product_id", "14-10-0443"), ("coordinate", "1.1.12.5")),
            ),
            PlanStep(
                "statcan_pumf_tabulate",
                "hourly wages people earn, from the Labour Force Survey microdata (no StatCan "
                "table has them by education): mean of HRLYEARN, rows=['EDUC']; url is a monthly ZIP from "
                "statcan_pumf_list_files('71M0001X')",
                args=(("statistic", "mean"), ("value_variable", "HRLYEARN")),
            ),
            PlanStep(
                "statcan_daily_get_chart_data",
                "published LFS hourly wages by education, ages 25 to 34, 1996 to 2025: Chart 2 "
                "of this article (StatCan's bot check may require a browser)",
                args=(
                    (
                        "url",
                        (
                            "https://www150.statcan.gc.ca/n1/pub/75-006-x/2026001/article/"
                            "00010-eng.htm"
                        ),
                    ),
                ),
            ),
            PlanStep(
                "statcan_pumf_list_files",
                "annual wages and salaries, not hourly: Canadian Income Survey microdata, "
                "variables HLEV2G (education) and WGSAL",
                args=(("catalogue_number", "72M0003X"),),
            ),
            PlanStep(
                "wds_get_cube_metadata",
                "census employment income by highest certificate or degree: 98-10-0410 (2021 "
                "Census) and 37-10-0152 (2016 Census)",
                args=(("product_id", "98-10-0410"),),
            ),
        ),
        (
            (
                "Offered wages of vacancies, hourly wages of employees and annual census income "
                "are different measures; do not join them into one series."
            ),
        ),
        patterns=(_WAGE_BY_EDUCATION,),
    ),
    Topic(
        "housing",
        "Housing: starts, rents, prices, mortgages",
        (
            "housing",
            "house",
            # Bare "home" is also home care and working from home; "homes" is a count of
            # dwellings (nursing homes are shadowed below).
            "homes",
            "home price",
            "home sale",
            "home resale",
            "home value",
            "home ownership",
            "home buyer",
            "home owner",
            "home construction",
            "home equity",
            "home loan",
            "home purchase",
            "homeowner*",
            "homebuyer*",
            "rent",
            "rental",
            "vacancy",
            "mortgage",
            *STARTS_TERMS,
            "affordab*",
            "dwelling",
            "apartment",
            "shelter cost",
            "condo",
            "building permit",
            "logement",
            "maison",
            "appartement",
            "residence pour aine",
            "frais de logement",
            "loyer",
            "hypothe*",
            "permis de batir",
            "permis de construire",
            "habitation",
            "inoccupation",
            "mls",
            "crea",
            "rentsafe*",
            "short-term rental*",
            "airbnb",
            "location a court terme",
        ),
        (
            PlanStep(
                "cmhc_list_categories",
                "CMHC starts, completions, rents and vacancy: category_level_1 and _2",
            ),
            PlanStep(
                "cmhc_list_metropolitan_areas",
                "a city or CMA's geography_id (name=<the city>), passed with "
                "geography_type='MetropolitanMajorArea'",
            ),
            PlanStep(
                "cmhc_get_table_options",
                "column_field and row_field options for that category and geography",
            ),
            PlanStep(
                "cmhc_get_table_data",
                "the table: category_level_1, category_level_2, column_field and row_field "
                "(row_field='TIMESERIES' for a series), geography_type and geography_id",
            ),
            PlanStep(
                "cmhc_dt_list_tables",
                "CMHC's published Excel tables: category='rental-market' or "
                "'household-characteristics'",
            ),
            PlanStep(
                "wds_get_data_from_cube_coord",
                "housing starts in all areas, monthly, seasonally adjusted at annual rates: "
                "product_id=34-10-0158, coordinate=1 for Canada, or a province's id; CMHC's portal tables for Canada and "
                "provinces cover only centres of 10,000 people or more",
                STARTS_TERMS,
                args=(("product_id", "34-10-0158"),),
                cues=STARTS_TERMS,
                national=True,
            ),
            PlanStep(
                "wds_search_cubes",
                "StatCan New Housing Price Index, building permits",
                ("building permit", "permis de batir", "permis de construire", "house", "maison"),
            ),
            PlanStep(
                "boc_search_series",
                "Bank of Canada mortgage and policy rates",
                ("mortgage", "hypothe*"),
            ),
            PlanStep(
                "crea_get_hpi_links",
                "CREA MLS® Home Price Index (resale prices): download link, attribution and "
                "terms only; no values, since CREA's terms forbid publishing them",
                ("mls", "crea", "resale", "home price", "house price", "maison"),
            ),
            PlanStep(
                "wds_get_data_from_cube_coord",
                CENSUS_SHELTER_STEP,
                ("shelter cost", "frais de logement"),
            ),
            PlanStep(
                "statcan_census_profile_get_data",
                "census tenure and the share of households spending 30% or more of income on "
                "shelter (characteristics 1470 owners, 1478 tenants), or shelter cost for small "
                "areas: geography_codes (DGUIDs from statcan_census_profile_search_geography) "
                "and characteristic_codes",
            ),
            PlanStep(
                "toronto_summarize_apartment_scores",
                "RentSafeTO apartment building scores by ward (group_by='ward'), open.toronto.ca; "
                "toronto_get_apartment_evaluations lists the buildings",
                ("rentsafe*", "apartment building", "building score", "landlord"),
            ),
            PlanStep(
                "toronto_summarize_short_term_rentals",
                "short-term rental registrations on open.toronto.ca by ward, property type or FSA",
                (
                    "short-term rental*",
                    "airbnb",
                    "location a court terme",
                    "locations a court terme",
                ),
            ),
        ),
        (
            (
                "CMHC reports by census metropolitan area and centre; StatCan price indexes are "
                "by CMA too, but the two define some areas differently, so name the geography "
                "each figure uses."
            ),
        ),
        (
            "house of commons",
            "house of assembly",
            "house vote",
            "white house",
            # A job vacancy is the labour market's; "vacancy" alone is CMHC's rental vacancy.
            "job vacancy",
            "labour vacancy",
            "labor vacancy",
            # Care homes are health, not dwellings.
            "nursing home",
            "care home",
            "retirement home",
            "group home",
            "foster home",
            "maison de retraite",
            "maison de soins",
            "maison d'hebergement",
            "maison blanche",
            "a la maison",
        ),
    ),
    Topic(
        "prices",
        "Inflation and prices",
        (
            "inflation",
            "cpi",
            "consumer price",
            "prices",
            "cost of living",
            "food price",
            "gas price",
            "gasoline",
            *_FUEL_PRICE_TERMS,
            "indice des prix",
            "ipc",
            "cout de la vie",
            "prix",
            *_CORE_INFLATION_TERMS,
            *_PERSONAL_INFLATION_TERMS,
            *_PRICE_LEVEL_TERMS,
            *_QUALITY_CHANGE_TERMS,
        ),
        (
            PlanStep(
                "statcan_indicators_get_indicators",
                "latest headline CPI and change: query='consumer price index'",
            ),
            PlanStep(
                "cpi_personal_index",
                "an estimate for renters, owners or the user's own spending, beside the official "
                "CPI: household='renter', or spending=[{category, amount}]",
                _PERSONAL_INFLATION_TERMS,
                cues=_PERSONAL_INFLATION_TERMS,
            ),
            PlanStep("wds_search_cubes", "CPI table by component or province (e.g. 18-10-0004)"),
            PlanStep(
                "nrcan_fuel_prices_get_prices",
                "pump prices by city, with taxes and margins: product='regular' or "
                "'diesel', locations=['Canada', <city>], latest_n=1",
                ("gas price", "gasoline", *_FUEL_PRICE_TERMS),
            ),
            PlanStep(
                "boc_search_series",
                "Bank of Canada core inflation: query='CPI-trim', 'CPI-median', 'CPI-common', "
                "'CPIX' or 'CPI-XFET' (series CPI_TRIM, CPI_MEDIAN, CPI_COMMON; all in the "
                "group CPI_MONTHLY), and the 2% target",
                _CORE_INFLATION_TERMS,
            ),
            PlanStep(
                "wds_search_cubes",
                "the same core measures in StatCan table 18-10-0256-01 (Bank of Canada "
                "definitions): query='18-10-0256-01'",
                _CORE_INFLATION_TERMS,
            ),
            PlanStep(
                "wds_search_cubes",
                "price levels compared across cities: table 18-10-0003-01, inter-city indexes "
                "of price differentials (annual, 2000 to 2019, discontinued): "
                "query='inter-city'; the CPI compares each city with itself over time, so it "
                "cannot rank cities by price level",
                _PRICE_LEVEL_TERMS,
            ),
            PlanStep(
                "statcan_reference_search_documents",
                "how the CPI treats quality change, hedonic adjustment included: "
                "query='Consumer Price Index Reference Paper' (62-553-X, its quality change "
                "chapter)",
                _QUALITY_CHANGE_TERMS,
            ),
            PlanStep(
                "statcan_reference_get_section_text",
                "the CPI Reference Paper's own text: publication='62-553-X', query=<the "
                "concept> (e.g. 'hedonic', 'owned accommodation', 'basket update')",
                (*_QUALITY_CHANGE_TERMS, *_DEFINITION_TERMS, *_CPI_METHOD_TERMS),
            ),
        ),
        ("CPI is not seasonally adjusted unless the series says so; compare year over year.",),
        # Electricity prices are the energy topic's Ontario price tool, not the CPI; natural gas
        # is not sold at the pump, and "essence" is also a tree species.
        (
            *_ELECTRICITY_PRICE_TERMS,
            "natural gas",
            "essence d'arbre",
            "essence forestiere",
            "essences d'arbres",
        ),
    ),
    Topic(
        "labour",
        "Jobs, unemployment and wages",
        (
            "unemployment",
            "employment",
            "job",
            "labour",
            "labor",
            "wage",
            "salary",
            "earnings",
            "workforce",
            "chomage",
            "emploi",
            "salaire",
            "main-d'oeuvre",
            "travail",
            "part-time",
            "involuntary part-time",
            "temps partiel",
            "population active",
            "job vacancy",
            "job opening",
            "job loss",
            "job gain",
            "job posting",
            "vacant position",
            "work from home",
            "working from home",
            "telework*",
            "remote work*",
            "poste vacant",
            "poste a pourvoir",
            "remuneration hebdomadaire",
            "gain hebdomadaire",
            "teletravail*",
            "travaille a domicile",
            "travaillent a domicile",
            "travailler a domicile",
        ),
        (
            PlanStep(
                "statcan_indicators_get_indicators",
                "latest Labour Force Survey headline: query='unemployment rate' (or "
                "'employment'), geo_code for a province",
            ),
            PlanStep("wds_search_cubes", "LFS tables by province, CMA, industry or age"),
            PlanStep(
                "wds_search_cubes",
                "job vacancies, the vacancy rate and payroll employees by province, industry "
                "or occupation (Job Vacancy and Wage Survey, JVWS, not the LFS): "
                "query='job vacancies'",
                _VACANCY_TERMS,
                cues=_VACANCY_TERMS,
            ),
            PlanStep(
                "ab_economic_list_tables", "Alberta dashboard tables, when the question is Alberta"
            ),
            PlanStep(
                "ab_economic_get_data", "Alberta dashboard series: table from the step before"
            ),
            PlanStep(
                "rdaas_search_classifications",
                "NAICS or NOC codes to name an industry or job",
                ("industry", "occupation", "noc", "naics", "profession"),
            ),
            PlanStep(
                "minimum_wage_get_rates",
                "minimum wage by province: today's with no date, on_date for a past day, "
                "start_date and end_date for every change",
                _MINIMUM_WAGE_TERMS,
                cues=_MINIMUM_WAGE_TERMS,
            ),
            PlanStep(
                "jobbank_search_occupations",
                "Job Bank wages for an occupation: query (job title or NOC code) gives the NOC "
                "2021 code",
                ("wage", "salary", "occupation", "job bank", "salaire", "guichet-emplois"),
            ),
            PlanStep(
                "jobbank_get_wages",
                "low, median and high wage of that NOC code by economic region or province",
                ("wage", "salary", "economic region", "salaire", "guichet-emplois"),
            ),
            PlanStep(
                "statcan_reference_search_documents",
                "LFS concepts and definitions (involuntary part-time, discouraged searchers, "
                "class of worker...): query='Guide to the Labour Force Survey' (71-543-G)",
                _DEFINITION_TERMS,
            ),
            PlanStep(
                "statcan_reference_get_section_text",
                "the Guide's own text for the concept: publication='71-543-G', query=<the "
                "concept> (e.g. 'involuntary part-time')",
                _DEFINITION_TERMS,
            ),
            PlanStep(
                "wds_get_cube_metadata",
                "the supplementary unemployment rates R1 to R8 are defined in the footnotes of "
                "table 14-10-0077-01 (not in the LFS guide): product_id='14-10-0077-01', "
                "footnote_limit=20",
                _SUPPLEMENTARY_RATE_TERMS,
                (r"\br[1-8]\b",),
            ),
        ),
        (
            "LFS monthly estimates are survey based with sampling error; small areas use 3-month averages.",
        ),
        # The department's name is not a labour-market question, and a province's pay
        # disclosure list is the public_salaries topic's.
        shadows=(
            "employment and social development canada",
            "emploi et developpement social canada",
            *_PUBLIC_SALARY_TERMS,
        ),
    ),
    Topic(
        "rates",
        "Interest rates, exchange rates and markets",
        (
            "interest rate",
            "policy rate",
            "overnight rate",
            "rate hike",
            "rate cut",
            "mortgage rate",
            "bank of canada",
            "exchange rate",
            "canadian dollar",
            "us dollar",
            "usd",
            "loonie",
            "fx",
            "bond",
            "yield curve",
            "prime rate",
            "taux directeur",
            "taux d'interet",
            "hausse des taux",
            "baisse des taux",
            "taux hypothecaire",
            "banque du canada",
            "taux de change",
            "dollar canadien",
            "dollar americain",
            "obligation",
            *_BFS_TERMS,
        ),
        (
            PlanStep("boc_search_series", "find the Valet series (e.g. FXUSDCAD, V39079)"),
            PlanStep("boc_get_observations", "pull the series for the period"),
            PlanStep(
                "boc_search_groups",
                "Banking and Financial Statistics tables are Valet groups named by table code: "
                "query='chartered banks', 'monetary aggregates' or a code (A4_RATES_MONTHLY "
                "lending rates, C1_MONTHLY bank assets, E1_MONTHLY money supply)",
                _BFS_TERMS,
            ),
            PlanStep(
                "boc_get_group_observations",
                "that table's series together: group_name from the step before",
                _BFS_TERMS,
            ),
        ),
    ),
    Topic(
        "outlook",
        "Expectations and forecasts: Bank of Canada surveys and projections",
        (
            "expect*",
            "forecast*",
            "projection*",
            "outlook",
            "gdp forecast",
            "inflation forecast",
            "growth forecast",
            "business outlook survey",
            "business sentiment",
            "business confidence",
            "consumer expectations",
            "consumer sentiment",
            "bos",
            "csce",
            "monetary policy report",
            "mpr",
            "staff projection*",
            "anticipation*",
            "attentes",
            "prevision*",
            "prevoi*",
            "prevoir",
            "inflation expectation*",
            "attentes d'inflation",
            "perspectives des entreprises",
            "attentes des consommateurs",
            "rapport sur la politique monetaire",
            "rpm",
            "epe",
            "ecac",
            "projections du personnel",
        ),
        (
            PlanStep(
                "boc_get_business_outlook",
                "Business Outlook Survey: firms' expectations for sales, prices, wages and "
                "inflation, newest quarter (quarter='2026Q3' for another)",
                ("business*", "firm*", "compan*", "bos", "entreprise*", "epe"),
            ),
            PlanStep(
                "boc_get_consumer_expectations",
                "Canadian Survey of Consumer Expectations: households' inflation expectations "
                "at 1, 2 and 5 years, wages, jobs and spending, newest quarter",
                ("consumer*", "household*", "csce", "consommateur*", "menage*", "ecac"),
            ),
            PlanStep(
                "boc_get_mpr_projection",
                "Monetary Policy Report projections: real GDP growth and CPI inflation, newest "
                "Report (report='2026M10' for another)",
                (
                    "forecast*",
                    "gdp",
                    "bank of canada",
                    "banque du canada",
                    "mpr",
                    "monetary policy report",
                    "prevision*",
                    "rpm",
                    "rapport sur la politique monetaire",
                ),
            ),
            PlanStep(
                "boc_get_staff_projections",
                "staff economic projections by vintage (released with a five-year lag), for "
                "forecast evaluation",
                ("staff", "vintage*", "real-time", "personnel", "millesime*"),
            ),
        ),
        (
            (
                "Survey answers are expectations, not forecasts. The Monetary Policy Report "
                "projection is the Bank's base case; staff projections are released five years "
                "late and are not the Report's projection."
            ),
        ),
        # A weather forecast, life expectancy, population projections and wait
        # times are other topics' questions.
        (
            "weather forecast",
            "previsions meteo",
            "prevision meteo",
            "life expectancy",
            "esperance de vie",
            "population projection",
            "projections demographiques",
            "wait times",
            "temps d'attente",
        ),
        patterns=(
            (
                r"\b(?P<who>business\w*|firms?|compan\w+|consumers?|households?|entreprises?"
                r"|consommateurs?|menages?)\b.*\b(?:expect\w*|anticip\w*|sentiment|confiden\w+"
                r"|confiance)\b"
            ),
            (
                r"\b(?P<bank>bank of canada|banque du canada)\b.*\b(?:forecast\w*|project\w*"
                r"|prevo\w*|prevision\w*|expect\w*)\b"
            ),
            # "Que prévoit la Banque du Canada ...": the verb comes first.
            (
                r"\b(?:forecast\w*|project\w*|prevo\w*|prevision\w*|expect\w*)\b.*"
                r"\b(?P<bank_after>bank of canada|banque du canada)\b"
            ),
        ),
    ),
    Topic(
        "international",
        "Canada compared with other countries",
        (
            "compared to other countries",
            "compared with other countries",
            "g7",
            "oecd",
            "world bank",
            "international comparison",
            "peer countries",
            "ppp",
            "comparaison internationale",
            "banque mondiale",
            "ocde",
            "autres pays",
            "pays du g7",
            "bis",
            "bri",
            "debt service ratio",
            "credit-to-gdp gap",
            "policy rates",
            "economic outlook",
            "oecd projections",
            "productivity",
            "unit labour costs",
            "tax-to-gdp",
            "leading indicator",
            "perspectives economiques",
            "productivite",
            "eurostat",
            "ecb",
            "european central bank",
            "deposit facility rate",
            "bce",
            "banque centrale europeenne",
            "european union",
            "euro area",
            "eurozone",
            "union europeenne",
            "zone euro",
            "ilo",
            "ilostat",
            "international labour organization",
            "organisation internationale du travail",
            "oit",
            "australian bureau of statistics",
            "imf",
            "international monetary fund",
            "world economic outlook",
            "weo",
            "fmi",
            "fonds monetaire international",
            "perspectives de l'economie mondiale",
            "compared with canada",
            "compared to canada",
            "compare with canada",
            "par rapport au canada",
        ),
        (
            PlanStep(
                "who_compare_countries",
                "Canada beside other countries on a WHO health indicator (life expectancy, "
                "health spending)",
                terms=_HEALTH_MEASURES,
                cues=_HEALTH_MEASURES,
            ),
            PlanStep("worldbank_search_indicators", "find the indicator code (query by words)"),
            PlanStep(
                "worldbank_get_canada_series",
                "Canada's series for the indicator, compared with G7 or OECD countries",
            ),
            PlanStep(
                "bis_compare_countries",
                "Canada beside G7 or other economies on a BIS indicator (policy rate, debt "
                "service ratio, credit, house prices, inflation, exchange rate)",
            ),
            PlanStep(
                "oecd_compare_countries",
                "Canada beside G7 or OECD countries on an OECD indicator (Economic Outlook "
                "projections, productivity, unit labour costs, PPPs, tax-to-GDP, house prices, "
                "leading indicator)",
            ),
            PlanStep(
                "eurostat_compare",
                "the EU, the euro area or European countries on a headline indicator (GDP "
                "growth, HICP inflation, unemployment, debt, house prices), with the Canadian "
                "series to pair with",
                terms=(
                    "eurostat",
                    "european union",
                    "euro area",
                    "eurozone",
                    "europe",
                    "union europeenne",
                    "zone euro",
                    "hicp",
                    "ipch",
                ),
            ),
            PlanStep(
                "ecb_get_indicator",
                "the euro area series by indicator (deposit_facility_rate, estr, eur_cad, "
                "hicp_inflation, m3_growth): ECB key rates, the euro in Canadian dollars, HICP, "
                "money and credit, with the Canadian series to pair with",
                terms=(
                    "ecb",
                    "european central bank",
                    "deposit facility",
                    "estr",
                    "bce",
                    "banque centrale europeenne",
                ),
            ),
            PlanStep(
                "ilo_compare_countries",
                "Canada beside G7 or other countries on an ILOSTAT labour indicator "
                "(unemployment, youth unemployment, participation, employment rate, hours "
                "worked, earnings and minimum wage in PPP dollars, labour income share)",
                terms=(
                    "ilo",
                    "ilostat",
                    "unemployment",
                    "labour force",
                    "labor force",
                    "participation",
                    "employment rate",
                    "hours worked",
                    "minimum wage",
                    "earnings",
                    "wages",
                    "neet",
                    "chomage",
                    "taux d'activite",
                    "taux d'emploi",
                    "heures travaillees",
                    "salaire minimum",
                    "oit",
                ),
            ),
            PlanStep(
                "abs_get_indicator",
                "Australia's figure from the ABS by indicator (cpi_inflation, "
                "trimmed_mean_inflation, unemployment_rate, gdp_quarterly_growth, ...), with "
                "the Canadian table to pair with",
                terms=("australia", "australian", "australie", "australien", "abs"),
            ),
            PlanStep(
                "imf_search_datasets",
                "find the IMF dataset id (query by words; IMF figures, not StatCan's)",
                terms=(
                    "imf",
                    "international monetary fund",
                    "world economic outlook",
                    "weo",
                    "fmi",
                    "fonds monetaire international",
                    "perspectives de l'economie mondiale",
                ),
            ),
            PlanStep(
                "imf_search_series",
                "Canada's series in that dataset, newest value of each",
                terms=(
                    "imf",
                    "international monetary fund",
                    "world economic outlook",
                    "weo",
                    "fmi",
                    "fonds monetaire international",
                    "perspectives de l'economie mondiale",
                ),
            ),
            PlanStep(
                "imf_get_data",
                "IMF observations for one series key (last_n or start_period)",
                terms=(
                    "imf",
                    "international monetary fund",
                    "world economic outlook",
                    "weo",
                    "fmi",
                    "fonds monetaire international",
                    "perspectives de l'economie mondiale",
                ),
            ),
        ),
        patterns=(COUNTRY_COMPARISON,),
    ),
    Topic(
        "united_kingdom",
        "United Kingdom comparators (ONS)",
        (
            "united kingdom",
            "uk",
            "britain",
            "british",
            "england",
            "ons",
            "office for national statistics",
            "cpih",
            "royaume-uni",
            "angleterre",
        ),
        (
            PlanStep(
                "ons_get_indicator",
                "the UK figure by indicator (cpi_inflation, cpih_inflation, "
                "gdp_quarterly_growth, unemployment_rate, regular_pay_growth, ...), with the "
                "Canadian table to pair with",
            ),
            PlanStep("ons_search_series", "find an ONS series id (CDID) for any other UK measure"),
            PlanStep("ons_get_series", "pull an ONS series by id for the same periods"),
        ),
        (
            (
                "UK and Canadian definitions differ: the UK unemployment rate is a three-month "
                "average for ages 16 and over, Canada's Labour Force Survey a single month for "
                "15 and over; the UK CPI leaves out owner occupiers' housing costs, which "
                "Canada's CPI and the UK's CPIH include; Canada's quarterly GDP growth is "
                "annualized, the UK's is not."
            ),
        ),
        # Trade with the United Kingdom is CIMT's, not a UK statistic.
        shadows=(
            "british columbia",
            "to the united kingdom",
            "from the united kingdom",
            "with the united kingdom",
            "to the uk",
            "from the uk",
            "with the uk",
            "vers le royaume-uni",
            "en provenance du royaume-uni",
            "avec le royaume-uni",
        ),
    ),
    Topic(
        "united_states",
        "United States comparators (Federal Reserve)",
        (
            "united states",
            "american",
            "federal reserve",
            "federal funds",
            "fed funds",
            "fomc",
            "treasury yield*",
            "us treasury",
            "etats-unis",
            "americain",
            "americaine",
            "reserve federale",
            "fonds federaux",
        ),
        (
            PlanStep(
                "fed_get_indicator",
                "the US series by indicator (fed_funds_rate, treasury_2y, treasury_10y, "
                "cad_per_usd, industrial_production, capacity_utilization, m2_money_stock), "
                "with the Canadian series to set beside it",
            ),
            PlanStep("fed_search_series", "find a Federal Reserve series id for any other measure"),
            PlanStep("fed_get_series", "pull Federal Reserve series by id for the same dates"),
        ),
        (
            (
                "The Fed's H.10 rate is the noon buying rate in New York, the Bank of Canada's "
                "FXUSDCAD a daily average, so the two differ slightly on the same day. The US has "
                "an industrial production index; Canada's closest measure is monthly GDP by "
                "industry."
            ),
        ),
        # Trade with the United States is CIMT's, not a US statistic.
        shadows=(
            "to the united states",
            "from the united states",
            "with the united states",
            "vers les etats-unis",
            "en provenance des etats-unis",
            "avec les etats-unis",
            # US measures on trade are the Federal Register's.
            "decret presidentiel americain",
            "proclamation presidentielle americaine",
            "droit antidumping americain",
            "droit compensateur americain",
            *US_MEASURE_TERMS,
            *_NORTH_AMERICAN,
        ),
    ),
    Topic(
        "economy",
        "GDP, trade and industry output",
        (
            "gdp",
            "economy",
            "economic growth",
            "recession",
            *_TRADE_TERMS,
            *_DUTY_TERMS,
            "industry",
            "manufacturing",
            "fabrication",
            "retail sales",
            "vente au detail",
            "produit interieur brut",
            "pib",
            "economie",
            "croissance",
            "commerce",
            "commerce interieur",
            "internal trade",
            "interprovincial trade",
        ),
        (
            PlanStep("statcan_daily_get_releases", "what StatCan released recently on the topic"),
            PlanStep("wds_search_cubes", "GDP by industry, trade, retail tables"),
            PlanStep("wds_get_data_from_vectors", "pull the series once vectors are known"),
            PlanStep(
                "sdmx_get_structure",
                "a table's dimensions for a filtered SDMX query: product_id from the search",
            ),
            PlanStep(
                "sdmx_space_search",
                "internal (interprovincial) trade flows: query='internal trade', "
                "space='stcshared', tenant='cith'",
                ("internal trade", "interprovincial trade", "commerce interieur"),
            ),
            PlanStep(
                "cimt_search_commodities",
                "HS code of the commodity (and cimt_search_partners for a country code)",
                _TRADE_TERMS,
            ),
            PlanStep(
                "cimt_get_periods", "latest month in the trade database, as 'YYYY-MM'", _TRADE_TERMS
            ),
            PlanStep(
                "cimt_get_trade",
                "exports or imports by HS commodity, partner and province: direction='exports' "
                "or 'imports', from_period and to_period ('YYYY-MM'), optional hs_code, partner",
                _TRADE_TERMS,
            ),
            PlanStep(
                "cbsa_tariff_lookup",
                "Canada's duty rates: tariff_item is the same HS code (MFN, General and "
                "CUSMA, CETA, CPTPP ... rates); cbsa_tariff_search finds it by words",
                _TARIFF_TERMS,
            ),
            PlanStep("rdaas_search_classifications", "NAICS codes for the industry"),
            PlanStep(
                "ab_economic_list_indicators", "Alberta dashboard, when the question is Alberta"
            ),
            PlanStep(
                "statcan_reference_get_section_text",
                "how GDP and the national and provincial accounts are measured: "
                "publication='13-017-X' (Guide to the Income and Expenditure Accounts) or "
                "'13-607-X' (Macroeconomic Accounts methodological guide), query=<the concept>",
                (*_DEFINITION_TERMS, *_ACCOUNTS_METHOD_TERMS),
            ),
            PlanStep(
                "statcan_reference_get_section_text",
                "how national GDP by industry is allocated to the provinces (net output, gross "
                "output and selected factor incomes approaches): publication='15-203-X' (PDF), "
                "query='gross output approach'",
                _PROVINCIAL_ALLOCATION_TERMS,
            ),
        ),
        shadows=(
            *US_TARIFF_TERMS,
            "n'importe",
            "peu importe",
            # Reading a file into a program, not trade.
            "import data",
            "import a csv",
            "import a statcan",
            "import statcan",
        ),
    ),
    Topic(
        "population",
        "Population, census and demographics",
        (
            "population",
            "census",
            "demograph*",
            "median age",
            "language",
            "household",
            "income",
            "indigenous",
            "recensement",
            "menage",
            "revenu",
            "langue",
            "autochtone",
            "geosuite",
            "dissemination area*",
            "dissemination block*",
            "census tract*",
            "aire de diffusion",
            "ilot de diffusion",
            "secteur de recensement",
            "mother tongue",
            "speak english",
            "speak french",
            "parlent francais",
            "parlent anglais",
            "french speaker",
            "english speaker",
            "francophone*",
            "anglophone*",
        ),
        (
            PlanStep(
                "wds_get_data_from_cube_coord",
                CENSUS_COUNTS_STEP,
                ("dwelling*", "land area", "density", "logement*", "superficie", "densite"),
            ),
            PlanStep(
                "wds_get_data_from_cube_coord",
                CENSUS_AGE_STEP,
                ("median age", "average age", "mean age", "age median", "age moyen"),
            ),
            PlanStep("wds_get_data_from_cube_coord", CENSUS_INCOME_STEP, ("income", "revenu*")),
            PlanStep(
                "statcan_census_profile_search_geography",
                "find the census area's DGUID for what the tables above lack (other "
                "characteristics, dissemination areas, forward sortation areas, health "
                "regions...): level='census_subdivisions' (a municipality), "
                "'census_metro_areas' or 'canada_provinces_territories', and query=<place>",
            ),
            PlanStep(
                "statcan_census_profile_search_characteristic",
                "find the characteristic code (query='median age', 'household income'...)",
            ),
            PlanStep(
                "statcan_census_profile_get_data",
                "2021 values (30 to 45 s, then kept): geography_codes of any levels in one call, "
                "and characteristic_codes",
            ),
            PlanStep(
                "toronto_get_neighbourhood_profile",
                "census indicators for one of the 140 neighbourhoods on open.toronto.ca (census "
                "2016 to 2001): neighbourhood=<name or number>, characteristic or topic",
                ("neighbourhood", "neighborhood", "quartier"),
            ),
            PlanStep(
                "toronto_compare_neighbourhoods",
                "one Neighbourhood Profiles row across all 140 neighbourhoods on "
                "open.toronto.ca, ranked: characteristic=<exact label>, e.g. 'Renter' with "
                "divide_by_parent=True for the renter share",
                (
                    "renter share",
                    "share of renters",
                    "renters",
                    "rank*",
                    "compare neighbourhoods",
                    "which neighbourhood*",
                    "part de locataires",
                    "locataires",
                    "classement",
                ),
            ),
            PlanStep("borealis_search_ivt", "older or custom census tables in Beyond 20/20 format"),
            PlanStep(
                "statcan_census_profile_archive_list_geography_levels",
                "2001-2016 census profile bulk files: year=2001, 2006, 2011 or 2016",
                ("2001", "2006", "2011", "historical census"),
            ),
            PlanStep(
                "statcan_geosuite_query",
                "2016 (or 1996-2021) census geography from the GeoSuite (re-hosted): codes, unique "
                "IDs, names, hierarchy and population or dwellings by CSD, CT, DA or DB: "
                "year=2016, table='CSD', filters={'PRUID': ['35']} or name_contains=<place>",
                _CENSUS_GEOGRAPHY_TERMS,
            ),
            PlanStep(
                "rdaas_get_classification_categories_detailed",
                "the official 2016 Standard Geographical Classification on StatCan's own service "
                "(provinces, CDs, CSDs; 5,474 codes, retired): "
                "classification_id='XsUsR9DJcyfpbpgz' (version 2016.1.0), query=<place or code>",
                ("standard geographical classification", "sgc", "cgt", *_CENSUS_GEOGRAPHY_TERMS),
            ),
            PlanStep(
                "statcan_geo_list_services",
                "census boundary maps and geography layers: year=2021",
                ("boundary", "boundaries", "map", "limites", "carte"),
            ),
            PlanStep(
                "wds_search_cubes",
                "population estimates after the census: metro areas and agglomerations, July 1 "
                "(17-10-0148); Canada and provinces only, quarterly (17-10-0009; migration "
                "17-10-0040)",
                ("population estimate", "estimates", "migration", "growth", "quarterly"),
                (_RECENT_POPULATION,),
            ),
        ),
        (
            "Census boundaries change between 2016 and 2021; check the area matches before comparing.",
        ),
        # Low income is the poverty topic's, not a question about household income levels.
        shadows=("low income", "faible revenu"),
        patterns=(_PEOPLE_LIVING,),
    ),
    Topic(
        "first_nations",
        "First Nations: profiles, registered population and drinking water advisories",
        (
            "first nation*",
            "indian band",
            "band number",
            "tribal council",
            "indian act",
            "on reserve",
            "off reserve",
            "drinking water advisor*",
            "boil water",
            "premiere nation",
            "conseil tribal",
            "loi sur les indiens",
            "eau potable",
        ),
        (
            PlanStep(
                "isc_search_first_nations",
                "the First Nation's band number (query by name or province)",
            ),
            PlanStep(
                "isc_get_first_nation_profile",
                "reserves, tribal council, chief and council: band_number from the step before",
                ("reserve", "chief", "council", "governance", "chef", "conseil"),
            ),
            PlanStep(
                "isc_get_registered_population",
                "registered population on and off reserve, by sex",
                ("population", "registered", "inscrit*"),
            ),
            PlanStep(
                "isc_list_drinking_water_advisories",
                "long-term drinking water advisories, current or lifted",
                ("water", "advisor*", "eau", "avis"),
            ),
            PlanStep(
                "isc_list_short_term_advisories",
                "short-term drinking water advisories south of 60",
                ("short-term", "court terme", "boil", "ebullition"),
            ),
            PlanStep(
                "statcan_census_profile_search_geography",
                "census counts for the community: level='census_subdivisions' (reserves are census "
                "subdivisions), query=<reserve name>",
                ("census", "recensement"),
            ),
        ),
        (
            (
                "Registered population counts people registered under the Indian Act "
                "wherever they live; census counts are the people enumerated in a place."
            ),
        ),
    ),
    Topic(
        "immigration",
        "Immigration and Express Entry",
        (
            "immigration",
            "immigrant",
            "express entry",
            "permanent resident",
            "refugee",
            "study permit",
            "work permit",
            "visa",
            "citizenship",
            "citoyennete",
            "crs",
            "asylum",
            "international student",
            "etudiant etranger",
            "etudiant international",
            "resident permanent",
            "refugie",
            "demandeur d'asile",
            "demande d'asile",
            "permis d'etudes",
            "permis de travail",
            "entree express",
            "processing time",
            "delai de traitement",
        ),
        (
            PlanStep(
                "ircc_monthly_list_tables",
                "table_id: monthly permanent residents, study/work permits, asylum claims; "
                "permits held on December 31: query='year_end'",
            ),
            PlanStep("ircc_monthly_query", "query that table_id by year_from, year_to and filters"),
            PlanStep(
                "ircc_list_express_entry_rounds",
                "Express Entry draws and CRS cutoffs",
                ("express entry", "crs", "entree express"),
            ),
            PlanStep(
                "ircc_processing_get_time",
                "IRCC's current processing time: application_type from "
                "ircc_processing_list_application_types (work_extension, cec...), country "
                "for visitor visas and permits from outside Canada",
                ("processing time", "how long", "delai de traitement", "delais de traitement"),
            ),
            PlanStep("wds_search_cubes", "StatCan population estimates of immigrants and NPRs"),
        ),
    ),
    Topic(
        "health",
        "Health system",
        (
            "health",
            "hospital",
            "wait time",
            "physician",
            "doctor",
            "nurse",
            "emergency",
            "readmission",
            "mortality",
            "life expectancy",
            "home care",
            "long-term care",
            "nursing home",
            "retirement home",
            "sante",
            "esperance de vie",
            "mortalite",
            "hopital",
            "temps d'attente",
            "medecin",
            "infirmi*",
            "urgence",
            "soins a domicile",
            "soins de longue duree",
            "maison de retraite",
            "chsld",
        ),
        (
            PlanStep("cihi_search_indicators", "CIHI indicator for the measure"),
            PlanStep("cihi_get_indicator_data", "values by province or region"),
            PlanStep("wds_search_cubes", "StatCan health survey and vital statistics tables"),
            PlanStep("ckan_search_datasets", "Health Canada and PHAC data: portal='federal'"),
        ),
        (),
        (
            "list of hospitals",
            "hospital locations",
            # Counts of providers are the health_workforce topic's.
            "health workforce",
            "number of physicians",
            "number of nurses",
            "physicians per 100*",
            "physician supply",
            "family physician*",
            "family doctor*",
            "registered nurse*",
            "nurse practitioner*",
            "licensed practical nurse*",
            "nursing workforce",
            "ressources humaines en sante",
            "main d'oeuvre de la sante",
            "nombre de medecins",
            "medecins de famille",
            "personnel infirmier",
            "infirmieres autorisees",
            "infirmieres praticiennes",
            *_HOW_MANY_PROVIDERS,
        ),
    ),
    Topic(
        "bank_returns",
        "OSFI financial returns: banks, insurers and trust companies, by institution",
        (
            "osfi",
            "bsif",
            "bank assets",
            "bank balance sheet",
            "royal bank",
            "insurer capital",
            "leverage ratio",
            "cet1",
            "actif des banques",
            "bilan des banques",
            "ratio de levier",
        ),
        (
            PlanStep("osfi_list_returns", "the return that holds the figure, e.g. banks:M4"),
            PlanStep("osfi_search_data_points", "the line item's data point address"),
            PlanStep("osfi_get_data", "values by institution or industry total"),
        ),
    ),
    Topic(
        "drug_prices",
        "Prescription drug prices and pharmaceutical markets",
        (
            "drug price",
            "drug cost",
            "medicine price",
            "patented drug",
            "patented medicine",
            "pharmaceutical",
            "pmprb",
            "prix des medicaments",
            "medicament brevete",
            "pharmaceutique",
            "cepmb",
        ),
        (
            PlanStep("pmprb_list_report_tables", "PMPRB price index, price ratios, sales, R&D"),
            PlanStep("pmprb_get_report_table", "the table's figures: year and table from the list"),
            PlanStep("pmprb_search_patented_medicines", "a drug's PMPRB price review status"),
            PlanStep("cihi_search_indicators", "public drug program spending (CIHI)"),
            PlanStep("wds_search_cubes", "StatCan CPI for prescribed medicines"),
        ),
    ),
    Topic(
        "public_health",
        "Public health surveillance: respiratory viruses, overdoses, infectious disease",
        (
            "influenza",
            "flu",
            "covid",
            "rsv",
            "wastewater",
            "opioid",
            "overdose",
            "measles",
            "mpox",
            "tuberculosis",
            "vaccin*",
            "outbreak",
            "notifiable",
            "grippe",
            "rougeole",
            "surdose",
            "opioide",
            "eaux usees",
            "tuberculose",
            "eclosion",
            "vrs",
            "virus respiratoire",
            "declaration obligatoire",
        ),
        (
            PlanStep("phac_infobase_list_datasets", "PHAC Health Infobase dashboard data files"),
            PlanStep("phac_infobase_query", "filter by province, date range and column values"),
            PlanStep("ckan_search_datasets", "other PHAC open data: portal='federal'"),
        ),
        (
            (
                "Surveillance counts are provisional and revised weekly or quarterly; suppressed "
                "cells ('Suppr.', 'X', 'Mas.' in French files) are not zeros, and provinces "
                "report on different schedules."
            ),
        ),
    ),
    Topic(
        "energy",
        "Energy production, pipelines and use",
        (
            "energy",
            "oil",
            "natural gas",
            "gas production",
            "gas well",
            "oil and gas",
            "pipeline",
            "electricity",
            *_ELECTRICITY_PRICE_TERMS,
            "power demand",
            "lng",
            "wells",
            "crude",
            "energie",
            "petrole",
            "electricite",
            "puits",
            "gaz naturel",
            "bcer",
            "bc energy regulator",
            "montney",
            "ontario energy board",
            "oeb",
            "saidi",
            "saifi",
            "power outage",
            "regulated price plan",
            "commission de l'energie de l'ontario",
        ),
        (
            PlanStep(
                "oeb_list_datasets",
                "Ontario Energy Board utility files: reliability (SAIDI/SAIFI), customers, "
                "scorecards, licences; query=<topic>",
                ("ontario energy board", "oeb", "saidi", "saifi", "power outage"),
            ),
            PlanStep(
                "oeb_rates",
                "Ontario utility rates or Regulated Price Plan prices: table='electricity_residential', "
                "'natural_gas_residential' or 'rpp_time_of_use'",
                ("regulated price plan", "rpp"),
            ),
            PlanStep(
                "cer_list_datasets",
                "CER pipeline throughput, exports and tolls",
                ("pipeline", "lng", "crude"),
            ),
            PlanStep(
                "electricity_ontario_get_prices",
                "Ontario zonal electricity prices (day-ahead, real-time)",
                _ELECTRICITY_PRICE_TERMS,
            ),
            PlanStep(
                "electricity_ontario_get_hourly_demand",
                "Ontario electricity demand (IESO)",
                ("electricity", "electricite", "power demand"),
            ),
            PlanStep(
                "electricity_quebec_get_demand",
                "Quebec electricity demand (Hydro-Quebec)",
                ("electricity", "electricite", "power demand"),
            ),
            PlanStep(
                "electricity_quebec_list_facilities",
                "water flows at Hydro-Quebec dams and generating stations",
                ("dam", "water flow", "spillway", "debit", "barrage", "reservoir"),
            ),
            PlanStep(
                "electricity_alberta_get_pool_price",
                "Alberta hourly pool price and internal load (AESO; non-commercial use only)",
                ("aeso", "pool price", "prix du pool"),
                (
                    r"\balberta\b.*\b(electric\w*|power|pool)\b",
                    r"\b(electric\w*|power)\b.*\balberta\b",
                ),
            ),
            PlanStep(
                "electricity_alberta_get_supply_demand",
                "Alberta generation by fuel, interchange and load right now (AESO)",
                ("aeso",),
                (r"\balberta\b.*\b(wind|solar|generation|intertie|interchange)\b",),
            ),
            PlanStep(
                "aer_get_production_volumes_link",
                "Alberta production volumes: product='oil', 'gas'...",
                ("oil", "natural gas", "gas production", "wells", "puits", "petrole"),
            ),
            PlanStep(
                "aer_st98_list_tables",
                "AER's Alberta Energy Outlook (ST98): reserves, oil sands and gas forecasts",
                (
                    "forecast",
                    "outlook",
                    "reserves",
                    "oil sands",
                    "bitumen",
                    "prevision",
                    "perspectives",
                    "sables bitumineux",
                ),
            ),
            PlanStep(
                "bcer_get_production",
                "British Columbia gas, oil and water production by month for a well, operator, "
                "area or the province: well_authorization, operator, from_period",
                ("bcer", "bc energy regulator", "montney", "colombie-britannique"),
                (
                    r"\b(bc|british columbia)\b.*\b(wells?|gas|oil|production|montney)\b",
                    r"\b(wells?|gas|oil|production|montney)\b.*\b(bc|british columbia)\b",
                ),
            ),
            PlanStep(
                "bcer_search_wells",
                "British Columbia wells (BCER well index): authorization number, UWI, status, "
                "operator, area; also bcer_get_drilling_records, bcer_get_fracture_records",
                ("bcer", "bc energy regulator", "montney", "colombie-britannique"),
                (
                    r"\b(bc|british columbia)\b.*\bwells?\b",
                    r"\bwells?\b.*\b(bc|british columbia)\b",
                ),
            ),
            # One step for each province Petrinex covers, kept only when the question names it:
            # the tool reads Alberta unless `jurisdiction` says otherwise.
            PlanStep(
                "petrinex_summarize_production",
                "Alberta volumes (Petrinex)",
                _OIL_GAS_TERMS,
                args=(("jurisdiction", "AB"),),
                places=("Alberta",),
                cues=("petrinex", "alberta"),
            ),
            PlanStep(
                "petrinex_summarize_production",
                "Saskatchewan oil and gas volumes (Petrinex)",
                _OIL_GAS_TERMS,
                args=(("jurisdiction", "SK"),),
                places=("Saskatchewan",),
                cues=("petrinex", "saskatchewan"),
            ),
            PlanStep(
                "sdmx_space_search",
                "CCEI energy information flows (efficiency, supply): query=<topic>",
            ),
            PlanStep("nrcan_energy_use_list_products", "energy use by sector and province"),
            PlanStep("wds_search_cubes", "StatCan energy supply and disposition tables"),
        ),
        (
            (
                "Electricity demand and prices cover Ontario (IESO), Quebec (Hydro-Quebec) and "
                "Alberta (AESO) only; AESO and Hydro-Quebec data are for non-commercial use."
            ),
            (
                "BCER's well and production files (bcer_) state no licence and its website terms "
                "ask for written permission to reproduce them: use them for personal or "
                "internal analysis and check with BCER before redistributing."
            ),
        ),
    ),
    Topic(
        "environment",
        "Weather, climate and natural hazards",
        (
            "weather",
            "climate",
            "temperature",
            "precipitation",
            "rain",
            "snow",
            "air quality",
            "wildfire",
            "fire",
            "flood",
            "earthquake",
            *_TIDE_TERMS,
            "meteo",
            "climat",
            "qualite de l'air",
            "feu de foret",
            "incendie",
            "inondation",
            "seisme",
            "tremblement de terre",
            "streamflow",
            "river",
            "riviere",
            "cours d'eau",
            "debit journalier",
            "hydrometric",
            "weather forecast",
            "previsions meteo",
            "aqhi",
            "air quality health index",
            "cote air sante",
            "groundwater",
            "eaux souterraines",
            "snowpack",
            "snow water equivalent",
            "snow survey",
        ),
        (
            PlanStep(
                "bc_env_get_aqhi",
                "British Columbia AQHI now and forecasts by area",
                ("aqhi", "air quality health index", "cote air sante"),
            ),
            PlanStep(
                "bc_env_list_snow_stations",
                "BC snow weather stations (snow water equivalent, depth)",
                ("snowpack", "snow water equivalent", "snow survey"),
            ),
            PlanStep(
                "bc_env_list_wells",
                "BC groundwater observation wells and their water levels",
                ("groundwater", "eaux souterraines"),
            ),
            PlanStep("bc_env_list_streamflow_gauges", "BC provincial hydrometric gauges"),
            PlanStep(
                "eccc_search_collections",
                "ECCC weather, climate, hydrometric, air quality: query=<topic>",
                _WEATHER_TERMS,
            ),
            PlanStep(
                "eccc_query_items",
                "observations for a station or area: collection_id from the step before",
                _WEATHER_TERMS,
            ),
            PlanStep(
                "cwfis_get_situation_report",
                "national wildfire situation and season totals",
                _FIRE_TERMS,
            ),
            PlanStep(
                "ab_wildfire_summarize_fires",
                "Alberta fires this season by status, cause and size class",
                _FIRE_TERMS,
            ),
            PlanStep(
                "ab_wildfire_get_fires",
                "Alberta fires by status, cause and size (provincial status map)",
                _FIRE_TERMS,
            ),
            PlanStep(
                "ab_wildfire_get_municipal_fires",
                "Alberta grass and brush fires municipalities report outside the forest area",
                _FIRE_TERMS,
            ),
            PlanStep(
                "ab_wildfire_get_season_statistics", "Alberta season totals by year", _FIRE_TERMS
            ),
            PlanStep(
                "ab_wildfire_get_fire_danger",
                "Alberta fire danger rating at a point: latitude, longitude "
                "(from nrcan_geo_locate)",
                ("fire danger", "fire ban", *_FIRE_TERMS),
            ),
            PlanStep(
                "ab_wildfire_get_fire_restrictions",
                "Alberta fire bans and restrictions",
                ("fire ban", "fire restriction", "interdiction de feux"),
            ),
            PlanStep("bcgw_get_active_wildfires", "current BC wildfires", _FIRE_TERMS),
            PlanStep(
                "cwfis_get_hotspots",
                "satellite fire hotspots, last 24 hours or archive",
                _FIRE_TERMS,
            ),
            PlanStep(
                "nfd_list_tables",
                "National Forestry Database fire statistics by province since 1970",
                _FIRE_TERMS,
            ),
            PlanStep(
                "cwfis_get_weather_stations", "Fire Weather Index by station or point", _FIRE_TERMS
            ),
            PlanStep(
                "earthquakes_search",
                "earthquakes by area and date",
                ("earthquake", "seisme", "tremblement de terre"),
            ),
            PlanStep(
                "dfo_iwls_search_stations",
                "tide station near the place: its station_code",
                _TIDE_TERMS,
            ),
            PlanStep(
                "dfo_iwls_get_water_levels",
                "tides and coastal water levels: station_code from the step before",
                _TIDE_TERMS,
            ),
        ),
        ("Use nrcan_geo_locate to turn a place name into coordinates for station searches.",),
        # Towns named for a river: a question about their rents is not one about water.
        shadows=("trois-rivieres", "riviere-du-loup"),
    ),
    Topic(
        "places",
        "Place names and coordinates",
        (
            "coordinates",
            "latitude",
            "longitude",
            "geocode",
            "place name",
            "toponym*",
            "coordonnees",
            "nom de lieu",
        ),
        (
            PlanStep("nrcan_geo_locate", "coordinates of a place: query=<place name>"),
            PlanStep(
                "nrcan_geo_search_names", "official place names (Canadian Geographical Names)"
            ),
        ),
    ),
    Topic(
        "minerals",
        "Mineral production and mining",
        (
            "mineral production",
            "mining",
            "mine",
            "gold",
            "copper",
            "potash",
            "nickel",
            "lithium",
            "critical minerals",
            "production miniere",
            # Bare "or" is also the English conjunction, so gold is "l'or"; "d'or" alone would
            # meet Val-d'Or.
            "l'or",
            "production d'or",
            "cuivre",
            "potasse",
            "mineraux critiques",
        ),
        (
            PlanStep(
                "nrcan_minerals_get_production", "mineral production by commodity and province"
            ),
            PlanStep("nrcan_minerals_get_series", "one commodity across years (commodity name)"),
        ),
    ),
    Topic(
        "fisheries",
        "Commercial fisheries landings",
        (
            "fisheries",
            "landings",
            "landed value",
            "fish catch",
            "commercial fishing",
            "fish landed",
            "fish caught",
            "prise de poisson",
            "peches",
            "debarquement",
            "peche commerciale",
        ),
        (
            PlanStep(
                "dfo_landings_get_landings",
                "DFO landings by year, province and species (tonnes and dollars)",
            ),
            PlanStep("dfo_landings_list_tables", "years and files of DFO's landings tables"),
            PlanStep(
                "cimt_search_commodities",
                "fish and seafood exports by HS commodity and partner",
                ("export", "exports", "exportations"),
            ),
        ),
        (
            (
                "DFO's sea fisheries table covers the Atlantic provinces and BC to 2024; the "
                "freshwater table ends in 2019. Suppressed cells are confidential, not zero."
            ),
        ),
    ),
    Topic(
        "pesticides",
        "Pesticides and residue limits",
        (
            "pesticide",
            "herbicide",
            "insecticide",
            "fungicide",
            "glyphosate",
            "maximum residue limit",
            "pmra",
            "limite maximale de residus",
        ),
        (
            PlanStep("pmra_search_products", "registered pesticide products"),
            PlanStep(
                "pmra_get_product", "one product by its registration_number, with ingredients"
            ),
            PlanStep("pmra_get_residue_limits", "maximum residue limits by chemical or food"),
        ),
    ),
    Topic(
        "border",
        "Border crossing wait times",
        (
            "border wait",
            "border crossing",
            "wait times at the border",
            "temps d'attente a la frontiere",
            "attente a la frontiere",
            "poste frontalier",
        ),
        (PlanStep("cbsa_border_wait_times", "current CBSA wait times by crossing and direction"),),
    ),
    Topic(
        "spending",
        "Government spending, procurement and finances",
        (
            "spending",
            *_DEPARTMENT_TOTALS,
            "budget",
            "expenditure",
            "main estimates",
            "supplementary estimates",
            "budget des depenses",
            "depense du gouvernement",
            "depense gouvernementale",
            "depense publique",
            "depense federale",
            "depense provinciale",
            "public accounts",
            "contract",
            "procurement",
            "tender",
            "grant",
            "transfer payment",
            "comptes publics",
            "marche public",
            "appel d'offres",
            "subvention",
            "contrat",
            "proactive disclosure",
            "divulgation proactive",
            "travel expense*",
            "hospitality expense*",
            "frais de deplacement",
            "frais d'accueil",
            "fiscal reference tables",
            "fiscal monitor",
            "federal deficit",
            *_DEBT_TERMS,
            "tableaux de reference financiers",
            "deficit federal",
            "deficit budgetaire",
            "municipal finance*",
            "municipal budget",
            "municipal spending",
            "financial information return",
            "finances municipales",
            "rapport d'information financiere",
            "depenses municipales",
        ),
        (
            PlanStep("pbo_search_publications", "PBO costings and fiscal analysis"),
            PlanStep(
                "finance_fiscal_monitor_list_issues",
                "Finance Canada monthly Fiscal Monitor issues (deficit, revenues, spending)",
                ("fiscal monitor", "federal deficit", "deficit federal"),
            ),
            PlanStep(
                "finance_frt_list_tables",
                "Fiscal Reference Tables: long federal and provincial series (table number "
                "for finance_frt_get_table)",
                ("fiscal reference tables", *_DEBT_TERMS),
            ),
            PlanStep(
                "gc_infobase_list_files",
                "Estimates, Public Accounts, program spending and FTEs",
                (*_DEPARTMENT_TOTALS, "spending by department", "depenses par ministere"),
                (_DEPARTMENT_SPENDING,),
            ),
            PlanStep(
                "gc_infobase_query",
                "a department's expenditures or FTEs: filter by organization and fiscal year",
                (*_DEPARTMENT_TOTALS, "spending by department", "depenses par ministere"),
                (_DEPARTMENT_SPENDING,),
            ),
            PlanStep(
                "disclosure_search_contracts",
                "federal contracts over $10,000 by vendor, department, fiscal year or value",
                (
                    "contract",
                    "procurement",
                    "tender",
                    "vendor",
                    "contrat",
                    "marche public",
                    "fournisseur",
                ),
            ),
            PlanStep(
                "disclosure_search_grants",
                "federal grants and contributions by recipient, program, province or riding",
                ("grant", "transfer payment", "contribution", "subvention"),
            ),
            PlanStep(
                "disclosure_search_travel",
                "travel expenses of ministers and senior officials (name, title, department)",
                (
                    "travel expense*",
                    "hospitality",
                    "frais de deplacement",
                    "frais d'accueil",
                    "depenses de voyage",
                ),
            ),
            PlanStep(
                "disclosure_search_access_requests",
                "completed access to information requests: summary, outcome, pages released",
                ("access to information", "atip", "acces a l'information", "aiprp"),
            ),
            PlanStep(
                "disclosure_search_briefing_notes",
                "titles of briefing notes sent to ministers and deputy heads",
                (
                    "briefing note*",
                    "note d'information",
                    "notes d'information",
                    "notes de breffage",
                ),
            ),
            PlanStep(
                "disclosure_search_question_period_notes",
                "answers prepared for ministers on an issue: question, suggested response",
                (
                    "question period",
                    "talking points",
                    "periode des questions",
                    "periode de questions",
                ),
            ),
            PlanStep(
                "public_accounts_search_transfer_payments",
                "what was actually paid to a recipient in one fiscal year: recipient=<words>",
                (
                    "transfer payment*",
                    "public accounts",
                    "paid to",
                    "paiements de transfert",
                    "comptes publics",
                ),
            ),
            PlanStep(
                "disclosure_summarize",
                "totals by department, vendor, recipient or fiscal year: dataset='contracts', "
                "'grants', 'travel' or 'hospitality'",
                ("top vendors", "total contract", "principaux fournisseurs"),
            ),
            PlanStep(
                "on_fir_search_lines",
                "Ontario municipal finances (FIR): find the line code, query=<label words> "
                "such as 'police total expenses'",
                (
                    "municipal finance*",
                    "municipal budget",
                    "municipal spending",
                    "financial information return",
                    "finances municipales",
                    "rapport d'information financiere",
                    "depenses municipales",
                ),
                (_FIR,),
            ),
            PlanStep(
                "on_fir_compare",
                "slc=<line code> across Ontario municipalities or years, per capita, within one "
                "tier",
            ),
        ),
        ("Federal fiscal years run April to March; match them to calendar-year data explicitly.",),
        patterns=(_DEPARTMENT_SPENDING, _FIR),
    ),
    Topic(
        "legislation",
        "Bills, votes, debates and regulations",
        (
            "bill",
            "law",
            "legislation",
            "parliament*",
            "mp",
            "senate",
            "senator",
            "vote",
            "hansard",
            "debate",
            "regulation",
            "gazette",
            "projet de loi",
            "loi",
            "parlement",
            "depute",
            "senat",
            "senateur",
            "debat",
            "reglement",
        ),
        (
            PlanStep(
                "senate_list_votes",
                "Senate votes on the bill (votes only; no Senate debates or bills)",
                ("senate", "senator", "senat", "senateur"),
            ),
            PlanStep("senate_get_vote", "how each senator voted"),
            PlanStep("ourcommons_list_members", "current MPs by province, party or riding"),
            PlanStep("ourcommons_get_member_roles", "one MP's roles, committees and history"),
            PlanStep("gazette_list_issues", "resulting regulations and notices"),
        ),
        (
            (
                "House of Commons bill status, recorded votes and Hansard are not covered; "
                "check parl.ca and ourcommons.ca."
            ),
        ),
    ),
    Topic(
        "business",
        "Businesses, corporations and trademarks",
        (
            "company",
            "corporation",
            "business",
            "firm",
            "trademark",
            "incorporat*",
            "business number",
            "platform operator",
            "entreprise",
            "societe",
            "marque de commerce",
            "compagnie",
        ),
        (
            PlanStep(
                "ised_corporations_get_corporation",
                "federal corporation details: id_or_business_number (a corporation number "
                "or 9-digit BN; there is no search by name)",
                ("corporation", "incorporat*", "business number", "societe"),
            ),
            PlanStep(
                "gleif_search_entities",
                "find a company by name: its registry number and LEI, only for companies that "
                "hold an LEI",
                ("company", "corporation", "entreprise", "societe", "compagnie"),
            ),
            PlanStep(
                "ised_cipo_search_trademarks",
                "trademark records: search_field='trademark' (or 'owner_name') and criteria",
                ("trademark", "marque de commerce"),
            ),
            PlanStep(
                "cra_digital_economy_registry_search",
                "GST/HST-registered platform operators",
                ("platform operator",),
            ),
            PlanStep("wds_search_cubes", "business counts and dynamics by industry"),
        ),
    ),
    Topic(
        "transport",
        "Transportation and vehicle safety",
        (
            "vehicle",
            "car",
            "truck",
            "road accident",
            "road death",
            "death on the road",
            "transit",
            "bus",
            "train",
            "traffic",
            "collision",
            "vehicule",
            "voiture",
            "camion",
            "accident de la route",
            "mort sur les route",
            "deces sur les route",
            "autobus",
            "circulation",
            "timetable",
            "bus schedule",
            "transit schedule",
            "train schedule",
            "departure",
            "horaire",
            "road closure",
            "highway",
            "road work",
            "fermeture de route",
            "transport en commun",
            "transport collectif",
        ),
        (
            PlanStep(
                "wds_search_cubes",
                "vehicles sold or registered: new motor vehicle sales by month (20-10-0085), new "
                "registrations by quarter, fuel type and place (20-10-0025), all registered "
                "vehicles by year, 2017 to 2025 (23-10-0308)",
                _VEHICLE_FIGURE_TERMS,
                cues=_VEHICLE_FIGURE_TERMS,
            ),
            PlanStep(
                "wds_search_cubes",
                "people killed in transport accidents, by year, Canada (13-10-0156, cause of "
                "death V01-V99)",
                _ROAD_DEATH_TERMS,
                cues=_ROAD_DEATH_TERMS,
            ),
            PlanStep(
                "transit_list_agencies",
                "the agency key for the city (transit_list_national_agencies for some 100 more)",
                _TRANSIT_TERMS,
            ),
            PlanStep(
                "transit_search_stops", "stops by name: agency (key) and query", _TRANSIT_TERMS
            ),
            PlanStep(
                "transit_get_stop_departures",
                "scheduled departures: agency and stop (stop_id) on a given date",
                _TRANSIT_TERMS,
            ),
            PlanStep(
                "ets_get_service_alerts",
                "Edmonton transit, when the question is Edmonton",
                _TRANSIT_TERMS,
            ),
            PlanStep(
                "bc_transit_get_stop_predictions",
                "BC Transit real-time (Victoria, Kelowna, Kamloops, Nanaimo...): system "
                "'bct_<city>' and stop_id or route_id",
                _TRANSIT_TERMS,
            ),
            PlanStep(
                "drivebc_search_events",
                "BC highway closures, road work and incidents now: road, area or severity",
                ("road closure", "highway", "road work", "drivebc", "fermeture de route"),
            ),
            PlanStep(
                "tc_recalls_search",
                "Transport Canada vehicle recalls: make, model, year_from, year_to",
                _VEHICLE_TERMS,
            ),
            PlanStep(
                "ckan_search_datasets",
                "collision and traffic datasets on provincial portals: portal='on', 'bc', 'qc'...; "
                "all provinces, no longer updated: portal='federal', query='National Collision "
                "Database'",
                ("traffic", "collision", "circulation", "road accident", "accident de la route"),
            ),
        ),
        shadows=("food truck", "camion de cuisine", "camion-restaurant", "camion de rue"),
    ),
    Topic(
        "city_profile",
        "A city's profile, or cities compared",
        (
            "city profile",
            "profile of a city",
            "compare cities",
            "comparing cities",
            "city comparison",
            "compare these cities",
            "profil de ville",
            "profil d'une ville",
            "comparer des villes",
            "comparaison de villes",
        ),
        (
            PlanStep(
                "city_profile",
                "population, income, rent, unemployment and crime for up to six cities in one "
                "call: cities=['Edmonton', 'Windsor, ON']",
            ),
        ),
        (
            (
                "Compare cities only on figures for the same kind of area: a municipality and its "
                "metropolitan area are different places."
            ),
        ),
    ),
    Topic(
        "crime",
        "Crime and public safety",
        (
            "crime",
            "police",
            "theft",
            "assault",
            "homicide",
            "murder",
            "meurtre",
            "public safety",
            "community safety",
            "criminalite",
            "vol",
            "agression",
            "securite",
        ),
        (
            PlanStep("wds_search_cubes", "police-reported crime by CMA (Uniform Crime Reporting)"),
            PlanStep("eps_summarize_occurrences", "Edmonton police occurrences, when Edmonton"),
            PlanStep("ckan_search_datasets", "municipal police data, e.g. portal='toronto'"),
        ),
        (),
        ("securite des produits", "avis de securite", "securite alimentaire", "vol direct"),
    ),
    Topic(
        "elections",
        "Elections and political finance",
        (
            "election",
            "candidate",
            "campaign",
            "riding",
            "electoral",
            "donation",
            "donor",
            "political contribution",
            "candidat",
            "campagne",
            "circonscription",
            "don politique",
            "dons aux partis",
            "contributions politiques",
            "financement des partis",
            "financement politique",
        ),
        (
            PlanStep(
                "elections_financial_returns_list_elections",
                "elections with returns: the election_id",
                _FINANCE_TERMS,
            ),
            PlanStep(
                "elections_financial_returns_search_candidates",
                "a candidate's return in that election_id",
                _FINANCE_TERMS,
            ),
            PlanStep(
                "elections_results_get_table",
                "federal results by riding, 2004 to 2025: election=<year>, "
                "table='district_results', 'seats' or 'turnout'",
            ),
            PlanStep(
                "elections_provincial_get_results",
                "provincial results by riding: province='qc', 'ab', 'bc', 'sk' or 'mb' "
                "(elections_provincial_list_elections lists what is covered)",
                _PROVINCIAL_TERMS,
            ),
            PlanStep(
                "elections_provincial_get_seats",
                "seats and votes by party, provincial: province as above",
                _PROVINCIAL_TERMS,
            ),
            PlanStep(
                "ckan_search_datasets",
                "poll-by-poll results: portal='federal', fq='organization:elections'",
            ),
        ),
    ),
)

CLEANTECH = Topic(
    "cleantech",
    "Clean technology and the environmental economy",
    (
        "clean technology",
        "cleantech",
        "clean tech",
        "environmental goods",
        "green economy",
        "clean energy jobs",
        "technologies propres",
        "economie verte",
    ),
    (
        # Clean Technology Data Strategy (NRCan, ISED, StatCan): its statistics
        # are the ECTPEA tables (checked 2026-09-24: 36-10-0366, -0372, -0411...).
        PlanStep(
            "wds_search_cubes", "Environmental and Clean Technology Products Economic Account"
        ),
        PlanStep(
            "ised_clean_growth_get_federal_investment", "federal cleantech investment 2016-2024"
        ),
        PlanStep("ckan_search_datasets", "clean technology use and adoption: portal='federal'"),
        PlanStep("nrcan_energy_use_list_products", "energy use by sector, for context"),
    ),
    ("ECTPEA figures are StatCan satellite-account estimates, revised with each release.",),
)
INTELLECTUAL_PROPERTY = Topic(
    "ip",
    "Patents, trademarks and industrial designs",
    (
        "patent",
        "trademark",
        "industrial design",
        "intellectual property",
        "cipo",
        "ip horizons",
        "brevet",
        "marque de commerce",
        "propriete intellectuelle",
    ),
    (
        PlanStep(
            "ised_cipo_search_trademarks",
            "search trademark records: search_field='trademark' or 'owner_name'",
            ("trademark", "marque de commerce"),
        ),
        PlanStep(
            "ised_ip_horizons_search_patents",
            "patents by owner, inventor, IPC or title",
            ("patent", "brevet"),
        ),
        PlanStep(
            "ised_ip_horizons_get_patent",
            "one patent's parties and IPC classes: patent_number",
            ("patent", "brevet"),
        ),
        PlanStep(
            "ised_ip_horizons_list_files",
            "IP Horizons bulk files: ip_type='patent', 'trademark' or 'industrial_design'",
        ),
        PlanStep("ised_ip_horizons_get_dictionary", "column meanings for those files (ip_type)"),
    ),
    ("IP Horizons researcher datasets are quarterly bulk ZIPs of pipe-delimited CSV.",),
)
COMPETITION = Topic(
    "competition",
    "Mergers, acquisitions and competition",
    (
        "merger",
        "acquisition",
        "competition bureau",
        "antitrust",
        "takeover",
        "fusions et acquisitions",
        "fusion d'entreprises",
        "fusion de societes",
        "projet de fusion",
        "bureau de la concurrence",
        "concurrence",
    ),
    (
        PlanStep("competition_bureau_search_mergers", "merger reviews and their outcomes"),
        PlanStep("rdaas_search_classifications", "NAICS codes for the industry filter"),
    ),
    ("Merger reports omit May-October 2023 and transactions parties asked to keep private.",),
)
TOPICS = (*TOPICS, CLEANTECH, INTELLECTUAL_PROPERTY, COMPETITION)

MICRODATA = Topic(
    "microdata",
    "Survey microdata (PUMFs)",
    (
        "microdata",
        "pumf",
        "public use",
        "respondent",
        "record-level",
        "microdonnees",
        "fmgd",
        "donnees d'enquete",
    ),
    (
        PlanStep("statcan_pumf_search", "find the PUMF for the survey or topic"),
        PlanStep("statcan_pumf_list_files", "the free ZIP downloads by year"),
        PlanStep("statcan_pumf_get_codebook", "variables, value codes and weights"),
        PlanStep("statcan_pumf_tabulate", "weighted totals, shares or means"),
        PlanStep(
            "statcan_surveys_search_surveys",
            "the survey's directory entry and IMDB methodology",
            ("survey", "methodology", "enquete", "methodologie"),
        ),
        PlanStep(
            "statcan_surveys_search_rdc_holdings",
            "confidential master files held in Research Data Centres",
            ("rdc", "research data centre", "master file", "fichier maitre"),
        ),
    ),
    (
        (
            "Estimates from a PUMF must use its weight variable; unweighted counts describe the "
            "sample, not the population."
        ),
    ),
)
TOPICS = (*TOPICS, MICRODATA)

# Exam agents guessed IMDB ids (2318 IPPI, 4428 EICS) on 2026-11-09: the search
# by name or acronym comes first.
SURVEY_METADATA = Topic(
    "survey_metadata",
    "Survey metadata: IMDB ids, definitions, data sources and methods",
    (
        "imdb",
        "survey id",
        "survey number",
        "sdds",
        "record number",
        "survey methodology",
        "data sources and methods",
        "bmdi",
        "numero d'enquete",
        "methodologie de l'enquete",
        "sources de donnees et methodes",
    ),
    (
        PlanStep(
            "statcan_surveys_search_surveys",
            "the survey's IMDB id: query=<its name or acronym> (e.g. 'IPPI', 'EICS', "
            "'Labour Force Survey')",
        ),
        PlanStep(
            "statcan_surveys_get_survey_metadata",
            "its definitions, data sources and methods: survey_id from the step before "
            "(3701 LFS, 2301 CPI, 2318 IPPI, 2306 RMPI, 4428 EICS)",
        ),
        PlanStep(
            "statcan_concepts_search",
            "StatCan's standard definition of the concept (a variable, classification or "
            "statistical unit), from pages its captcha does not block: query=<the term>, then "
            "statcan_concepts_get_definition with the concept_id",
            _DEFINITION_TERMS,
        ),
        PlanStep(
            "statcan_reference_search_documents",
            "the survey's guide or reference paper (concepts and definitions): query=<its title>",
            _DEFINITION_TERMS,
        ),
        PlanStep(
            "statcan_reference_get_section_text",
            "the guide's own text: publication=<its catalogue number from the step before>, "
            "query=<the concept>",
            _DEFINITION_TERMS,
        ),
    ),
)
TOPICS = (*TOPICS, SURVEY_METADATA)

RECALLS = Topic(
    "recalls",
    "Recalls and safety alerts: food, health products, consumer products",
    (
        "recall",
        "food recall",
        "drug recall",
        "vehicle recall",
        "car recall",
        "safety alert",
        "allergen",
        "listeria",
        "salmonella",
        "product safety",
        "rappel",
        "rappel d'aliment",
        "allergene",
        "avis de securite",
        "securite des produits",
    ),
    (
        PlanStep("recalls_search", "Health Canada, CFIA and Transport Canada notices"),
        PlanStep("recalls_get", "affected products, lots and what to do for one notice"),
        PlanStep(
            "recalls_summarize", "counts by year, agency, category or issue: group_by='year'..."
        ),
        PlanStep(
            "tc_recalls_search",
            "vehicle recalls: make, model, year_from and year_to",
            _VEHICLE_TERMS,
        ),
    ),
    ("Recall dates in search and counts are last-updated dates, as on the site.",),
)
TOPICS = (*TOPICS, RECALLS)


AGRICULTURE = Topic(
    "agriculture",
    "Agriculture, grain, livestock and food inspection",
    (
        "agricultur*",
        "grain",
        "wheat",
        "canola",
        "barley",
        "durum",
        "lentil",
        "crop",
        "harvest",
        "farm",
        # "forest harvest" is forestry; see AGRICULTURE's shadows.
        "livestock",
        "cattle",
        "hog",
        "slaughter",
        "dairy",
        "poultry",
        "egg",
        "animal disease",
        "avian influenza",
        "bird flu",
        "hpai",
        "reportable disease",
        "chronic wasting",
        "scrapie",
        "bovine tuberculosis",
        "bse",
        "food inspection",
        "ble",
        "cereale",
        "orge",
        "lentille",
        "legumineuse",
        "silo",
        "recolte",
        "betail",
        "abattage",
        "laitier*",
        "volaille",
        "oeuf",
        "grippe aviaire",
        "influenza aviaire",
        "maladie a declaration obligatoire",
        "maladie animale",
        "maladie debilitante chronique",
        "tremblante",
        "tuberculose bovine",
        "inspection des aliments",
    ),
    (
        PlanStep(
            "cgc_weekly_query",
            "CGC weekly grain deliveries, stocks and terminal exports: worksheet='Primary' "
            "or 'Terminal Exports' (cgc_weekly_describe lists them)",
        ),
        PlanStep(
            "cgc_exports_query",
            "CGC monthly grain exports by destination country",
            ("export", "exportation"),
        ),
        PlanStep(
            "wds_search_cubes",
            "StatCan field crop area and production, livestock, farm income",
            ("livestock", "cattle", "hog", "farm income", "betail"),
        ),
        PlanStep(
            "ckan_search_datasets",
            "AAFC red meat, poultry, egg, dairy and horticulture market files: "
            "portal='federal', fq='organization:aafc-aac'",
        ),
        PlanStep(
            "cfia_avian_influenza",
            "CFIA avian influenza infected premises and status by province since 2021",
            ("avian influenza", "bird flu", "hpai", "grippe aviaire", "influenza aviaire"),
        ),
        PlanStep(
            "cfia_reportable_diseases",
            "CFIA yearly counts of federally reportable animal diseases, 2011 to now",
            _ANIMAL_DISEASE_TERMS,
        ),
        PlanStep(
            "cfia_disease_detections",
            "CFIA detections by date, province and species (CWD, scrapie, bovine TB, BSE)",
            _ANIMAL_DISEASE_TERMS,
        ),
        PlanStep(
            "ckan_search_datasets",
            "CFIA rabies, aquatic animal disease and food testing data: "
            "portal='federal', fq='organization:cfia-acia'",
        ),
    ),
    (
        (
            "CGC figures are thousands of tonnes by crop year (August to July); StatCan "
            "production and stocks estimates are surveys and will not equal CGC handlings."
        ),
        (
            "AAFC market files on open.canada.ca are bulk CSVs refreshed nightly; their "
            "DataStore copies are mostly gone or stale, so read the file URLs."
        ),
        (
            "CFIA yearly disease counts are herds or flocks; avian influenza premises are "
            "counted separately and can differ by one or two a year."
        ),
    ),
    ("forest harvest", "timber harvest", "harvest of wood", "recolte de bois"),
    # Exports of grain are the Canadian Grain Commission's first, by destination.
    patterns=(_GRAIN_EXPORTS,),
)
TOPICS = (*TOPICS, AGRICULTURE)


BANKING = Topic(
    "banking",
    "Consumer banking: credit cards, bank accounts and their fees",
    (
        "credit card",
        "bank account",
        "chequing",
        "checking account",
        "savings account",
        "bank fee",
        "banking fee",
        "nsf",
        "overdraft",
        "fcac",
        "carte de credit",
        "compte bancaire",
        "compte-cheque",
        "compte d'epargne",
        "frais bancaire",
        "forfait bancaire",
        "caisse populaire",
        "insuffisance de fonds",
        "cheque sans provision",
        "acfc",
    ),
    (
        PlanStep(
            "fcac_search_credit_cards",
            "cards in a province (province='ON'...): annual fee, purchase rate",
            ("credit card", "carte de credit", "cartes de credit"),
        ),
        PlanStep(
            "fcac_get_credit_card",
            "one card's other rates, income and insurance: product_id, province",
            ("credit card", "carte de credit", "cartes de credit"),
        ),
        PlanStep(
            "fcac_search_bank_accounts",
            "chequing or savings accounts and monthly fees (province='ON'...)",
        ),
        PlanStep(
            "fcac_get_bank_account",
            "one account's transaction, NSF and overdraft fees: product_id, province",
        ),
        PlanStep("boc_search_series", "Bank of Canada prime and policy rates for context"),
    ),
    (
        (
            "FCAC lists only the products institutions submit to its tools, at posted rates; "
            "it is a snapshot of today's offers, with no history."
        ),
    ),
)
TOPICS = (*TOPICS, BANKING)

# StatCan's own name for its tables, used when nothing else matches.
FALLBACK_STEPS: tuple[PlanStep, ...] = (
    PlanStep("statcan_reference_search_data", "StatCan data products on the topic"),
    PlanStep("wds_search_cubes", "StatCan tables by keyword"),
    PlanStep(
        "ckan_search_datasets", "federal open data: portal='federal'", args=(("portal", "federal"),)
    ),
    PlanStep(
        "ckan_read_resource",
        "rows of a CSV or Excel file found there: the same portal and its resource_id",
        args=(("portal", "federal"),),
    ),
)


DAIRY = Topic(
    "dairy",
    "Dairy supply management: milk prices, quota, production and sales",
    (
        "dairy",
        "milk",
        "butter",
        "cheese",
        "supply management",
        "milk quota",
        "marketing board",
        "lait",
        "laitier*",
        "beurre",
        "fromage",
        "gestion de l'offre",
        "matiere grasse",
        "commission canadienne du lait",
        "ccl",
    ),
    (
        PlanStep(
            "cdc_query_market_data",
            "CDC farm milk production by province and milk class sales (litres, kg, $): "
            "dataset='production', 'sales_p10', 'sales_by_region' or 'farms'",
        ),
        PlanStep("cdc_get_component_prices", "CDC special milk class component prices ($/kg)"),
        PlanStep("cdc_get_butter_support_prices", "CDC butter support price"),
        PlanStep("cdc_get_national_quota", "national milk production target (total quota)"),
        PlanStep(
            "wds_search_cubes",
            "StatCan milk production and utilization (32-10-0113-01), dairy products",
        ),
        PlanStep(
            "cdc_list_datasets", "provincial marketing boards checked and where to go instead"
        ),
    ),
    (
        (
            "Total quota is a production target in kg of butterfat, not actual production; CDC "
            "production is in litres and StatCan's milk tables in kilolitres, so convert before "
            "comparing."
        ),
        (
            "CDC component prices cover the special classes (3(d), 4(a), 4(m), 5); farm-gate "
            "blend prices are set by provincial boards and are published only as PDFs."
        ),
    ),
)
TOPICS = (*TOPICS, DAIRY)


COMMITTEES = Topic(
    "committees",
    "House of Commons committees: who sits on them",
    (
        "committee",
        "committee meeting",
        "standing committee",
        "witness",
        "testimony",
        "testified",
        "in camera",
        "comite",
        "comite permanent",
        "temoin",
        "temoign*",
        "comparution",
        "huis clos",
    ),
    (
        PlanStep("ourcommons_list_members", "find the MP and their person id"),
        PlanStep("ourcommons_get_member_roles", "the MP's committee memberships with dates"),
    ),
    (("Committee meetings, witnesses and transcripts are not covered; check ourcommons.ca."),),
)
TOPICS = (*TOPICS, COMMITTEES)

STATCAN_UPDATES = Topic(
    "statcan_updates",
    "StatCan daily updates, revisions and real-time (vintage) tables",
    (
        "delta file",
        "bulk update",
        "released today",
        "daily release",
        "what changed",
        "real-time table",
        "real-time data",
        "vintage",
        "revision history",
        "historical release",
        "first release",
        "fichier delta",
        "mise a jour en bloc",
        "historique des revisions",
        "donnees en temps reel",
        "tableau en temps reel",
    ),
    (
        PlanStep("statcan_delta_list_files", "which dates have a Delta File (about 47 days kept)"),
        PlanStep("statcan_delta_list_tables", "cubes released or changed that day, with titles"),
        PlanStep("statcan_delta_read_table", "that day's rows for one productId, by range"),
        PlanStep("statcan_delta_list_real_time_tables", "the 19 revision-history (vintage) tables"),
        PlanStep(
            "wds_get_series_as_of",
            "one series as published on a past date (as_of='YYYY-MM-DD'), only for the 16 tables "
            "12-10-0163, 14-10-0220, 14-10-0223, 16-10-0012, 16-10-0013, 18-10-0256, "
            "20-10-0003, 20-10-0056, 20-10-0067, 20-10-0076, 34-10-0035, 34-10-0036, "
            "36-10-0018, 36-10-0103, 36-10-0104 and 36-10-0434; any other table, the Labour "
            "Force Survey's 14-10-0287 included, is an error",
            (
                *("vintage*", "revision*", "revised", "as published", "as of", "first release"),
                *("first estimate", "historical release", "real-time", "real time"),
                *("millesime*", "revise*", "temps reel", "premiere estimation"),
            ),
        ),
        PlanStep(
            "wds_get_changed_series_data", "changed series since a date, when the file is huge"
        ),
    ),
    (
        (
            "A Delta File has no deletions and carries corrections the next business day; "
            "values are raw, with the scalar factor not applied."
        ),
        (
            "Only the 16 tables named in the wds_get_series_as_of step have a revision history in "
            "WDS (19 statistics have a real-time table; three are not served); the regular table "
            "shows the latest revision."
        ),
    ),
)
TOPICS = (*TOPICS, STATCAN_UPDATES)

# A table number (36-10-0222 or 36-10-0222-01), as people write it. Checked on
# 2026-10-14 against WDS getAllCubesListLite: all 8,277 tables are SS10NNNN, with a
# subject (SS) of 10 to 46 or 98 and a sequence (NNNN) of at most 1214. The shape
# alone also fits dates, so "15-01-2024" (subject 15, product 01) and "10-10-2023" are
# refused: a product type other than 10 is not a table, and a sequence that reads as
# a year (1900 to 2099) is a date.
_SUBJECT = r"(?:[1-3]\d|4[0-6]|98)"
_SEQUENCE = r"(?!(?:19|20)\d{2})\d{4}"
_TABLE_NUMBER = rf"(?<![0-9-]){_SUBJECT}-10-{_SEQUENCE}(?:-\d{{2}})?(?![0-9])"

# The same number without dashes, as the 8-digit productId or the 10-digit form with
# the table suffix, counted only right after a word that names a table ("table
# 14100287", "tableau 3610022201", "product_id 14100287"): a bare run of digits is
# anything.
_PRODUCT_ID = (
    r"(?<![a-z0-9])(?:tables?|tableaux?|cubes?|product ?id)\s+(?:(?:id|no|number|numero)\s+)?"
    rf"{_SUBJECT}10{_SEQUENCE}(?:\d{{2}})?(?![0-9])"
)

# A StatCan vector ID as people write it, "v41690973": a v and 5 to 10 digits, so "v8"
# or "v12" (an engine, a version) is not one.
_VECTOR_ID = r"(?<![a-z0-9])v\d{5,10}(?![0-9])"


def _near(word: str, cue: str) -> str:
    """`word` within 60 characters of `cue`, in either order.

    The named groups catch `word` itself, which is what the plan reports as the
    matched term, rather than the whole span between the two.
    """
    return (
        rf"(?<![a-z0-9])(?P<cue>{word})\b.{{0,60}}?\b{cue}\b"
        rf"|(?<![a-z0-9]){cue}\b.{{0,60}}?\b(?P<cue_after>{word})\b"
    )


# "Vector" is mostly not a StatCan series: a disease carrier ("tick vectors", "maladies
# transmises par les vecteurs") or a GIS format ("vector GIS data"). It counts only near
# a word that places it in a table: a table, series, StatCan or an ID. A v-number is
# not a cue here: _VECTOR_ID already counts it, and "vector v41690973" is one cue, not two.
_VECTOR_CUE = (
    r"(?:tables?|tableaux?|series?|statcan|statistics canada|statistique canada|cansim|"
    r"workbooks?|classeurs?|spreadsheets?|ids?|identifiants?|numbers?|numeros?|"
    r"coordinates?|coordonnees?)"
)
_VECTOR_DATA = _near(r"vectors?|vecteurs?", _VECTOR_CUE)

# "Reconcile" and "rapprochement" are mostly not about data either (a Truth and
# Reconciliation Commission, "reconciliation with First Nations", a bank reconciliation,
# "le rapprochement des partis"). A table, a series or a spreadsheet is too common a
# neighbour to tell them apart, so they count only near a vector, a workbook or a
# published table; a table number counts on its own.
_RECONCILE_CUE = (
    r"(?:vectors?|vecteurs?|workbooks?|classeurs?|cansim|published tables?|"
    r"tableaux? publies?|v\d{5,10})"
)
_RECONCILE_DATA = _near(r"reconcil\w*|rapproch\w*", _RECONCILE_CUE)

# A CSV or a bulk download is just as often a city's or a province's open data ("CSV
# download of Toronto building permits", "bulk data on Calgary property assessments"),
# which the place steps already cover, so it counts only near a word that names
# StatCan or its tables' parts. A table number counts on its own.
_STATCAN_CUE = (
    r"(?:statcan|statistics canada|statistique canada|statistiques canada|cansim|wds|"
    r"cubes?|vectors?|vecteurs?|v\d{5,10})"
)
_BULK_DOWNLOAD = _near(r"csvs?|bulk downloads?|bulk data|telechargements? en bloc", _STATCAN_CUE)

# "The daily" is mostly not StatCan's bulletin ("the daily average temperature", "the
# daily cap"), nor is "le quotidien" ("le quotidien des familles"), and a press release
# or communiqué is as often a city's or a police service's; they count only near a word
# naming StatCan. The terms below are specific enough on their own.
_THE_DAILY = _near(
    r"the daily|le quotidien|press releases?|news releases?|communiques?|release text",
    _STATCAN_CUE,
)

STATCAN_DAILY = Topic(
    "statcan_daily",
    "The Daily: StatCan's release articles, their text and PDFs",
    (
        "daily article",
        "release article",
        "note to readers",
        "statcan say*",
        "statcan said",
        "statistics canada say*",
        "statistics canada said",
        "article du quotidien",
        "note aux lecteurs",
    ),
    (
        PlanStep("statcan_daily_get_releases", "the release and its article id (last 100 days)"),
        PlanStep("statcan_daily_search_archive", "an older release, back to 2012"),
        PlanStep(
            "statcan_daily_get_article",
            "the article in full: text by section, Note to readers, tables cited, PDF",
        ),
        PlanStep(
            "wds_get_data_from_vectors",
            "the figures to quote: vector_ids of the series in the tables cited",
        ),
        PlanStep(
            "statcan_daily_get_release_files",
            "every table, survey and PDF of the release, and of its previous releases",
        ),
        PlanStep("statcan_daily_get_release_calendar", "when the next release comes out"),
        PlanStep(
            "statcan_daily_get_upcoming_releases",
            "everything scheduled in the next two weeks, and the year's release-dates PDF",
        ),
    ),
    (
        (
            "The article rounds and describes; quote figures from the tables it cites "
            "(wds_ tools) with their citation, and say what the article itself says in words."
        ),
        (
            "Older articles are marked archived: kept for reference, not updated. A newer "
            "release of the same data usually exists."
        ),
    ),
    patterns=(_THE_DAILY,),
)
TOPICS = (*TOPICS, STATCAN_DAILY)

# "When is the next CPI release?" matched only the inflation topic, whose steps read the
# latest figures; none named the release calendar. EN and FR, normalized text.
_NEXT_RELEASE = (
    r"\bnext\b[^.?!]{0,60}\b(?:release|publication|cpi|lfs|gdp|labour force survey"
    r"|(?:inflation|jobs?) (?:figures?|data|numbers?|report))\b"
)
_WHEN_OUT = (
    r"\bwhen (?:will|is|are|does|do)\b[^.?!]{0,60}\b(?:released?|published?|publish"
    r"|comes? out|due out)\b"
)
_PROCHAINE_DIFFUSION = (
    r"\bprochaine?s?\b[^.?!]{0,60}\b(?:diffusion|publication|ipc|epa|pib"
    r"|enquete sur la population active)\b"
    r"|\bquand\b[^.?!]{0,60}\b(?:sort|sortira|sortiront|paraitra|parait|seront? publie\w*)\b"
)

RELEASE_DATES = Topic(
    "release_dates",
    "When StatCan releases come out next",
    (
        "release date",
        "release calendar",
        "release schedule",
        "calendrier de diffusion",
        "date de diffusion",
    ),
    (
        PlanStep("statcan_daily_get_release_calendar", "when the next release comes out"),
        PlanStep(
            "statcan_daily_get_upcoming_releases",
            "everything scheduled in the next two weeks, and the year's release-dates PDF",
        ),
    ),
    patterns=(_NEXT_RELEASE, _WHEN_OUT, _PROCHAINE_DIFFUSION),
)
TOPICS = (*TOPICS, RELEASE_DATES)

# Since November 2026 StatCan answers some automated requests with a Cloudflare
# check scripts cannot pass; which services it blocks has changed day to day.
STATCAN_ACCESS = Topic(
    "statcan_access",
    "Which StatCan services answer scripts now (StatCan's bot check)",
    (
        "statcan block*",
        "statistics canada block*",
        "captcha",
        "cloudflare",
        "bot check",
        "statcan down",
        "statcan outage",
        "statcan not working",
        "statcan 403",
        "statcan bloqu*",
        "statistique canada bloqu*",
        "verification anti-robot",
        "statcan en panne",
    ),
    (
        PlanStep(
            "statcan_check_access",
            "which StatCan services answer scripts right now, and which are blocked",
        ),
        PlanStep(
            "wds_get_full_table_download",
            "a whole table from its product_id: the file link and a script that rebuilds it "
            "through WDS",
        ),
    ),
    caveats=(
        (
            "A blocked service is StatCan's change, not an outage; WDS still answers scripts, "
            "and each error names the closest route that still works."
        ),
    ),
)
TOPICS = (*TOPICS, STATCAN_ACCESS)

STATCAN_TABLES = Topic(
    "statcan_tables",
    "StatCan whole tables, bulk series and vector IDs",
    (
        "full table",
        "whole table",
        "entire table",
        "complete table",
        "table download",
        "download the table",
        "bulk series",
        "vector id",
        "cansim",
        "tableau complet",
        "tout le tableau",
        "telecharger le tableau",
        "telecharger des tableaux",
        "identifiant de vecteur",
    ),
    (
        PlanStep(
            "wds_search_cubes",
            "the table and its productId, by title words or a table number such as 36-10-0222",
        ),
        PlanStep("wds_get_cube_metadata", "the table's dimensions and members, to size a request"),
        PlanStep(
            "wds_get_full_table_download",
            "the whole table as one CSV from its product_id (the table number): the file link and "
            "a script that rebuilds it through WDS, no rows; the CSV has a VECTOR column to join on",
            # Ordering only: the topic already matched, so a bare "reconcil*" here cannot
            # route an unrelated question, only put this step first for a reconcile request.
            terms=(
                "full table",
                "whole table",
                "entire table",
                "complete table",
                "table download",
                "csv",
                "download",
                "bulk",
                "reconcil*",
                "offline",
                "tableau complet",
                "tableaux complets",
                "tout le tableau",
                "telecharg*",
                "rapprochement",
            ),
        ),
        # Ordering only, like "reconcil*" above: a bare "vector" no longer picks the topic.
        PlanStep(
            "wds_get_series_info",
            "one vector ID to its table and coordinate, or the reverse",
            terms=("vector", "vecteur"),
            patterns=(_VECTOR_ID,),
        ),
        PlanStep(
            "wds_get_data_from_vectors",
            "latest observations for a few known vectors, returned inline",
            terms=("vector", "vecteur"),
            patterns=(_VECTOR_ID,),
        ),
        PlanStep(
            "wds_get_data_by_reference_period_range",
            "a date window for a few known vectors, returned inline",
            terms=("vector", "vecteur"),
            patterns=(_VECTOR_ID,),
        ),
    ),
    (
        (
            "wds_get_full_table_download gives the file link and a Python script that rebuilds "
            "the same CSV through WDS where StatCan's captcha blocks the file, keeping the "
            "members and periods asked for: offer it, and read its output rather than the rows."
        ),
        (
            "The vector tools return every observation inline, several fields each: fine for a "
            "handful of series, the wrong tool for hundreds."
        ),
        (
            "When both sources carry a vector ID, join on it: it is an exact key, where "
            "line-item names are not."
        ),
    ),
    # Phrases where "vector" or "reconciliation" cannot be data work, blanked before the
    # patterns run, so that even a nearby cue ("a table of vector-borne diseases") cannot
    # count them.
    shadows=(
        "vector-borne",
        "vector borne",
        "disease vector",
        "vector control",
        "a vecteur",
        "vector data",
        "vector file",
        "vector layer",
        "vector map",
        "vector graphic",
        "truth and reconciliation",
        "bank reconciliation",
    ),
    patterns=(
        _TABLE_NUMBER,
        _PRODUCT_ID,
        _VECTOR_ID,
        _VECTOR_DATA,
        _RECONCILE_DATA,
        _BULK_DOWNLOAD,
    ),
)
TOPICS = (*TOPICS, STATCAN_TABLES)


EMISSIONS = Topic(
    "emissions",
    "Greenhouse gas emissions and air pollutants",
    (
        "greenhouse gas",
        "ghg",
        "emission",
        "carbon",
        "co2",
        "methane",
        "air pollutant",
        "black carbon",
        "gaz a effet de serre",
        "ges",
        "carbone",
        "polluant atmospherique",
        "npri",
        "national pollutant release inventory",
        "ghgrp",
        "large emitter",
        "grand emetteur",
    ),
    (
        PlanStep(
            "sdmx_space_search",
            "CCEI flows for the ECCC greenhouse gas inventory, projections and air pollutants: "
            "query=<topic>",
        ),
        PlanStep("sdmx_space_get_structure", "dimensions and codes of the flow found"),
        PlanStep("sdmx_space_get_data", "the series: flow and key from the steps before"),
        PlanStep(
            "eccc_datamart_npri_facilities",
            "National Pollutant Release Inventory releases by facility: year, province, substance",
            ("npri", "national pollutant release inventory"),
        ),
        PlanStep(
            "eccc_datamart_ghgrp_facilities",
            "greenhouse gas emissions of large facilities: year, province, company",
            ("ghgrp", "large emitter", "grand emetteur", "grands emetteurs"),
        ),
        PlanStep("wds_search_cubes", "StatCan physical flow accounts for GHG by industry"),
        PlanStep(
            "eccc_datamart_search",
            "ECCC Data Catalogue emissions and pollutant files: query=<topic>",
        ),
    ),
    (
        (
            "The national inventory is revised every year back to 1990; cite the inventory "
            "edition with each figure."
        ),
    ),
)
_SDG_TERMS = (
    "sdg",
    "sustainable development goal",
    "2030 agenda",
    "objectif de developpement durable",
    "programme 2030",
)
SDG = Topic(
    "sdg",
    "Sustainable Development Goals and quality of life",
    (*_SDG_TERMS, "quality of life", "qualite de vie"),
    (
        PlanStep(
            "statcan_sdg_search_indicators",
            "indicator code: framework='canada' (national) or 'global' (UN), query=<topic>",
            _SDG_TERMS,
        ),
        PlanStep(
            "statcan_sdg_get_indicator_data",
            "the indicator's values: framework and code",
            _SDG_TERMS,
        ),
        PlanStep(
            "sdmx_space_list_flows",
            "Quality of Life framework flows: space='stcshared', agency='QOL'",
            ("quality of life", "qualite de vie"),
        ),
    ),
)
FACILITIES = Topic(
    "facilities",
    "Facilities, buildings and addresses (open databases)",
    (
        "facilit*",
        "list of hospitals",
        "list of schools",
        "school",
        "building footprint",
        "address register",
        "remoteness",
        "proximity",
        "library",
        "arena",
        "museum",
        "etablissements de sante",
        "ecole",
        "empreinte",
        "eloignement",
        "proximite",
        "bibliotheque",
    ),
    (
        PlanStep(
            "statcan_lode_list_databases",
            "LODE database keys: odhf (health), odef (schools), odsrf (sports), odcaf "
            "(culture), odb (buildings), oda (addresses), remoteness, proximity",
        ),
        PlanStep("statcan_lode_query", "rows of one database: database=<key>, province or name"),
    ),
    ("The open databases are compiled from provincial and municipal lists; coverage varies.",),
)
LOBBYING = Topic(
    "lobbying",
    "Lobbying registries",
    ("lobby", "lobbying", "lobbyist", "lobbyiste", "lobbyisme", "groupe de pression"),
    (
        PlanStep(
            "bc_lobbyists_search_registrations",
            "British Columbia registrations: query, client_name, lobbyist or firm",
        ),
        PlanStep("bc_lobbyists_search_activity_reports", "BC lobbying activity reports"),
        PlanStep(
            "bc_lobbyists_summarize_activity",
            "BC activity counts: group_by='ministry', 'client', 'subject_matter' or 'year'",
        ),
        PlanStep(
            "ckan_search_datasets",
            "federal Registry of Lobbyists extracts: portal='federal', query='lobbyists registry'",
        ),
    ),
    (
        (
            "Only the British Columbia registry has search tools; the federal registry is "
            "reached through its open-data extracts."
        ),
    ),
)
_LOCAL_REP_TERMS = (
    "mla",
    "mpp",
    "mna",
    "mayor",
    "councillor",
    "city council",
    "maire",
    "conseiller municipal",
    "representative",
)
_MP_EXPENSE_TERMS = (
    "mp expenses",
    "mp spending",
    "members' expenditures",
    "travel expenses",
    "hospitality expenses",
    "depenses des deputes",
    "frais de deplacement",
)
_CABINET_TERMS = (
    "cabinet",
    "minister",
    "prime minister",
    "ministre",
    "premier ministre",
    "conseil des ministres",
)
REPRESENTATIVES = Topic(
    "representatives",
    "Elected representatives, MPs, cabinet and party standings",
    (
        *_LOCAL_REP_TERMS,
        *_CABINET_TERMS,
        "my mp",
        "who represents",
        "member of parliament",
        "party standings",
        "seats in the house",
        "postal code",
        "mon depute",
        "deputes",
        "code postal",
        *_MP_EXPENSE_TERMS,
    ),
    (
        PlanStep(
            "represent_lookup_postcode",
            "MP, MLA and councillors for a postal code: postcode='K1A0A6'",
            ("postal code", "my mp", "who represents", "code postal", "mon depute"),
        ),
        PlanStep(
            "represent_search_representatives",
            "elected officials by name, office, district, party or level",
            _LOCAL_REP_TERMS,
        ),
        PlanStep(
            "ourcommons_list_members",
            "current MPs by province, party or riding",
            ("member of parliament", "deputes", "my mp", "mon depute"),
        ),
        PlanStep("ourcommons_get_ministry", "the federal Cabinet and portfolios", _CABINET_TERMS),
        PlanStep(
            "ourcommons_get_party_standings",
            "seats by party and province",
            ("party standings", "seats in the house"),
        ),
        PlanStep(
            "ourcommons_get_member_expenditures",
            "MPs' quarterly spending (staff, travel, hospitality, contracts); itemized "
            "with ourcommons_get_member_expenditure_details",
            _MP_EXPENSE_TERMS,
        ),
    ),
)
FORESTRY = Topic(
    "forestry",
    "Forests, harvest and wood supply",
    (
        "forest",
        "forestry",
        "timber",
        "logging",
        "lumber",
        "wood supply",
        "tree planting",
        "foret",
        "forestier*",
        "bois d'oeuvre",
        "reboisement",
    ),
    (
        PlanStep("nfd_list_tables", "National Forestry Database tables: the table_id"),
        PlanStep("nfd_describe_table", "columns, units and jurisdictions of that table_id"),
        PlanStep("nfd_query_table", "rows by province and year for that table_id"),
        PlanStep("wds_search_cubes", "StatCan lumber production and forestry GDP"),
    ),
    shadows=(
        "forest fire",
        "feu de foret",
        "feux de foret",
        "softwood lumber dut*",
        "droit sur le bois d'oeuvre",
    ),
)
HEALTH_PRODUCTS = Topic(
    "health_products",
    "Drugs, natural health products, medical devices and adverse reactions",
    (
        "drug product",
        "drug database",
        "din",
        "active ingredient",
        "natural health product",
        "npn",
        "medical device",
        "device licence",
        "device license",
        "adverse reaction",
        "side effect",
        "canada vigilance",
        "base de donnees sur les produits pharmaceutiques",
        "produit de sante naturel",
        "instrument medical",
        "effet indesirable",
        "reaction indesirable",
    ),
    (
        PlanStep(
            "hc_drug_search_products",
            "drug products by DIN, brand, company, ingredient or status",
            ("drug product", "drug database", "din", "active ingredient"),
        ),
        PlanStep("hc_drug_get_product", "one drug's ingredients, schedule and status history"),
        PlanStep(
            "hc_nhp_search_products",
            "licensed natural health products by name or company",
            (
                "natural health product",
                "npn",
                "produit de sante naturel",
                "produits de sante naturels",
            ),
        ),
        PlanStep(
            "hc_device_search_licences",
            "medical device licences by name or company",
            (
                "medical device",
                "device licence",
                "device license",
                "instrument medical",
                "instruments medicaux",
            ),
        ),
        PlanStep(
            "hc_vigilance_search_reactions",
            "Canada Vigilance adverse reaction reports by reaction term",
            (
                "adverse reaction",
                "side effect",
                "canada vigilance",
                "effet indesirable",
                "effets indesirables",
                "reaction indesirable",
                "reactions indesirables",
            ),
        ),
    ),
    (
        (
            "These are Health Canada product registers and spontaneous adverse-reaction "
            "reports, not prices or sales; a report does not prove a product caused the reaction."
        ),
    ),
)
TAXATION = Topic(
    "taxation",
    "CRA tax statistics: T1 returns, tax filers, GST/HST, TFSA, charities",
    (
        "t1 general",
        "t1 final",
        "t1 return",
        "individual income tax return",
        "income tax return",
        "tax return statistics",
        "tax filer",
        "taxfiler",
        "personal income tax",
        "canada revenue agency",
        "cra",
        "gst hst",
        "tfsa",
        "list of charities",
        "registered charity",
        "statistiques de l'impot",
        "declaration de revenus",
        "agence du revenu du canada",
        "contribuables",
        "tps tvh",
        "organismes de bienfaisance",
    ),
    (
        PlanStep(
            "ckan_search_datasets",
            "CRA statistics: portal='federal', fq='organization:cra-arc', query='T1 final "
            "statistics' (now titled Individual Income Tax Return Statistics)",
            (
                "t1 general",
                "t1 final",
                "t1 return",
                "individual income tax return",
                "income tax return",
                "tax return statistics",
                "tax filer",
                "tax filers",
                "personal income tax",
                "canada revenue agency",
                "cra",
                "statistiques de l'impot",
                "declaration de revenus",
                "agence du revenu du canada",
            ),
        ),
        PlanStep(
            "cra_tax_stats_get_t1_series",
            "a T1 table line item over tax years 2018-2024; by FSA: cra_tax_stats_get_fsa_table",
            (
                "t1 final",
                "tax filer",
                "tax filers",
                "income tax statistics",
                "forward sortation",
                "statistiques finales t1",
                "region de tri",
            ),
        ),
        PlanStep(
            "cra_charities_search",
            "find a registered charity by name, city or business number, then "
            "cra_charities_get_charity or cra_charities_get_directors",
            (
                "list of charities",
                "registered charity",
                "registered charities",
                "organismes de bienfaisance",
            ),
        ),
        PlanStep(
            "ckan_datastore_search",
            "rows of a CRA resource whose DataStore is active (charity lists): "
            "the same portal and its resource_id",
            (
                "list of charities",
                "registered charity",
                "registered charities",
                "organismes de bienfaisance",
            ),
        ),
        PlanStep(
            "cra_digital_economy_registry_search",
            "businesses registered for the simplified GST/HST, by name or business number",
            ("gst hst", "tps tvh"),
        ),
        PlanStep(
            "wds_search_cubes",
            "StatCan tables built from tax records (tax filers and dependants, family incomes)",
            ("tax filer", "tax filers", "taxfiler", "contribuables"),
        ),
    ),
    (
        (
            "CRA's T1 statistics are published about two years after the tax year and are "
            "revised later; each edition is its own dataset, so compare editions with care."
        ),
        "Check each dataset's licence before reusing it.",
    ),
)
# Income tables, checked live with WDS getCubeMetadata on 2026-11-02. Questions about
# median income used to get no StatCan step: 11-10-0190's title has no 'median'.
INCOME = Topic(
    "income",
    "Income: median and average family, household and individual income",
    (
        "median income",
        "median after-tax income",
        "after-tax income",
        "household income",
        "family income",
        "income of individuals",
        "individual income",
        "revenu median",
        "revenu apres impot",
        "revenu des menages",
        "revenu des familles",
        "revenu des particuliers",
    ),
    (
        PlanStep(
            "wds_get_data_from_cube_coord",
            "median or average after-tax (or total, market) income of economic families and "
            "persons not in an economic family, by CMA and province, in constant dollars: "
            "product_id=11-10-0190, coordinate from its members (Geography, Income concept, "
            "Economic family type; wds_get_cube_metadata lists them)",
            (
                "median income",
                "median after-tax income",
                "after-tax income",
                "household income",
                "family income",
                "revenu median",
                "revenu apres impot",
                "revenu des menages",
                "revenu des familles",
            ),
        ),
        PlanStep(
            "wds_search_cubes",
            "income of individuals (per person aged 15 and over): table 11-10-0239 or "
            "11-10-0238; other income tables by title words",
            ("income of individuals", "individual income", "revenu des particuliers"),
        ),
        PlanStep(
            "wds_get_data_from_cube_coord",
            CENSUS_INCOME_STEP,
            ("census", "recensement"),
        ),
        PlanStep(
            "statcan_census_profile_get_data",
            "census household income (2021 Census: income year 2020) for small areas: level, "
            "geography_codes (DGUIDs from statcan_census_profile_search_geography) and "
            "characteristic_codes",
            ("census", "recensement"),
        ),
    ),
    (
        (
            "Pick the unit the question names: economic families and persons not in an "
            "economic family (11-10-0190) is per family or person living alone; individuals "
            "(11-10-0238, 11-10-0239) is per person and much lower. 11-10-0190 is in constant "
            "dollars of its latest year, so its growth is real growth."
        ),
        (
            "Use the same year for income and anything it is compared with, such as rent; "
            "2021 Census income refers to 2020."
        ),
    ),
)

CORPORATE_OWNERSHIP = Topic(
    "corporate_ownership",
    "Parent companies and subsidiaries",
    (
        "parent company",
        "ultimate parent",
        "subsidiar*",
        "corporate ownership",
        "foreign controlled",
        "sous controle etranger",
        "who owns",
        "a qui appartient",
        "legal entity identifier",
        "societe mere",
        "maison mere",
        "filiale",
        "identifiant d'entite juridique",
    ),
    (
        PlanStep("gleif_search_entities", "the company's LEI, by name"),
        PlanStep(
            "gleif_get_ownership",
            "its parents (direction='parents') or its subsidiaries (direction='children')",
        ),
        PlanStep(
            "statcan_ownership_search_corporations",
            "StatCan's ownership file: the controlling parent and country, by name",
        ),
        PlanStep(
            "statcan_ownership_get_structure",
            "its owners and holdings with percentages: corporation_id from the search",
        ),
    ),
    caveats=(
        (
            "In gleif_ only companies that hold an LEI appear, and a parent is the company that "
            "consolidates the accounts, not a shareholder. When no parent is named, report the "
            "reason given, never 'no owner'."
        ),
    ),
)
TOPICS = (
    *TOPICS,
    EMISSIONS,
    SDG,
    FACILITIES,
    LOBBYING,
    REPRESENTATIVES,
    FORESTRY,
    HEALTH_PRODUCTS,
    TAXATION,
    INCOME,
)

# Administrative records: permits, licences, inspections and planning applications.
# Cities publish these as ordinary datasets on the portal families already covered,
# so each step names the dataset to read, checked live on 2026-10-27; a step whose
# purpose names the city moves first when the question names it.
#
# "Permit" alone counts once more for building permits, so "building permits issued
# in Halifax" outranks housing (which also lists "building permit"); permits that are
# not for building are blanked first.
_PERMIT_WORD = r"(?<![a-z0-9])(?P<permit>permits?|permis)(?![a-z0-9])"
BUILDING_PERMITS = Topic(
    "building_permits",
    "Building permits and construction",
    (
        "building permit",
        "construction permit",
        "demolition permit",
        "value of permits",
        "building inspection",
        "permis de batir",
        "permis de construction",
        "permis de construire",
        "permis de demolition",
        "valeur des permis",
        "inspection des batiments",
    ),
    (
        PlanStep(
            "wds_get_cube_metadata",
            "StatCan building permits by type of structure and type of work, monthly, for "
            "Canada, provinces and CMAs: product_id=34100292 (table 34-10-0292; 34-10-0066 "
            "stopped in 2023)",
        ),
        PlanStep(
            "wds_get_data_from_cube_coord",
            "one permits series: the same product_id and a coordinate from the metadata "
            "(geography, type of building, type of work, variable, seasonal adjustment)",
        ),
        PlanStep(
            "wds_get_cube_metadata",
            "CMHC housing starts, under construction and completions by CMA, monthly: "
            "product_id=34100154",
            ("housing start", "mises en chantier"),
        ),
        PlanStep(
            "calgary_summarize_building_permits",
            "Calgary building permits by community, class or month",
            places=("Calgary",),
        ),
        PlanStep(
            "socrata_query_dataset_rows",
            "permit records for Edmonton and Winnipeg: portal='edmonton' "
            "dataset_id='24uj-dj8v', portal='winnipeg' dataset_id='it4w-cpf4'",
            places=("Edmonton", "Winnipeg"),
        ),
        PlanStep(
            "opendatasoft_vancouver_query_records",
            "Vancouver issued building permits: dataset_id='issued-building-permits'",
        ),
        PlanStep(
            "ckan_datastore_search",
            "Toronto permit records: portal='toronto' resource_id="
            "'6d0229af-bc54-46de-9c2b-26759b01dd05' (active) or "
            "'a96c0ba4-3026-402b-b09d-5b1268b8f810' (cleared since 2017)",
            places=("Toronto",),
        ),
        PlanStep(
            "ckan_datastore_search",
            "Montreal permits (construction, alteration, demolition): portal='montreal' "
            "resource_id='5232a72d-235a-48eb-ae20-bb9d501300ad'",
            places=("Montreal",),
        ),
        PlanStep(
            "ckan_datastore_search",
            "Laval building permits: portal='qc' resource_id='d4731ee2-b1e5-4a31-bc56-4e13115e74ef'",
            places=("Laval",),
        ),
        PlanStep(
            "ckan_datastore_search",
            "British Columbia monthly permit values by municipality (BC Stats): portal='bc' "
            "resource_id='1e1faf36-6526-4f7c-8586-a01f3b2a56a5' (dataset 'Building Permits "
            "(BPER)' has the units and sector files)",
            places=("British Columbia",),
        ),
        PlanStep(
            "ckan_read_resource",
            "Regina building permit report: portal='regina' "
            "resource_id='dcea70fc-87dd-4e04-bc34-b3ce6580daac' (2026; one workbook a year)",
            places=("Regina",),
        ),
        PlanStep(
            "arcgis_hub_query_feature_layer",
            "Halifax permit records: portal='halifax' item_id='6cef25e4172e4466a1eb8d3fd794f571' "
            "('9acb26e369fe4892b759f336863521e8' holds inspections)",
            places=("Halifax",),
        ),
        PlanStep(
            "arcgis_hub_query_feature_layer",
            "BC city permit layers: portal='surrey' item_id='f3ec200f59a342e38c52248f07fe610d' "
            "(Surrey), portal='victoria' item_id='5a2c28fdaccc4ebcb0ad5bcac8d0e469' (Victoria, "
            "2016-2025; 'b4db2c27a1d14d59a7d7901ba77f16ce' is the last 365 days)",
            places=("Surrey", "Victoria"),
        ),
        PlanStep(
            "arcgis_hub_query_feature_layer",
            "Ontario city permit layers: portal='mississauga' "
            "item_id='978ce8c2c5844486b5d768420fa9c72d' (Mississauga), portal='brampton' "
            "item_id='f1c647c68b0f429a8575f200a803bce8' (Brampton), portal='kitchener' "
            "item_id='9093dbbced88444fb61134187737c547' (Kitchener), portal='kingston' "
            "item_id='df21b0d558164d4088f79c8533e3e6ac' (Kingston), portal='barrie' "
            "item_id='2a33295b41df4d2e87fda301fff140cc' (Barrie)",
            places=("Mississauga", "Brampton", "Kitchener", "Kingston", "Barrie"),
        ),
    ),
    (
        (
            "A permit counts an intention to build when it is issued; CMHC starts count "
            "construction begun, so the two differ in timing and coverage. City permit "
            "records are administrative and change as permits move through their stages."
        ),
        (
            "Ottawa and Saskatoon publish no permit records on the portals covered here: use "
            "the CMA rows of table 34-10-0292. Toronto's DataStore tables can be read; its "
            "files cannot, since Toronto's robots.txt disallows automated file downloads."
        ),
    ),
    (
        "work permit",
        "study permit",
        "resident permit",
        "development permit",
        "parking permit",
        "film permit",
        "fishing permit",
        "hunting permit",
        "permis de travail",
        "permis d'etude*",
        "permis de sejour",
        "permis de conduire",
        "permis d'amenagement",
        "permis de stationnement",
        "permis de tournage",
        "permis de peche",
        "permis de chasse",
        "permis d'affaires",
    ),
    (_PERMIT_WORD,),
)
# "Business" alone is the business topic's word, so "business licences in Victoria" tied
# with it; a licence word beside a word for a business or shop counts once more. A
# licence on its own ("spectrum licence", "Open Government Licence") does not.
_LICENCE_NEAR_BUSINESS = _near(
    r"licen[cs]es?|licensed|licen[cs]ing",
    r"(?:business(?:es)?|entreprises?|commerces?|shops?|stores?|restaurants?|eatery|eateries|"
    r"vendors?|merchants?)",
)
BUSINESS_LICENCES = Topic(
    "business_licences",
    "Business licences and business counts",
    (
        "business licence",
        "business license",
        "licensed business",
        "licence register",
        "licensed eatery",
        "business count",
        "how many business",
        "number of business",
        "permis d'affaires",
        "licence d'entreprise",
        "licence commerciale",
        "nombre d'entreprises",
    ),
    (
        PlanStep(
            "socrata_query_dataset_rows",
            "licence registers for Calgary, Edmonton and Winnipeg: portal='calgary' "
            "dataset_id='vdjc-pybd', portal='edmonton' dataset_id='qhi4-bdpu', "
            "portal='winnipeg' dataset_id='d5k3-sfzx'",
            places=("Calgary", "Edmonton", "Winnipeg"),
        ),
        PlanStep(
            "opendatasoft_vancouver_query_records",
            "Vancouver business licences: dataset_id='business-licences' (from 2024; "
            "'business-licences-2013-to-2024' and 'business-licences-1997-to-2012' before)",
        ),
        PlanStep(
            "ckan_datastore_search",
            "Toronto business licences and permits: portal='toronto' "
            "resource_id='169e90ba-3ae0-43dd-8b2f-919e87002f50'",
            places=("Toronto",),
        ),
        PlanStep(
            "arcgis_hub_query_feature_layer",
            "BC city licence layers: portal='victoria' item_id='25883649fc494cb0a530313aa16aa4bb' "
            "(Victoria, 2016-2025), portal='kelowna' item_id='b4699cd3c0dd4f43bf8a13f7549aa19e' "
            "(Kelowna), portal='burnaby' item_id='d4de3afbeffd4728a75a219e9d0f07a5' (Burnaby)",
            places=("Victoria", "Kelowna", "Burnaby"),
        ),
        PlanStep(
            "arcgis_hub_query_feature_layer",
            "Mississauga licensed eateries: portal='mississauga' "
            "item_id='c10a649309534871aa79596c187ba1dd'",
            places=("Mississauga",),
        ),
        PlanStep(
            "wds_search_cubes",
            "StatCan Canadian Business Counts by CMA and census subdivision: "
            "query='Canadian Business Counts census subdivisions' (a new table each June and "
            "December; 33-10-1176 is June 2026)",
            ("business count", "how many business", "number of business", "nombre d'entreprises"),
        ),
        PlanStep(
            "ised_corporations_get_corporation",
            "federal corporation details: id_or_business_number (a corporation number "
            "or 9-digit BN; there is no search by name)",
            ("corporation", "incorporat*", "business number"),
        ),
    ),
    (
        (
            "A licence register lists licences, not businesses: one business can hold several, "
            "and each city sets its own categories and exemptions, so compare counts only "
            "within one city. For the number of businesses use StatCan's Canadian Business "
            "Counts. Montreal's portal holds no business-licence register."
        ),
    ),
    (),
    (_LICENCE_NEAR_BUSINESS,),
)
FOOD_INSPECTIONS = Topic(
    "food_inspections",
    "Restaurant and food premises inspections",
    (
        "restaurant inspection",
        "health inspection",
        "food safety",
        "food inspection",
        "food premise",
        "food establishment",
        "eating establishment",
        "dinesafe",
        "critical infraction",
        "inspection des restaurants",
        "inspections des aliments",
        "inspection alimentaire",
        "salubrite alimentaire",
        "etablissement alimentaire",
        "contrevenant",
    ),
    (
        PlanStep(
            "toronto_search_dinesafe",
            "Toronto DineSafe inspections: establishment or address words, or status='Closed'",
            ("toronto", "dinesafe"),
        ),
        PlanStep(
            "ckan_datastore_search",
            "Montreal food offences and fines: portal='montreal' "
            "resource_id='7f939a08-be8a-45e1-b208-d8744dca8fc6' (establishments: "
            "'28a4957d-732e-48f9-8adb-0624867d9bb0')",
            places=("Montreal",),
        ),
        PlanStep(
            "ckan_datastore_search",
            "Quebec food inspections by region and month (MAPAQ, retail and restaurants): "
            "portal='qc' resource_id='3e7a2432-b533-4e8c-8ac0-143643412e5a'",
            places=("Quebec",),
        ),
        PlanStep(
            "arcgis_hub_query_feature_layer",
            "Fraser Health restaurant inspections, published by Surrey: portal='surrey' "
            "item_id='320cec8503034bb997d8f6e57690dd5d' (by TRACKINGNUMBER; "
            "'7901c9e7847a441a8e0a0964724240bb' names the restaurants)",
            places=(
                *("Surrey", "Burnaby", "Coquitlam", "Delta (BC)", "Maple Ridge"),
                *("New Westminster", "Port Moody", "White Rock", "Abbotsford"),
            ),
        ),
        PlanStep(
            "arcgis_hub_query_feature_layer",
            "Region of Waterloo (Kitchener, Waterloo, Cambridge) food premises, without "
            "results: portal='waterloo_region' item_id='61a7a8d8775e4da381d9718658c0d842'",
            places=(
                *("Region of Waterloo", "Kitchener", "Waterloo (Ontario)", "Cambridge (Ontario)"),
            ),
        ),
        PlanStep(
            "socrata_query_dataset_rows",
            "older or partial records: portal='edmonton' dataset_id='45hm-rte9' (Edmonton "
            "area, Alberta Health Services, last updated 2019), portal='winnipeg' "
            "dataset_id='fxcw-yyy2' (Winnipeg closures and convictions, last updated 2020), "
            "portal='ns' dataset_id='2shh-dv8p' (Nova Scotia licensed food establishments, no "
            "results)",
            places=("Edmonton", "Winnipeg", "Nova Scotia"),
        ),
        PlanStep(
            "recalls_search",
            "Health Canada, CFIA and Transport Canada notices",
            ("recall", "rappel", "allergen", "allergene"),
        ),
    ),
    (
        (
            "Restaurant inspections are run by public health units and health authorities, "
            "so each source covers its own area and rules; only the sources listed publish "
            "them as open data. Ottawa Public Health, Alberta Health Services and Island "
            "Health show results only in web viewers, with no open-data release or API."
        ),
        (
            "Toronto's DineSafe table keeps recent inspections only; the historical file is "
            "not read here, since Toronto's robots.txt disallows automated file downloads."
        ),
    ),
)
PLANNING_APPLICATIONS = Topic(
    "planning_applications",
    "Planning and development applications",
    (
        "development application",
        "planning application",
        "development permit",
        "rezoning",
        "zoning amendment",
        "zoning by-law amendment",
        "site plan",
        "subdivision application",
        "minor variance",
        "committee of adjustment",
        "land use redesignation",
        "land use amendment",
        "demande de developpement",
        "demande d'urbanisme",
        "permis d'amenagement",
        "changement de zonage",
        "modification de zonage",
        "derogation mineure",
    ),
    (
        PlanStep(
            "socrata_query_dataset_rows",
            "Calgary, Edmonton and Winnipeg: portal='calgary' dataset_id='6933-unw5' "
            "(development permits; '33vi-ew4s' land use redesignations), portal='edmonton' "
            "dataset_id='2ccn-pwtu' (development permits), portal='winnipeg' "
            "dataset_id='wbyv-ks6y' (monthly development permit counts)",
            places=("Calgary", "Edmonton", "Winnipeg"),
        ),
        PlanStep(
            "ckan_datastore_search",
            "Toronto development applications: portal='toronto' "
            "resource_id='8907d8ed-c515-4ce9-b674-9f8c6eefcf0d'",
            places=("Toronto",),
        ),
        PlanStep(
            "arcgis_hub_query_feature_layer",
            "Ontario city application layers: portal='mississauga' "
            "item_id='574287950c2c415fbcd2cbb37d617ba1' (Mississauga), portal='kitchener' "
            "item_id='b7e2f8feda7340eaa5f4dd7b9c4d5ac0' (Kitchener), portal='kingston' "
            "item_id='c2296d7785644d6f9e5d4f2525c711d5' (Kingston), portal='barrie' "
            "item_id='5f3a817276b643949fff4579cb5c566b' (Barrie), portal='brampton' "
            "item_id='63c2acbac6e74daaad23aa1d2787f90a' (Brampton site plans), portal='york' "
            "item_id='2ea061702aaa4d5fae39c1226525fd4e' (York Region, Markham)",
            places=("Mississauga", "Kitchener", "Kingston", "Barrie", "Brampton", "Markham"),
        ),
        PlanStep(
            "arcgis_hub_query_feature_layer",
            "Halifax planning applications: portal='halifax' "
            "item_id='9a411eae96224ccba613035841db0f60' (subdivisions: "
            "'e0279bb3940b424d9e041008bbb8d035')",
            places=("Halifax",),
        ),
        PlanStep(
            "arcgis_hub_query_feature_layer",
            "BC city application layers: portal='surrey' item_id='93c52bde8cef4978a947116f6d69d171' "
            "(Surrey), portal='victoria' item_id='9a246b2b61954b819bfcb8db32e2b82b' (Victoria)",
            places=("Surrey", "Victoria"),
        ),
        PlanStep(
            "opendatasoft_vancouver_query_records",
            "Vancouver projects and rezonings (title and link only): "
            "dataset_id='city-projects-package-site', query='rezoning'",
        ),
    ),
    (
        (
            "Each city names its application types its own way (rezoning, zoning by-law "
            "amendment, land use redesignation, site plan, development permit), and most "
            "layers hold active applications rather than a history: compare within one city. "
            "No development-application dataset was found on the Ottawa or Montreal portals."
        ),
    ),
)
TOPICS = (*TOPICS, BUILDING_PERMITS, BUSINESS_LICENCES, FOOD_INSPECTIONS, PLANNING_APPLICATIONS)

# Telecom prices and markets: the CRTC's Communications Market Reports
# (telecom_ tools) and StatCan's CPI for cellular and Internet services,
# checked live 2026-10-27. Plan, "plan price" and "data plan" each count, so
# "how have mobile plan prices changed" outranks the generic prices topic.
TELECOM = Topic(
    "telecom",
    "Telecom: mobile and Internet plan prices, subscribers and competition",
    (
        "cell phone",
        "cellphone",
        "cellular",
        "mobile plan",
        "mobile phone",
        "phone plan",
        "plan price",
        "phone price",
        "data plan",
        "wireless",
        "telecom*",
        "crtc",
        "internet plan",
        "internet price",
        "internet service",
        "internet access",
        "home internet",
        "broadband",
        "arpu",
        "revenue per gb",
        "data usage",
        "mobile data",
        "cellulaire",
        "forfait mobile",
        "forfait cellulaire",
        "forfait de donnees",
        "forfait internet",
        "telephonie mobile",
        "telephone mobile",
        "sans-fil",
        "large bande",
        "rmpu",
        "revenu par go",
        "donnees mobiles",
        "acces internet",
        "prix des forfaits",
    ),
    (
        PlanStep(
            "telecom_get_plan_prices",
            "CRTC year-end average advertised prices since 2016: service='mobile' with "
            "plan='5 GB' (data allowance) or service='internet' with plan='50/10 Mbps', by "
            "province and urban or rural region",
            (
                "plan price",
                "phone price",
                "prix des forfaits",
                "phone plan",
                "mobile plan",
                "data plan",
                "internet plan",
                "internet price",
                "forfait mobile",
                "forfaits mobiles",
                "forfait cellulaire",
                "forfaits cellulaires",
                "forfait de donnees",
                "forfaits de donnees",
                "forfait internet",
                "forfaits internet",
            ),
        ),
        PlanStep(
            "telecom_get_city_plan_prices",
            "CRTC plan prices by city (census metropolitan area) since 2016, averaged by "
            "MapleStats from each provider's reported price: city='Edmonton, Toronto'; "
            "from 2024 one city per province is surveyed",
            ("city", "cities", "ville", "villes", "metropolitan", "cma", "rmr"),
        ),
        PlanStep(
            "wds_get_data_from_vectors",
            "StatCan monthly CPI for cellular services: vector_ids=[1212387935] (Internet "
            "access services 41693216, telephone services 41691070), "
            "transform='yoy_pct_change' for the yearly change",
            ("cpi", "price index", "inflation", "ipc", "indice des prix"),
        ),
        PlanStep(
            "telecom_get_market_table",
            "CRTC annual sector indicators since 2013: table='MB-S3' (revenue per GB), "
            "'MB-F12' (ARPU), 'MB-F15' (data usage), 'MB-S5' (subscribers), 'MB-S1' "
            "(market shares of Bell, Rogers, TELUS); sector='internet' for N- tables",
            (
                "arpu",
                "revenue per gb",
                "data usage",
                "market share",
                "subscriber",
                "competition",
                "rmpu",
                "revenu par go",
                "part de marche",
                "abonne",
                "concurrence",
            ),
        ),
        PlanStep(
            "telecom_list_market_tables",
            "every CRTC sector table and its tab id: sector='mobile' or 'internet'",
        ),
        PlanStep(
            "telecom_get_quarterly_trends",
            "CRTC quarterly revenues, subscribers and data traffic since 2014: "
            "service='mobile', 'internet', 'wireline' or 'tv_distribution', metric words",
            ("quarter", "quarterly", "trimestre", "trimestriel"),
        ),
        PlanStep(
            "ckan_search_datasets",
            "other CRTC datasets (broadcasting, availability): portal='federal', "
            "fq='organization:crtc'",
        ),
    ),
    (
        (
            "CRTC prices are averages of the lowest advertised list price for a fixed "
            "basket, before taxes and promotions; the CPI is an index of price change. "
            "Report them separately, and compare CRTC years with the 'lowest' technology "
            "series, since baskets changed in 2019 and 5G plans appear from 2020."
        ),
        (
            "CRTC sector tables count mobile phone services only from 2020 (columns marked "
            "MP), so 2020 and later do not compare with earlier years."
        ),
        (
            "ISED's annual price comparison study (Canada by region and peer countries) "
            "and its 2020-2022 tracking of 2 to 6 GB plans are reports, not data a tool "
            "reads; the CRTC's reports on low-cost and occasional-use plans are on "
            "crtc.gc.ca, which blocks automated access."
        ),
    ),
)
TOPICS = (*TOPICS, TELECOM)

HEALTH_WORKFORCE = Topic(
    "health_workforce",
    "Health workforce: physicians, nurses, pharmacists, therapists, support workers",
    (
        "health workforce",
        "health human resources",
        "physician*",
        "nurse*",
        "number of physicians",
        "number of nurses",
        "physicians per 100*",
        "physician supply",
        "physician migration",
        "family physician*",
        "family doctor*",
        "registered nurse*",
        "nurse practitioner*",
        "licensed practical nurse*",
        "nursing workforce",
        "pharmacist*",
        "physiotherapist*",
        "occupational therapist*",
        "personal support worker*",
        "npdb",
        "ressources humaines en sante",
        "main d'oeuvre de la sante",
        "medecin*",
        "nombre de medecins",
        "medecins de famille",
        "medecins pour 100*",
        "personnel infirmier",
        "infirmieres autorisees",
        "infirmieres praticiennes",
        "infirmi*",
        *_HOW_MANY_PROVIDERS,
        "pharmacien*",
        "physiotherapeute*",
        "ergotherapeute*",
        "preposes aux services de soutien a la personne",
    ),
    (
        PlanStep(
            "cihi_workforce_list_workbooks",
            "CIHI's workbook for the profession (physicians, nurses, pharmacists, "
            "physiotherapists, occupational therapists, personal support workers in Alberta, "
            "National Physician Database)",
        ),
        PlanStep(
            "cihi_workforce_list_tables",
            "the workbook's tables: ids, titles, label and value columns",
        ),
        PlanStep(
            "cihi_workforce_get_table",
            "rows by jurisdiction, year, specialty or age; marks such as '—' are not zero",
            ("per 100", "per 10", "par 100", "migration"),
        ),
        PlanStep(
            "cihi_workforce_get_notes",
            "CIHI's definitions, methodology and how to cite the workbook",
            ("definition", "methodology", "how to cite", "methodologie"),
        ),
        PlanStep(
            "cihi_search_indicators",
            "CIHI indicators on the workforce: physicians per 100,000, nurses entering and "
            "leaving the workforce",
        ),
        PlanStep(
            "wds_search_cubes",
            "StatCan labour force and census tables on health occupations (survey-based)",
        ),
    ),
    (
        (
            "CIHI's terms of use limit commercial use and use inside software applications "
            "without its written authorization: say so when passing these figures on, and "
            "credit CIHI as the source."
        ),
        (
            "CIHI counts regulated providers from registries (Scott's Medical Database, the "
            "Health Workforce Database); StatCan's labour force and census occupation counts "
            "come from surveys. They differ in definition: do not mix them in one series."
        ),
        (
            "A '—' in a CIHI table means no data, not zero: in the 2025 physician tables the "
            "Ontario column is '—' (data release delayed), so the Canada totals are '—' too. "
            "Read the table's notes."
        ),
    ),
)
TOPICS = (*TOPICS, HEALTH_WORKFORCE)

# A Toronto ward question that crosses tables: its councillor, its apartment buildings'
# RentSafeTO scores and its neighbourhoods' census figures. "ward" alone is too common
# (hospital wards, other cities' wards), so the topic needs Toronto in the question too.
_TORONTO_WARD = (
    r"^(?=.*?\btoronto\b)(?=.*?\b(?P<cue>wards?|councillors?|city council"
    r"|quartiers? electora\w*|circonscriptions? municipa\w*|conseill\w* municipa\w*)\b)"
)
TORONTO_WARDS = Topic(
    "toronto_wards",
    "Toronto wards: RentSafeTO scores, neighbourhoods",
    (),
    (
        PlanStep(
            "toronto_get_ward_profile",
            "one ward in one call: its RentSafeTO scores (with the lowest "
            "buildings) and each overlapping neighbourhood's 2016 renter share: ward=<number "
            "or name>",
        ),
        PlanStep(
            "toronto_get_apartment_evaluations",
            "every evaluated building in the ward, worst score first: ward=<number or name>",
        ),
        PlanStep(
            "toronto_get_ward_neighbourhoods",
            "which neighbourhoods overlap the ward and by how much: ward=<number or name>, "
            "neighbourhood_model=140 for the 2001-2016 profiles",
        ),
        PlanStep(
            "toronto_compare_neighbourhoods",
            "the neighbourhoods' renter share: characteristic='Renter', divide_by_parent=True",
        ),
        PlanStep(
            "toronto_summarize_short_term_rentals",
            "short-term rental registrations by ward",
            ("short-term rental*", "airbnb", "location a court terme"),
        ),
    ),
    (
        (
            "Toronto's 25 wards and its 140 (or 158) neighbourhoods do not nest: a "
            "neighbourhood's census figures cover all of it, including any part outside the "
            "ward. Give each neighbourhood's figure with its share inside the ward; do not "
            "average neighbourhoods into a ward figure."
        ),
        (
            "The Neighbourhood Profiles read here are the 2016 census (140 neighbourhoods); "
            "RentSafeTO scores are evaluations since 2023 and cover only buildings with 3+ "
            "storeys or 10+ units. Say which year and which table each figure comes from."
        ),
    ),
    patterns=(_TORONTO_WARD,),
)
TOPICS = (*TOPICS, TORONTO_WARDS)

# Places this server has no data for. A question naming one of them, with no
# Canadian place and nothing that crosses the border (trade, exchange rates,
# immigration), gets an out-of-scope note instead of Canadian plans.
FOREIGN_PLACES: tuple[str, ...] = (
    "united states",
    "usa",
    "america",
    "american",
    "mexico",
    "united kingdom",
    "uk",
    "britain",
    "british",
    "england",
    "france",
    "paris",
    "germany",
    "berlin",
    "europe",
    "european union",
    "china",
    "beijing",
    "japan",
    "tokyo",
    "india",
    "australia",
    "new york",
    "california",
    "texas",
    "florida",
    "chicago",
    "los angeles",
    "brazil",
    "italy",
    "spain",
    "russia",
    "etats-unis",
    "americain*",
    "mexique",
    "royaume-uni",
    "angleterre",
    "allemagne",
    "chine",
    "japon",
    "inde",
    "australie",
    "bresil",
    "italie",
    "espagne",
    "russie",
)
# Phrases that hold a foreign-place word without naming a foreign place.
FOREIGN_SHADOWS: tuple[str, ...] = (*_NORTH_AMERICAN, "british columbia")
# Matched on the question as typed, so "US" counts and the pronoun "us" does not.
FOREIGN_CODES: tuple[str, ...] = ("US", "USA", "UK", "EU")
# The United Kingdom is in scope for what the ONS module covers: a UK question
# about prices, output, jobs, pay or public debt gets the united_kingdom plan.
UK_PLACES: frozenset[str] = frozenset(
    {"united kingdom", "uk", "britain", "british", "england", "royaume-uni", "angleterre", "UK"}
)
UK_COVERED_TERMS: tuple[str, ...] = (
    "inflation",
    "cpi",
    "cpih",
    "rpi",
    "consumer price*",
    "gdp",
    "economic growth",
    "recession",
    "unemployment",
    "employment",
    "jobs",
    "inactivity",
    "wage*",
    "earnings",
    "pay growth",
    "vacanc*",
    "public sector debt",
    "net debt",
    "retail sales",
    "chomage",
    "emploi*",
    "salaire*",
    "ipc",
    "pib",
    "prix a la consommation",
    "dette publique",
    "ventes au detail",
)
# The United States is in scope for what the Fed module covers: a US question
# about interest rates, yields, the dollar, industrial production or money gets
# the united_states plan.
US_PLACES: frozenset[str] = frozenset(
    {"united states", "usa", "america", "american", "etats-unis", "americain", "US", "USA"}
)
US_COVERED_TERMS: tuple[str, ...] = (
    "federal reserve",
    "fed",
    "federal funds",
    "fed funds",
    "interest rate*",
    "policy rate",
    "treasury",
    "bond yield*",
    "yield*",
    "prime rate",
    "dollar",
    "exchange rate",
    "industrial production",
    "capacity utilization",
    "money supply",
    "money stock",
    "m2",
    "consumer credit",
    "reserve federale",
    "fonds federaux",
    "taux d'interet",
    "taux directeur",
    "rendement*",
    "taux preferentiel",
    "production industrielle",
    "utilisation des capacites",
    "masse monetaire",
    "credit a la consommation",
)
# Topics about another country by nature: a question that matches one is not refused for
# naming that country.
CROSS_BORDER_TOPICS = frozenset({"immigration", "refugee_claims", "sanctions", "foreign_aid"})
CROSS_BORDER_TERMS: tuple[str, ...] = (
    *_TRADE_TERMS,
    # US measures on trade, answered by the us_register_ tools (US_TRADE_MEASURES below).
    *US_MEASURE_TERMS,
    "proclamation",
    "antidumping",
    "anti-dumping",
    "countervailing",
    "droit compensateur",
    "exchange rate",
    "taux de change",
    "dollar",
    "fx",
    "immigra*",
    "refugee",
    "refugie",
    "visitor",
    "touris*",
    "traveller",
    "border",
    "frontiere",
    "partner",
    "canada",
    "canadian",
    "canadien*",
    "federal",
)

# Sources asked about by name or by a narrow subject: each is its own topic, so its
# step joins a plan only when the question is about it (2026-11-29; a step in the
# spending or transport topic was added to every plan of that topic).
RESEARCH_FUNDING = Topic(
    "research_funding",
    "Research grants, and spending on research and development",
    (
        "research grant*",
        "research funding",
        "nserc",
        "sshrc",
        "cihr",
        "crsng",
        "crsh",
        "irsc",
        "subventions de recherche",
        *_RD_TERMS,
    ),
    (
        PlanStep(
            "wds_search_cubes",
            "spending on research and development by funder and performer (27-10-0273), and as a "
            "share of GDP by province (27-10-0359)",
            _RD_TERMS,
            cues=_RD_TERMS,
        ),
        PlanStep("research_awards_search", "NSERC, SSHRC and CIHR research grants"),
    ),
    patterns=(_RD_SPENDING,),
)
FOREIGN_AID = Topic(
    "foreign_aid",
    "International assistance",
    (
        "foreign aid",
        "international assistance",
        "development assistance",
        "aide internationale",
        "aide au developpement",
        "aide publique au developpement",
    ),
    (
        PlanStep(
            "gac_aid_summarize",
            "Global Affairs Canada international assistance by country or sector",
        ),
    ),
)
SANCTIONS = Topic(
    "sanctions",
    "Canadian autonomous sanctions",
    (
        "sanctions",
        "sanctions list",
        "sanctioned",
        "special economic measures",
        "magnitsky",
        "magnitski",
        "asset freeze*",
        "liste des sanctions",
        "sanctions economiques",
        "sanctionne*",
        "mesures economiques speciales",
        "gel des avoirs",
    ),
    (
        PlanStep(
            "gac_sanctions_search",
            "people, entities and ships on the autonomous sanctions list, by name or regulation",
        ),
        PlanStep(
            "gac_sanctions_summarize",
            "listings on the autonomous sanctions list by regulation, kind or year",
        ),
    ),
    caveats=(
        (
            "The consolidated sanctions list has no force of law and may lag the regulations. It "
            "leaves out United Nations lists and Criminal Code terrorist entities, a similar name "
            "is not an identification, and no match does not mean not sanctioned elsewhere."
        ),
    ),
)
AVIATION = Topic(
    "aviation",
    "Civil aviation occurrences",
    ("aviation", "aircraft", "cadors", "avion", "aeronef*", "sirac"),
    (PlanStep("tc_cadors_search_occurrences", "civil aviation occurrences (CADORS)"),),
)
WHO_HEALTH = Topic(
    "who_health",
    "World Health Organization indicators",
    (
        "world health organization",
        "who data",
        "global health observatory",
        "organisation mondiale de la sante",
        "observatoire mondial de la sante",
    ),
    (PlanStep("who_compare_countries", "Canada beside other countries on a WHO health indicator"),),
)
REFUGEE_CLAIMS = Topic(
    "refugee_claims",
    "Refugee claims and their outcomes",
    (
        "irb",
        "cisr",
        "refugee claim*",
        "asylum claim*",
        "refugee protection",
        "demande d'asile",
        "statut de refugie",
    ),
    (PlanStep("irb_get_rpd_outcomes", "IRB refugee claim outcomes by country and quarter"),),
)
# Deputy ministers are on the provinces' lists; the federal ones are on none of them.
_DEPUTY_MINISTER_PAY = (
    r"^(?!.*\bfederal)(?=.*\b(?:salar\w*|salaires?|earns?|paid|pay|remuneration|gagnent?)\b)"
    r".*?\b(?P<cue>deputy ministers?|sous[ -]ministres?)\b"
)
_SALARY_PROVINCES = ("British Columbia", "Alberta", "Ontario")
PUBLIC_SALARIES = Topic(
    "public_salaries",
    "Public-sector salary disclosures",
    _PUBLIC_SALARY_TERMS,
    (
        PlanStep(
            "salary_summarize",
            "people on a province's pay disclosure list: count, median and total pay by year, "
            "jurisdiction='bc' (British Columbia), 'ab' (Alberta) or 'on' (Ontario's sunshine "
            "list)",
            places=_SALARY_PROVINCES,
        ),
        PlanStep(
            "salary_search",
            "rows of that list by position title, employer or pay (names are left out by "
            "default): same jurisdiction",
            places=_SALARY_PROVINCES,
        ),
    ),
    caveats=(
        (
            "Each list has its own threshold, so do not compare counts between provinces: "
            "$75,000 in British Columbia and $100,000 in Ontario, both fixed, so part of the "
            "growth in the number listed is pay growth (deflate with CPI, wds_, table "
            "18-10-0005-01); Alberta's changes by year. No other province's list is covered. "
            "Role categories are inferred by MapleStats from titles."
        ),
    ),
    patterns=(
        # "earn over $75,000", "salaires de plus de 75 000 $": the listing threshold itself.
        r"\b(?:salar\w*|earn\w*|paid|pay|remuneration|salaire\w*)(?: \S+){0,4} 75 ?000\b",
        _DEPUTY_MINISTER_PAY,
    ),
)
US_TRADE_MEASURES = Topic(
    "us_trade_measures",
    "US measures on trade with Canada",
    US_MEASURE_TERMS,
    (
        PlanStep(
            "us_register_search",
            "US proclamations, executive orders and notices: query in English with phrases in "
            "double quotes ('\"products of Canada\" duties'), document_type="
            "'presidential_document' or 'notice'",
        ),
        PlanStep(
            "us_register_get_document",
            "one document's abstract, dates, amendment notes and official PDF link: "
            "document_number from the search",
        ),
    ),
    (
        (
            "Federal Register results are documents, not duty rates: a later document may amend, "
            "suspend or revoke an earlier one, so none of them proves what duty applies today."
        ),
    ),
    # "US antidumping notices": Canada has its own antidumping duties, so the country must be named.
    patterns=(
        r"\b(?:us|u s|american|united states)(?: \S+){0,3} (?:anti-?dumping|countervailing)\b",
        r"\bdroits? (?:anti-?dumping|compensateurs?) americains?\b",
    ),
)
# Everyday subjects that Statistics Canada's tables answer and that no topic above named: one
# step each, with the main tables (titles and coverage read on the WDS 2026-12-26). They come
# last, so on a tie the more specific topic (overdoses, study permits) stays first.
VITAL_STATISTICS = Topic(
    "vital_statistics",
    "Births, deaths, marriages and divorces",
    (
        "birth",
        "born",
        "baby",
        "fertility",
        "death",
        "died",
        "die",
        "marriage",
        "married",
        "divorce*",
        "naissance",
        "bebe",
        "fecondite",
        "deces",
        "mort",
        "mariage",
    ),
    (
        PlanStep(
            "wds_search_cubes",
            "births (17-10-0016) and deaths (17-10-0006) by province and year, fertility rates "
            "(13-10-0418), leading causes of death (13-10-0394); marriages (39-10-0055) and "
            "divorces (39-10-0051), both to 2020",
        ),
    ),
    shadows=(
        "foreign-born",
        "canadian-born",
        "born outside",
        "born abroad",
        "place of birth",
        "country of birth",
        "date of birth",
        "lieu de naissance",
        "pays de naissance",
        "date de naissance",
    ),
)
EDUCATION = Topic(
    "education",
    "Education: enrolment, graduates, tuition and attainment",
    (
        "education",
        "tuition",
        "university",
        "college",
        "postsecondary",
        "student",
        "graduate",
        "universite",
        "universitaire",
        "postsecondaire",
        "etudiant",
        "diplome",
        "scolarite",
    ),
    (
        PlanStep(
            "wds_search_cubes",
            "postsecondary enrolments (37-10-0018) and graduates (37-10-0020), undergraduate "
            "tuition fees (37-10-0120), educational attainment at ages 25 to 64 by province "
            "(37-10-0130)",
        ),
    ),
    # Study permits are the immigration topic's.
    shadows=("international student", "etudiant etranger", "etudiant international"),
)
POVERTY = Topic(
    "poverty",
    "Poverty, low income and food insecurity",
    (
        "poverty",
        "low income",
        "food insecurity",
        "food bank",
        "pauvrete",
        "faible revenu",
        "insecurite alimentaire",
        "banque alimentaire",
    ),
    (
        PlanStep(
            "wds_search_cubes",
            "low-income statistics by age and family type (11-10-0135), poverty by demographic "
            "group (11-10-0093), food insecurity (13-10-0835); none counts food bank visits",
        ),
    ),
)
TOURISM = Topic(
    "tourism",
    "Tourism and international visitors",
    ("tourism", "tourist", "visitor", "tourisme", "touriste", "touristique", "visiteur"),
    (
        PlanStep(
            "wds_search_cubes",
            "visitors entering Canada by country of residence, monthly (24-10-0050), their trips "
            "and spending (24-10-0064), tourism GDP (36-10-0234) and jobs (36-10-0232)",
        ),
    ),
    shadows=("visitor visa", "visitor record", "visa de visiteur", "fiche de visiteur"),
)
TOPICS = (
    *TOPICS,
    US_TRADE_MEASURES,
    RESEARCH_FUNDING,
    PUBLIC_SALARIES,
    FOREIGN_AID,
    SANCTIONS,
    AVIATION,
    WHO_HEALTH,
    REFUGEE_CLAIMS,
    CORPORATE_OWNERSHIP,
    VITAL_STATISTICS,
    EDUCATION,
    POVERTY,
    TOURISM,
)
