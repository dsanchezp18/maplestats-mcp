"""Constants for the Immigration and Refugee Board's Refugee Protection Division figures.

Two publications, both checked live 2026-11-28 (the suppression policy and the comparison
of the two on 2026-11-29):

- The yearly tables "Claims by Country of Alleged Persecution" on irb-cisr.gc.ca, one HTML
  page per calendar year from 2013 (RPDStat<year>.aspx, SPRStat<year>.aspx in French), each
  about 110 KB: referred, accepted, rejected, abandoned, withdrawn and other, total
  finalized, and pending at the period's end. They are the only place with those outcomes,
  so they are the default source, and the IRB's terms of use (non-commercial reproduction;
  commercial redistribution needs the Government of Canada's permission) govern them. The
  current year's page is year to date ("January to September 2026", pending as of
  2026/09/30). The host has no robots.txt (HTTP 404). Claims referred before 2012-12-15 are
  no longer published.
- The open-data files of dataset 6e47f705-71ed-41f0-8fd5-d1a8508a3b63 on open.canada.ca
  (Open Government Licence - Canada): one cumulative CSV and XLSX per snapshot quarter and
  language (2020 Q4 to 2025 Q4 year ends, then every quarter of 2026), about 160 KB, in
  Windows-1252. Columns: country of persecution, year, outcome (Positive, Negative, Other),
  total. They count every decision rendered since 2013; the tables count claims referred
  on or after 2012-12-15. Positive and negative are the tables' accepted and rejected:
  against every table 2013 to 2026 (2026 Q3 snapshot), the largest difference in a country
  and year is 6 cases (positive or negative) from 2020 on, 0 in 2026, and hundreds in 2013
  to 2019. Other is not the tables' abandoned + withdrawn and other (Haiti 2025: 796
  against 460 + 148; Algeria 2025: 283 against 84 + 191).

Both mark a number the IRB withholds with "--". The IRB's small value suppression policy
(SUPPRESSION_URL_EN) replaces every value under 20 and, where a sum is published with all
its addends, also the second-lowest addend, so that a hidden value cannot be derived by
subtracting the shown ones from the total. That second value can be 20 or more: Afghanistan
2026 shows rejected and abandoned as "--" with 45 left between them, which two values under
20 cannot make. A "--" is therefore not "a value under 20".
"""

CKAN_BASE_URL = "https://open.canada.ca/data/api/3/action/"
DATASET_ID = "6e47f705-71ed-41f0-8fd5-d1a8508a3b63"
DATASET_PAGE_EN = f"https://open.canada.ca/data/en/dataset/{DATASET_ID}"
DATASET_PAGE_FR = f"https://ouvert.canada.ca/data/fr/dataset/{DATASET_ID}"
PORTAL_ORIGIN = "https://open.canada.ca"
# Download links answer 302 to a signed Azure blob URL (confirmed live 2026-11-28).
FILE_HOSTS = frozenset({"open.canada.ca", "opencanada.blob.core.windows.net"})

INDEX_URL_EN = "https://www.irb-cisr.gc.ca/en/statistics/protection/Pages/index.aspx"
INDEX_URL_FR = "https://www.irb-cisr.gc.ca/fr/statistiques/asile/Pages/index.aspx"
PAGE_URL_EN = "https://www.irb-cisr.gc.ca/en/statistics/protection/Pages/RPDStat{year}.aspx"
PAGE_URL_FR = "https://www.irb-cisr.gc.ca/fr/statistiques/asile/Pages/SPRStat{year}.aspx"
TERMS_URL_EN = "https://irb-cisr.gc.ca/en/terms-conditions"
TERMS_URL_FR = "https://irb-cisr.gc.ca/fr/termes-conditions"
# The IRB's own statement of what "--" replaces (read 2026-11-29): values under 20, and the
# second-lowest addend of a sum so that a hidden value cannot be derived from the total.
SUPPRESSION_URL_EN = "https://www.irb-cisr.gc.ca/en/statistics/Pages/small-value-suppression.aspx"
SUPPRESSION_URL_FR = "https://www.irb-cisr.gc.ca/fr/statistiques/Pages/small-value-suppression.aspx"
FIRST_YEAR = 2013
PAGE_MAX_BYTES = 2 * 1024 * 1024
FILE_MAX_BYTES = 5 * 1024 * 1024

