"""Constants for the WHO Global Health Observatory (GHO) OData API module.

Base URL, entity sets, query options and response shapes checked live on
2026-11-29 (see client.py's module docstring).
"""

from __future__ import annotations

from maplestats_mcp.shared.licences import LICENCES_FR, SOURCE_LICENCES

BASE_URL = "https://ghoapi.azureedge.net/api/"
SOURCE = "who-gho"

TERMS_URL = "https://www.who.int/about/policies/publishing/data-policy/terms-and-conditions"

# WHO's data terms, read on 2026-11-29 (the page the GHO OData API documentation and the
# data policy point to: "Terms and conditions of use for WHO data compilations,
# aggregations, evaluations and analyses"). They are a licence of their own: use is
# licensed "for public health purposes" (clause 1), the datasets may not be sold or passed
# to third parties outside that use, may not be used with the promotion of a commercial
# enterprise or its products (clause 5), may be altered only minimally (clause 4), and
# WHO's name and emblem may not be used. Attribution is "WHO, title of dataset, year, date
# of access", acknowledging the countries that provided the underlying data (clause 3).
# WHO "reserves the right at any time ... to modify or discontinue, temporarily or
# permanently, the Datasets" with or without prior notice (clause 10).
#
# Owner decision: this module ships under these terms, not under CC BY-NC-SA 3.0 IGO. That
# Creative Commons licence is the one WHO puts on its *publications* (its Copyright,
# Licensing and Permissions page); it appears nowhere in the data terms, which have no
# share-alike clause, so it is kept out of the text below that every result carries.
# data.who.int, WHO's newer portal, carries different terms (CC BY 4.0 plus conditions)
# that apply to datasets published there, not to this API.
# The texts themselves live in shared/licences.py (one copy for provenance and the
# commercial-use table).
LICENCE = SOURCE_LICENCES[SOURCE]
LICENCE_FR = LICENCES_FR[LICENCE]

# The API publishes no rate limit and sent no rate-limit header (checked 2026-11-29: eight
# parallel calls and 300 sequential ones at about one a second all answered HTTP 200).
# It sits behind Azure Front Door with `Cache-Control: public, max-age=3600`; data calls
# took 0.6 to 3 s (a 1,000-row page 2.5 s), the whole 8 MB life expectancy table 3.8 s.
RATE_LIMIT_SOURCE = "who"
RATE_LIMIT_PER_SECOND = 2.0
RATE_LIMIT_CAPACITY = 3.0

TIMEOUT_SECONDS = 45.0
# The $metadata document (12 MB, 4 s) and `$expand` (23 s for one dimension) are never read.
CATALOGUE_TIMEOUT_SECONDS = 60.0

# 3,093 indicators (414 KB, 1.9 s): changes a few times a year.
CACHE_TTL_CATALOGUE_SECONDS = 24 * 60 * 60
CACHE_TTL_DIMENSIONS_SECONDS = 24 * 60 * 60
# Rows carry their own update date (2026-10-01 for the life expectancy series, 2025-07
# for others); WHO revises series a few times a year.
CACHE_TTL_DATA_SECONDS = 6 * 60 * 60

# An explicit `$top` above 1000 is refused (HTTP 400 "The limit of '1000' for Top query
# has been exceeded"), while a call with no `$top` returns every matching row in one
# answer, unpaged (14,112 rows, 8.4 MB for WHOSIS_000001). Series are therefore read in
# pages of the API's own ceiling, `$orderby=Id` so that `$skip` pages do not overlap
# (three pages checked: 3,000 distinct ids, in order). A request that matches more than
# MAX_PAGES pages is refused, never cut.
PAGE_ROWS = 1000
MAX_PAGES = 10
MAX_ROWS = PAGE_ROWS * MAX_PAGES

# Canada's own rows for one indicator ran from 1 to 564 in the 300 indicators sampled
# (NCD_BMI_MEANC, 346 KB); a comparison asks for at most this many places.
CANADA = "CAN"
MAX_PLACES = 40
MAX_SEARCH_RESULTS = 100
MAX_LISTED_DIMENSION_VALUES = 200
# WHO answers HTTP 400 ("The node count limit of '100' has been exceeded") to a $filter
# of more than 100 nodes, counting a comparison as 3 (property, value, operator), `and` and
# `or` as 1 each and `in (...)` as 2 plus its items (checked live 2026-11-29: 7 three-term
# groups over 2 places failed, 6 over 12 passed). The peer filter of who_compare_countries
# is kept under this, with room to spare.
MAX_FILTER_NODES = 90
# A default reference year older than this many years gets a note saying so.
OLD_REFERENCE_YEARS = 5

