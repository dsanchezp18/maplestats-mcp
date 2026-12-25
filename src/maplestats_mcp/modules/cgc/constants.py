"""Constants for the Canadian Grain Commission statistics files (checked 2026-12-25).

The Commission moved to canada.ca in October 2026. The statistics pages there list the
exports files and the weekly files from crop year 2018-19 on, and only those are updated:
grainscanada.gc.ca still answers with the copies of the move (weekly file last modified
2026-10-09, exports 2026-09-29). The weekly files of 2018-19 to 2022-23 are byte for byte
the same on both sites. Those of 2013-14 to 2017-18 are not on canada.ca, so they are still
read from the old site.

The old site fails the TLS handshake now and then (SSL_ERROR_SYSCALL from curl,
ConnectError from httpx), with either ALPN offer: 3 of 15 fresh connections on 2026-09-26.
It is not the ALPN block StatCan has; a retry succeeds, so the client retries connection
failures more than the shared default (see client._download). It also stops accepting
connections from an address that opens several at once (2026-12-25).
"""

from __future__ import annotations

HOST = "www.canada.ca"
FILES = f"https://{HOST}/content/dam/cgc-ccg/documents/statistiques-statistics/"
WEEKLY_PAGE_EN = (
    f"https://{HOST}/en/grain-commission/services/statistics/grain-statistics-weekly.html"
)
WEEKLY_FILES_EN = FILES + "grain-statistics-weekly/"
WEEKLY_FILES_FR = FILES + "statistiques-hebdomadaires-grains/"

# Monthly exports from licensed facilities, January 2013 onward. The English
# and French files have the same rows in a different order.
EXPORTS_URL_EN = FILES + "exports-grain-licensed-facilities/exports-grain-licensed-facilities.csv"
EXPORTS_URL_FR = (
    FILES + "exportations-grain-installations-agrees/exportations-grain-installations-agrees.csv"
)

OLD_HOST = "www.grainscanada.gc.ca"
OLD_WEEKLY_EN = f"https://{OLD_HOST}/en/grain-research/statistics/grain-statistics-weekly/"
OLD_WEEKLY_FR = f"https://{OLD_HOST}/fr/recherche-donnees/statistiques/statistique-hebdomadaire/"

# Grain Statistics Weekly CSVs exist from crop year 2013-14 (listed on the
# federal CKAN record); canada.ca has 2018-19 onward.
FIRST_CROP_YEAR = 2013
FIRST_CANADA_CA_YEAR = 2018
# From 2025-26 the files have other names ("grain-stats-weekly-2025-2026.csv").
FIRST_NEW_NAME_YEAR = 2025

# The crop year runs August 1 to July 31. The CGC is in Winnipeg.
CROP_YEAR_START_MONTH = 8
TIMEZONE = "America/Winnipeg"

RATE_LIMIT_SOURCE = "cgc"
RATE_LIMIT_PER_SECOND = 1.0
RATE_LIMIT_CAPACITY = 2.0

# A full crop year of the weekly CSV is about 25 MB (2024-25: 24.7 MB,
# 219,182 rows); the exports file is about 4 MB.
MAX_FILE_BYTES = 60 * 1024 * 1024
DOWNLOAD_TIMEOUT_SECONDS = 120.0
# Extra passes over the shared client's own 3 attempts, for the handshake
# failures described above and canada.ca's passing redirects (see client._download).
DOWNLOAD_PASSES = 3

# The weekly file is replaced on Thursdays; past crop years change rarely.
CURRENT_WEEKLY_TTL_SECONDS = 3 * 60 * 60
PAST_WEEKLY_TTL_SECONDS = 7 * 24 * 60 * 60
EXPORTS_TTL_SECONDS = 12 * 60 * 60

ROWS_DEFAULT = 200
ROWS_MAX = 5000
VALUES_LISTED_MAX = 60