RATE_LIMIT_SOURCE = "irb-rpd"
RATE_LIMIT_PER_SECOND = 2.0
RATE_LIMIT_CAPACITY = 4.0
# open.canada.ca asks for a 20 s crawl delay (robots.txt, read 2026-11-29), and the CKAN
# family paces it with two buckets that this module shares, so its downloads and lookups
# add to ckan_read_resource's instead of doubling the pace on that host:
# "ckan-resolve-federal" for the dataset lookup (modules/ckan/files.py::_buckets) and
# "ckan-files-federal" for the file (the same function). Both are read from
# ckan.constants.PORTALS["federal"] in client.py, never copied here.
CKAN_RESOLVE_RATE_LIMIT_SOURCE = "ckan-resolve-federal"
CKAN_FILES_RATE_LIMIT_SOURCE = "ckan-files-federal"

# The pages and files change once a quarter.
CACHE_TTL_SECONDS = 6 * 60 * 60

ROWS_DEFAULT = 200
ROWS_MAX = 500

SUPPRESSED = "--"
SUPPRESSION_THRESHOLD = 20

# ISO 3166-1 alpha-3 code -> every spelling the yearly tables (2013 to 2026, both
# languages) and the open-data files use for that country, folded as client.fold() does
# (accents, case and punctuation removed). Built from the labels read live 2026-11-28; the
# pages are edited by hand, so the same country appears as "Congo, Democratic Republic of
# the (Zaire)", "Congo, Democratic Republic", "H aïti" or "Ma roc". Rows the IRB does not
# tie to one state have no code: see NON_STATE_LABELS.
COUNTRY_LABELS: dict[str, tuple[str, ...]] = {
    "AFG": ("afghanistan",),
    "AGO": ("angola",),
    "AIA": ("anguilla",),
    "ALB": (
        "albania",
        "albanie",
    ),
    "ARE": (
        "emirats arabes unis",
        "united arab emirates",
    ),
    "ARG": (
        "argentina",
        "argentine",
    ),
    "ARM": (
        "armenia",
        "armenie",
    ),
    "ATG": (
        "antigua and barbuda",
        "antigua et barbuda",
    ),
    "AUS": (
        "australia",
        "australie",
    ),
    "AUT": (
        "austria",
        "autriche",
    ),
    "AZE": (
        "azerbaidjan",
        "azerbaijan",
    ),
    "BDI": ("burundi",),
    "BEL": (
        "belgique",
        "belgium",
    ),
    "BEN": ("benin",),
    "BFA": ("burkina faso",),
    "BGD": ("bangladesh",),
    "BGR": (
        "bulgaria",
        "bulgarie",
    ),
    "BHR": (
        "bahrain",
        "bahrein",
    ),
    "BHS": ("bahamas",),
    "BIH": (
        "bosnia and herzegovina",
        "bosnie herzegovine",
    ),
    "BLR": (
        "belarus",
        "belarus bielorussie",
        "belarus byelorussia",
    ),
    "BLZ": ("belize",),
    "BMU": (
        "bermuda",
        "bermude",
        "bermudes",
    ),
    "BOL": (
        "bolivia",
        "bolivie",
    ),
    "BRA": (
        "brazil",
        "bresil",
    ),
    "BRB": (
        "barbade",
        "barbados",
    ),
    "BRN": ("brunei",),
    "BTN": (
        "bhoutan",
        "bhutan",
    ),
    "BWA": ("botswana",),
    "CAF": (
        "central african rep",
        "central african republic",
        "rep centraficaine",
        "rep centrafricaine",
        "republique centraficaine",
        "republique centrafricaine",
    ),
    "CAN": ("canada",),
    "CHE": (
        "suisse",
        "switzerland",
    ),
    "CHL": (
        "chile",
        "chili",
    ),
    "CHN": (
        "china",
        "chine",
    ),
    "CIV": (
        "cote d ivoire",
        "cote d ivoire ivory coast",
        "ivory coast",
    ),
    "CMR": (
        "cameroon",
        "cameroun",
    ),
    "COD": (
        "congo democratic republic",
        "congo democratic republic of the",
        "congo democratic republic of the zaire",
        "congo republique democratique",
        "congo republique democratique du",
        "congo republique democratique du zaire",
    ),
    "COG": (
        "congo brazzaville",
        "congo republic of the brazzaville",
        "congo republique du brazzavile",
        "congo republique du brazzaville",
    ),
    "COL": (
        "colombia",
        "colombie",
    ),
    "COM": (
        "comores",
        "comoros",
    ),
    "CPV": (
        "cap vert",
        "cape verde",
    ),
    "CRI": ("costa rica",),
    "CUB": ("cuba",),
    "CYM": (
        "cayman islands",
        "iles caimaines",
    ),
    "CYP": (
        "chypre",
        "cyprus",
    ),
    "CZE": (
        "czech republic",
        "rep tcheque",
        "republique tcheque",
    ),
    "DEU": (
        "allemagne",
        "germany",
    ),
    "DJI": ("djibouti",),
    "DMA": (
        "dominica",
        "dominique",
    ),
    "DNK": (
        "danemark",
        "denmark",
    ),
    "DOM": (
        "dominican republic",
        "rep dominicaine",
        "republique dominicaine",
    ),
    "DZA": (
        "algeria",
        "algerie",
    ),
    "ECU": (
        "ecuador",
        "equateur",
    ),
    "EGY": (
        "egypt",
        "egypte",
    ),
    "ERI": (
        "eritrea",
        "erythree",
    ),
    "ESH": (
        "sahara occidental",
        "western sahara",
    ),
    "ESP": (
        "espagne",
        "spain",
    ),
    "EST": (
        "estonia",
        "estonie",
    ),
    "ETH": (
        "ethiopia",
        "ethiopie",
    ),
    "FIN": (
        "finland",
        "finlande",
    ),
    "FJI": (
        "fidji",
        "fiji",
    ),
    "FLK": (
        "falkland iles",
        "falkland islands",
    ),
    "FRA": ("france",),
    "GAB": ("gabon",),
    "GBR": (
        "royaume uni",
        "united kingdom",
    ),
    "GEO": (
        "georgia",
        "georgie",
    ),
    "GHA": ("ghana",),
    "GIB": ("gibraltar",),
    "GIN": (
        "guinea",
        "guinee",
    ),
    "GLP": ("guadeloupe",),
    "GMB": (
        "gambia",
        "gambie",
    ),
    "GNB": (
        "guinea bissau",
        "guinee bissau",
    ),
    "GNQ": (
        "equatorial guinea",
        "guinee equatoriale",
    ),
    "GRC": (
        "grece",
        "greece",
    ),
    "GRD": (
        "grenada",
        "grenade",
    ),
    "GTM": ("guatemala",),
    "GUF": (
        "french guiana",
        "guiane francaise",
    ),
    "GUY": ("guyana",),
    "HKG": (
        "hong kong",
        "hong kong sar",
        "hong kong zas",
    ),
    "HND": ("honduras",),
    "HRV": (
        "croatia",
        "croatie",
    ),
    "HTI": (
        "h aiti",
        "haiti",
    ),
    "HUN": (
        "h ongrie",
        "hongrie",
        "hungary",
    ),
    "IDN": (
        "indonesia",
        "indonesie",
    ),
    "IND": (
        "inde",
        "india",
    ),
    "IRL": (
        "ireland",
        "irlande",
    ),
    "IRN": ("iran",),
    "IRQ": ("iraq",),
    "ISR": ("israel",),
    "ITA": (
        "italie",
        "italy",
    ),
    "JAM": (
        "jamaica",
        "jamaique",
    ),
    "JOR": (
        "jordan",
        "jordanie",
    ),
    "JPN": (
        "japan",
        "japon",
    ),
    "KAZ": ("kazakhstan",),
    "KEN": ("kenya",),
    "KGZ": (
        "kirghizistan",
        "kyrgyzstan",
    ),
    "KHM": (
        "cambodge",
        "cambodia",
    ),
    "KNA": (
        "saint christophe et nieves",
        "saint kitts and nevis",
        "saint kitts and nevis fed of",
        "saint kitts and nevis federation of",
        "saint kitts et nevis",
    ),
    "KOR": (
        "coree republique de coree du sud",
        "coree republique de sud",
        "coree sud",
        "korea r south",
        "korea republic of south",
        "korea republic of south korea",
    ),
    "KWT": (
        "koweit",
        "kuwait",
    ),
    "LAO": ("laos",),
    "LBN": (
        "lebanon",
        "liban",
    ),
    "LBR": ("liberia",),
    "LBY": (
        "libya",
        "libye",
    ),
    "LCA": (
        "saint lucia",
        "sainte lucie",
    ),
    "LKA": ("sri lanka",),
    "LSO": ("lesotho",),
    "LTU": (
        "lithuania",
        "lituanie",
    ),
    "LUX": ("luxembourg",),
    "LVA": (
        "latvia",
        "lettonie",
    ),
    "MAC": ("macao",),
    "MAR": (
        "ma roc",
        "maroc",
        "morocco",
    ),
    "MCO": ("monaco",),
    "MDA": (
        "moldavie",
        "moldavie republique de",
        "moldova",
        "moldova republic of",
    ),
    "MDG": ("madagascar",),
    "MDV": ("maldives",),
    "MEX": (
        "mexico",
        "mexique",
    ),
    "MHL": (
        "marshall islands",
        "marshall les iles",
    ),
    "MKD": (
        "macedoine du nord",
        "macedonia",
        "macedonie",
        "north macedonia",
        "north macedonia republic of",
        "rep de macedoine du nord",
    ),
    "MLI": ("mali",),
    "MLT": (
        "malta",
        "malte",
    ),
    "MMR": (
        "myanmar birmanie",
        "myanmar burma",
    ),
    "MNE": ("montenegro",),
    "MNG": (
        "mongolia",
        "mongolie",
    ),
    "MOZ": ("mozambique",),
    "MRT": (
        "mauritania",
        "mauritanie",
    ),
    "MUS": (
        "maurice",
        "maurice ile",
        "mauritius",
    ),
    "MWI": ("malawi",),
    "MYS": (
        "malaisie",
        "malaysia",
        "malaysie",
    ),
    "NAM": (
        "namibia",
        "namibie",
    ),
    "NCL": (
        "new caledonia",
        "nouvelle caledonie",
    ),
    "NER": ("niger",),
    "NGA": ("nigeria",),
    "NIC": ("nicaragua",),
    "NLD": (
        "netherlands",
        "pays bas",
    ),
    "NOR": (
        "norvege",
        "norway",
    ),
    "NPL": ("nepal",),
    "NZL": (
        "new zealand",
        "nouvelle zelande",
    ),
    "OMN": ("oman",),
    "PAK": ("pakistan",),
    "PAN": ("panama",),
    "PCN": (
        "pitcairn ile",
        "pitcairn island",
    ),
    "PER": (
        "perou",
        "peru",
    ),
    "PHL": ("philippines",),
    "PNG": (
        "papouasie nouvelle guinee",
        "papua new guinea",
    ),
    "POL": (
        "poland",
        "pologne",
    ),
    "PRK": (
        "coree nord",
        "coree republique populaire democratique de coree du nord",
        "coree republique populaire democratique de nord",
        "korea democratic people s republic of north",
        "korea democratic people s republic of north korea",
        "korea dpr north",
    ),
    "PRT": ("portugal",),
    "PRY": ("paraguay",),
    "PSE": (
        "palestine",
        "palestine territory occupied",
        "palestinian territory occupied",
        "palestinien occupe territoire",
        "territoire palestinien occupe",
    ),
    "QAT": ("qatar",),
    "ROU": (
        "romania",
        "roumanie",
    ),
    "RUS": (
        "russia",
        "russie",
    ),
    "RWA": ("rwanda",),
    "SAU": (
        "arabie saoudite",
        "saudi arabia",
    ),
    "SDN": (
        "soudan",
        "sudan",
    ),
    "SEN": ("senegal",),
    "SGP": (
        "singapore",
        "singapour",
    ),
    "SLB": (
        "salomon iles",
        "solomon islands",
    ),
    "SLE": ("sierra leone",),
    "SLV": ("el salvador",),
    "SMR": (
        "saint marin",
        "san marino",
    ),
    "SOM": (
        "somalia",
        "somalie",
    ),
    "SRB": (
        "serbia",
        "serbie",
    ),
    "SSD": (
        "soudan du sud",
        "soudan sud",
        "south sudan",
        "sudan south",
    ),
    "SUR": ("suriname",),
    "SVK": (
        "republique slovaquie",
        "slovakia",
        "slovakia slovak republic",
        "slovaquie",
    ),
    "SVN": (
        "slovenia",
        "slovenie",
    ),
    "SWE": (
        "suede",
        "sweden",
    ),
    "SWZ": (
        "eswatini swaziland",
        "swaziland",
    ),
    "SYC": ("seychelles",),
    "SYR": (
        "syria",
        "syrie",
    ),
    "TCA": (
        "iles turques et caiques",
        "turks and caicos islands",
        "turks et caiques iles",
    ),
    "TCD": (
        "chad",
        "tchad",
    ),
    "TGO": ("togo",),
    "THA": (
        "thailand",
        "thailande",
    ),
    "TJK": (
        "tadjikistan",
        "tajikistan",
    ),
    "TKM": ("turkmenistan",),
    "TTO": (
        "trinidad and tobago",
        "trinite et tobago",
    ),
    "TUN": (
        "tunisia",
        "tunisie",
    ),
    "TUR": (
        "turkey",
        "turkiye",
        "turquie",
    ),
    "TWN": ("taiwan",),
    "TZA": (
        "tanzania",
        "tanzanie",
    ),
    "UGA": (
        "ouganda",
        "uganda",
    ),
    "UKR": ("ukraine",),
    "URY": ("uruguay",),
    "USA": (
        "etats unis",
        "united states",
        "united states of america",
    ),
    "UZB": (
        "ouzbekistan",
        "uzbekistan",
    ),
    "VCT": (
        "saint vincent",
        "saint vincent and the grenadines",
        "saint vincent et les grenadines",
    ),
    "VEN": ("venezuela",),
    "VGB": (
        "british virgin island",
        "iles vierges britan",
    ),
    "VNM": (
        "viet nam",
        "vietnam",
    ),
    "WSM": (
        "samoa",
        "samoa occidentales",
        "western samoa",
        "western saomoa",
    ),
    "XKX": ("kosovo",),
    "YEM": ("yemen",),
    "ZAF": (
        "afrique du sud",
        "south africa",
    ),
    "ZMB": (
        "zambia",
        "zambie",
    ),
    "ZWE": ("zimbabwe",),
}

