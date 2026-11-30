"""Addresses, file list and limits of the gac_aid module (checked live 2026-11-28)."""

from __future__ import annotations

SOURCE = "gac_aid"
HOST = "w05.international.gc.ca"
BASE_URL = f"https://{HOST}/projectbrowser-banqueprojets/iita-iati"
# The open.canada.ca record that states the licence and the daily update.
RECORD_URL = "https://open.canada.ca/data/en/dataset/2f7e22f0-88f6-430c-9723-547043f898ad"
RECORD_URL_FR = "https://ouvert.canada.ca/data/fr/dataset/2f7e22f0-88f6-430c-9723-547043f898ad"
REGISTRY_URL = "https://iatiregistry.org/publisher/gac-amc"
# One project's page in the Project Browser, by project number and language.
PROJECT_PAGE = (
    f"https://{HOST}/projectbrowser-banqueprojets/project-projet/details/{{number}}?Lang={{lang}}"
)

# The six activity files the IATI registry lists for publisher gac-amc, by the key in
# their name (dfatd-maecd_activit_status_<key>.xml) and the one IATI activity-status
# code each holds. Read on 2026-11-28: 1,855 + 815 + 1,009 + 1,172 + 1,105 + 2,940 =
# 8,896 activities, no identifier in two files. The closed projects are split by end
# date (4: 2023 on; 4a: 2020-2022; 4b: 2017-2019; 4c: before 2017). There is no file
# for status 1 (pipeline), 5 (cancelled) or 6 (suspended): those keys answer 404.
FILES: dict[str, str] = {"2": "2", "3": "3", "4": "4", "4a": "4", "4b": "4", "4c": "4"}
STATUS_NAMES: dict[str, str] = {"implementation": "2", "finalisation": "3", "closed": "4"}
IATI_VERSION = "2.03"

# The 40 MB file cap of shared/csv_files.py, applied to the decoded XML.
MAX_FILE_BYTES = 40 * 1024 * 1024
# The files are read one at a time, in every call and across calls (client.py's host lock):
# the owner's rule for large files on a government host, and it also keeps a single body
# of XML (at most 30 MB) in memory at once. The host serves about 1 MB a second per
# connection (gzipped).
DOWNLOAD_TIMEOUT_SECONDS = 90.0
RATE_LIMIT_PER_SECOND = 2.0
RATE_LIMIT_CAPACITY = 2.0
# The files are rebuilt once a day (Last-Modified 13:31 GMT on 2026-11-27).
CACHE_TTL_SECONDS = 6 * 3600

# GAC writes an unknown date as 1900-01-01 (100 planned end dates in the oldest file,
# 52 start dates and 52 transaction dates on 2026-11-28).
PLACEHOLDER_DATE = "1900-01-01"

SEARCH_DEFAULT = 20
# A row carries up to five recipients, three sectors and a 300-character snippet: a page of
# 100 Haiti projects was 167 KB in English and 173 KB in French, most of the 200,000-byte
# budget of shared/limits.py. Fifty rows stay near 90 KB in French, which leaves room for
# longer titles and snippets. The budget itself is not raised.
SEARCH_MAX = 50
SUMMARY_DEFAULT = 50
SUMMARY_MAX = 300
# What one project's page returns of each list, and of each result text.
DETAIL_LIST_MAX = 200
RESULT_TEXT_MAX_CHARS = 3000
DESCRIPTION_SNIPPET_CHARS = 300
ROW_RECIPIENTS_MAX = 5
ROW_SECTORS_MAX = 3
# Shares that add up to 100 within this many points are whole (9.09 x 11 = 99.99).
SHARE_TOLERANCE = 0.5

# Names people use for a country that the IATI code list spells another way, folded the way
# parse.fold() folds (lower case, no accents, single spaces), by the code they stand for.
# The list is short on purpose: the common names found refused on 2026-11-28 (Vietnam, Syria,
# Laos, Turkey, Russia, Ivory Coast, DRC, the West Bank and Gaza), the usual short forms of a
# few long official names (USA, UK, South Korea), and the names of the withdrawn codes that
# GAC does not use (Burma BU, Zaire ZR, East Timor TP), which now lead to their successors.
# A name that fits two entries (Korea, Congo) is left out: the caller is asked which one.
COUNTRY_ALIASES: dict[str, str] = {
    "vietnam": "VN",
    "syria": "SY",
    "syrie": "SY",
    "laos": "LA",
    "turkey": "TR",
    "turquie": "TR",
    "russia": "RU",
    "ivory coast": "CI",
    "burma": "MM",
    "birmanie": "MM",
    "east timor": "TL",
    "timor oriental": "TL",
    "zaire": "CD",
    "drc": "CD",
    "rdc": "CD",
    "dr congo": "CD",
    "congo kinshasa": "CD",
    "democratic republic of the congo": "CD",
    "democratic republic of congo": "CD",
    "republique democratique du congo": "CD",
    "republic of the congo": "CG",
    "congo brazzaville": "CG",
    "republique du congo": "CG",
    "west bank and gaza": "PS",
    "west bank and gaza strip": "PS",
    "west bank": "PS",
    "gaza": "PS",
    "gaza strip": "PS",
    "occupied palestinian territory": "PS",
    "palestinian territories": "PS",
    "cisjordanie et bande de gaza": "PS",
    "cisjordanie": "PS",
    "bande de gaza": "PS",
    "territoires palestiniens": "PS",
    "swaziland": "SZ",
    "czech republic": "CZ",
    "republique tcheque": "CZ",
    "macedonia": "MK",
    "cape verde": "CV",
    "cap vert": "CV",
    "united states": "US",
    "usa": "US",
    "u s a": "US",
    "uk": "GB",
    "great britain": "GB",
    "britain": "GB",
    "royaume uni": "GB",
    "south korea": "KR",
    "republic of korea": "KR",
    "coree du sud": "KR",
    "north korea": "KP",
    "dprk": "KP",
    "coree du nord": "KP",
    "uae": "AE",
    "united republic of tanzania": "TZ",
}