# Dimension types that locate or date a row rather than split it: never offered as a
# breakdown. SpatialDimType values seen on 2026-11-29: COUNTRY, REGION,
# WORLDBANKINCOMEGROUP, GLOBAL.
LOCATION_DIMENSIONS = frozenset(
    {"COUNTRY", "REGION", "WORLDBANKINCOMEGROUP", "GLOBAL", "YEAR", "PUBLISHSTATE"}
)
SEX_DIMENSION = "SEX"
SEX_CODES = {"both": "SEX_BTSX", "male": "SEX_MLE", "female": "SEX_FMLE"}

# WHO regions and World Bank income groups as the data rows use them (read from the
# rows of WHOSIS_000001 and from DIMENSION/REGION and DIMENSION/WORLDBANKINCOMEGROUP
# DimensionValues, 2026-11-29). DIMENSION/REGION also lists 40 GBD and OECD strata that
# no series row uses.
WHO_REGIONS: dict[str, str] = {
    "AFR": "Africa",
    "AMR": "Americas",
    "EMR": "Eastern Mediterranean",
    "EUR": "Europe",
    "SEAR": "South-East Asia",
    "WPR": "Western Pacific",
}
INCOME_GROUPS: dict[str, str] = {
    "WB_HI": "High-income",
    "WB_UMI": "Upper-middle-income",
    "WB_LMI": "Lower-middle-income",
    "WB_LI": "Low-income",
}
GLOBAL_CODE = "GLOBAL"

G7 = ("CAN", "USA", "GBR", "FRA", "DEU", "ITA", "JPN")
# Health comparisons usually add these (the Commonwealth Fund's peer set and the Nordic
# and Swiss health systems); the default when no countries are given.
DEFAULT_PEERS = (*G7, "AUS", "NLD", "NZL", "NOR", "SWE", "CHE")
OECD_MEMBERS = (
    "AUS", "AUT", "BEL", "CAN", "CHL", "COL", "CRI", "CZE", "DNK", "EST",
    "FIN", "FRA", "DEU", "GRC", "HUN", "ISL", "IRL", "ISR", "ITA", "JPN",
    "KOR", "LVA", "LTU", "LUX", "MEX", "NLD", "NZL", "NOR", "POL", "PRT",
    "SVK", "SVN", "ESP", "SWE", "CHE", "TUR", "GBR", "USA",
)  # fmt: skip
GROUP_ALIASES: dict[str, tuple[str, ...]] = {
    "G7": G7,
    "OECD": OECD_MEMBERS,
    "PEERS": DEFAULT_PEERS,
    "DEFAULT": DEFAULT_PEERS,
}

# Names people write that WHO spells another way ("Russian Federation", "Türkiye", "Viet
# Nam", "Republic of Korea"), keyed by the text after normalise() in client.py. Names that
# are a subset of WHO's own words ("Iran", "Netherlands", "United Kingdom") need no entry.
PLACE_ALIASES: dict[str, str] = {
    "us": "USA",
    "u s": "USA",
    "u s a": "USA",
    "united states": "USA",
    "uk": "GBR",
    "u k": "GBR",
    "britain": "GBR",
    "great britain": "GBR",
    "russia": "RUS",
    "turkey": "TUR",
    "vietnam": "VNM",
    "south korea": "KOR",
    "north korea": "PRK",
    "czech republic": "CZE",
    "holland": "NLD",
    "ivory coast": "CIV",
    "cape verde": "CPV",
    "world": "GLOBAL",
    "worldwide": "GLOBAL",
}

# Names that mean more than one WHO place, so they are refused with the candidates listed
# instead of resolved to one: "Korea" is both Koreas, "America" is the United States or the
# WHO region of the Americas (with the alias removed, the word still matched only "United
# States of America" among the countries and would have resolved silently). The candidates
# are ISO3 or region codes; the key is the text after normalise() in client.py.
AMBIGUOUS_PLACES: dict[str, tuple[str, ...]] = {
    "korea": ("KOR", "PRK"),
    "america": ("USA", "AMR"),
}