# Rows the IRB does not tie to one state have no ISO code. Each is one group holding its
# English and its French label, folded as client.fold() does, so a query in either language
# finds the row on either language's page and in either language's file ("Stateless" finds
# "Apatride"). Every label was read live 2026-11-29 on the yearly tables 2013 to 2026 and the
# 2026 Q3 decisions files in both languages; "Irelande du Nord" is the French page's own
# misspelling of Irlande du Nord, kept beside the correct form. A label here must not be one
# of COUNTRY_LABELS (tests keep the two apart).
NON_STATE_LABELS: dict[str, tuple[str, ...]] = {
    "blank": ("blank", "blanc"),
    "england": ("england", "angleterre"),
    "nevis": ("nevis", "ile nieves"),
    "northern_ireland": ("northern ireland", "irelande du nord", "irlande du nord"),
    "stateless": ("stateless", "apatride"),
    "uk_protected_person": ("uk brit protected person", "r u protege britannique"),
    "unknown": ("unknown", "inconnu"),
    "yugoslavia": ("yugoslavia", "yougoslavie"),
}

ISO2_TO_ISO3: dict[str, str] = {
    "FK": "FLK",
    "PN": "PCN",
    "TW": "TWN",
    "AF": "AFG",
    "AO": "AGO",
    "AI": "AIA",
    "AL": "ALB",
    "AE": "ARE",
    "AR": "ARG",
    "AM": "ARM",
    "AG": "ATG",
    "AU": "AUS",
    "AT": "AUT",
    "AZ": "AZE",
    "BI": "BDI",
    "BE": "BEL",
    "BJ": "BEN",
    "BF": "BFA",
    "BD": "BGD",
    "BG": "BGR",
    "BH": "BHR",
    "BS": "BHS",
    "BA": "BIH",
    "BY": "BLR",
    "BZ": "BLZ",
    "BM": "BMU",
    "BO": "BOL",
    "BR": "BRA",
    "BB": "BRB",
    "BN": "BRN",
    "BT": "BTN",
    "BW": "BWA",
    "CF": "CAF",
    "CA": "CAN",
    "CH": "CHE",
    "CL": "CHL",
    "CN": "CHN",
    "CI": "CIV",
    "CM": "CMR",
    "CD": "COD",
    "CG": "COG",
    "CO": "COL",
    "KM": "COM",
    "CV": "CPV",
    "CR": "CRI",
    "CU": "CUB",
    "KY": "CYM",
    "CY": "CYP",
    "CZ": "CZE",
    "DE": "DEU",
    "DJ": "DJI",
    "DM": "DMA",
    "DK": "DNK",
    "DO": "DOM",
    "DZ": "DZA",
    "EC": "ECU",
    "EG": "EGY",
    "ER": "ERI",
    "EH": "ESH",
    "ES": "ESP",
    "EE": "EST",
    "ET": "ETH",
    "FI": "FIN",
    "FJ": "FJI",
    "FR": "FRA",
    "GA": "GAB",
    "GB": "GBR",
    "GE": "GEO",
    "GH": "GHA",
    "GI": "GIB",
    "GN": "GIN",
    "GP": "GLP",
    "GM": "GMB",
    "GW": "GNB",
    "GQ": "GNQ",
    "GR": "GRC",
    "GD": "GRD",
    "GT": "GTM",
    "GF": "GUF",
    "GY": "GUY",
    "HK": "HKG",
    "HN": "HND",
    "HR": "HRV",
    "HT": "HTI",
    "HU": "HUN",
    "ID": "IDN",
    "IN": "IND",
    "IE": "IRL",
    "IR": "IRN",
    "IQ": "IRQ",
    "IL": "ISR",
    "IT": "ITA",
    "JM": "JAM",
    "JO": "JOR",
    "JP": "JPN",
    "KZ": "KAZ",
    "KE": "KEN",
    "KG": "KGZ",
    "KH": "KHM",
    "KN": "KNA",
    "KR": "KOR",
    "KW": "KWT",
    "LA": "LAO",
    "LB": "LBN",
    "LR": "LBR",
    "LY": "LBY",
    "LC": "LCA",
    "LK": "LKA",
    "LS": "LSO",
    "LT": "LTU",
    "LU": "LUX",
    "LV": "LVA",
    "MO": "MAC",
    "MA": "MAR",
    "MC": "MCO",
    "MD": "MDA",
    "MG": "MDG",
    "MV": "MDV",
    "MX": "MEX",
    "MH": "MHL",
    "MK": "MKD",
    "ML": "MLI",
    "MT": "MLT",
    "MM": "MMR",
    "ME": "MNE",
    "MN": "MNG",
    "MZ": "MOZ",
    "MR": "MRT",
    "MU": "MUS",
    "MW": "MWI",
    "MY": "MYS",
    "NA": "NAM",
    "NC": "NCL",
    "NE": "NER",
    "NG": "NGA",
    "NI": "NIC",
    "NL": "NLD",
    "NO": "NOR",
    "NP": "NPL",
    "NZ": "NZL",
    "OM": "OMN",
    "PK": "PAK",
    "PA": "PAN",
    "PE": "PER",
    "PH": "PHL",
    "PG": "PNG",
    "PL": "POL",
    "KP": "PRK",
    "PT": "PRT",
    "PY": "PRY",
    "PS": "PSE",
    "QA": "QAT",
    "RO": "ROU",
    "RU": "RUS",
    "RW": "RWA",
    "SA": "SAU",
    "SD": "SDN",
    "SN": "SEN",
    "SG": "SGP",
    "SB": "SLB",
    "SL": "SLE",
    "SV": "SLV",
    "SM": "SMR",
    "SO": "SOM",
    "RS": "SRB",
    "SS": "SSD",
    "SR": "SUR",
    "SK": "SVK",
    "SI": "SVN",
    "SE": "SWE",
    "SZ": "SWZ",
    "SC": "SYC",
    "SY": "SYR",
    "TC": "TCA",
    "TD": "TCD",
    "TG": "TGO",
    "TH": "THA",
    "TJ": "TJK",
    "TM": "TKM",
    "TT": "TTO",
    "TN": "TUN",
    "TR": "TUR",
    "TZ": "TZA",
    "UG": "UGA",
    "UA": "UKR",
    "UY": "URY",
    "US": "USA",
    "UZ": "UZB",
    "VC": "VCT",
    "VE": "VEN",
    "VG": "VGB",
    "VN": "VNM",
    "WS": "WSM",
    "XK": "XKX",
    "YE": "YEM",
    "ZA": "ZAF",
    "ZM": "ZMB",
    "ZW": "ZWE",
}
