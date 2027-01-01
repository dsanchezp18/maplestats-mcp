"""Constants for the Public Accounts transfer payment files.

Read live 2027-01-01, every file from 2003 to 2026:
- Package 69bdc3eb-e919-4854-bc52-a435a3e19092 on open.canada.ca (Open Government Licence -
  Canada) lists one CSV a year, UTF-8 with a BOM, 3 to 14 MB and 10,402 to 27,749 rows. The
  year in the file name is the one the fiscal year ends in: pt-tp-2026.csv is 2025-2026.
- From 2022 a file holds both languages (columns ending _eng and _fra); before that there is
  one file a language (pt-tp-2021-eng.csv, pt-tp-2021-fra.csv).
- City, province and country are columns from the 2019 file on. Before, the place is part of
  the recipient's name ("Province of Nova Scotia, Halifax, Nova Scotia").
- From the 2010 file on, a program has a row without a recipient that carries its total in
  Xpnd-current-yr, and 0 in Aggregate-payments; recipient rows are the reverse. Adding all
  rows of both columns would count the money twice.
- Payments under $100,000 are one line per program: "Payments under $100,000 (382)".
- Amounts are whole dollars; 2 to 83 rows a year are negative (recoveries).
"""

PACKAGE_ID = "69bdc3eb-e919-4854-bc52-a435a3e19092"
DATASET_PAGE = "https://open.canada.ca/data/{lang}/dataset/" + PACKAGE_ID
ALLOWED_HOSTS = frozenset({"donnees-data.tpsgc-pwgsc.gc.ca"})
MAX_FILE_BYTES = 40 * 1024 * 1024

SOURCE = "public_accounts"
RATE_LIMIT_PER_SECOND = 2.0
RATE_LIMIT_CAPACITY = 4.0
CACHE_TTL_SECONDS = 24 * 60 * 60

LIMIT_DEFAULT = 25
LIMIT_MAX = 200

FIRST_YEAR_WITH_PROGRAM_TOTALS = 2009  # 2009-2010
FIRST_YEAR_WITH_PROVINCE = 2018  # 2018-2019

PROVINCES: dict[str, tuple[str, str]] = {
    "AB": ("Alberta", "Alberta"),
    "BC": ("British Columbia", "Colombie-Britannique"),
    "MB": ("Manitoba", "Manitoba"),
    "NB": ("New Brunswick", "Nouveau-Brunswick"),
    "NL": ("Newfoundland and Labrador", "Terre-Neuve-et-Labrador"),
    "NS": ("Nova Scotia", "Nouvelle-Écosse"),
    "NT": ("Northwest Territories", "Territoires du Nord-Ouest"),
    "NU": ("Nunavut", "Nunavut"),
    "ON": ("Ontario", "Ontario"),
    "PE": ("Prince Edward Island", "Île-du-Prince-Édouard"),
    "QC": ("Quebec", "Québec"),
    "SK": ("Saskatchewan", "Saskatchewan"),
    "YT": ("Yukon", "Yukon"),
}
