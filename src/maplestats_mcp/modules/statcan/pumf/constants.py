"""Constants for StatCan PUMF discovery and codebooks.

Confirmed live 2026-09-24 on seven PUMFs (LFS 71M0001X, Census 98M0001X,
CCHS 82M0013X, SHS 62M0004X, GSS 45-25-0001, EICS 89M0025X, CSWC
14-25-0001): each catalogue page links one or more /n1/pub/ pages whose
.zip links are free, unauthenticated downloads (30 to 534 MB). Codebooks
ship inside the zips as an LFS-style CSV, Stata .dct/.do files, SPSS
_vare/_vale (_varf/_valf in French) files, or, for SHS and CSWC, SAS
label files only. All text files sampled are CP1252.
"""

BASE_URL = "https://www150.statcan.gc.ca"
CATALOGUE_URL = BASE_URL + "/n1/{lang}/catalogue/{number}"
ALLOWED_HOST = "www150.statcan.gc.ca"

RATE_LIMIT_SOURCE = "statcan-pumf"
RATE_LIMIT_PER_SECOND = 2.0
RATE_LIMIT_CAPACITY = 4.0

CACHE_TTL_SECONDS = 24 * 60 * 60
MAX_PUB_PAGES = 6
# 25 since 2026-11-08 (was 50): each variable carries its value labels; pass
# `query` to find variables, or a larger `limit`.
VARIABLES_DEFAULT = 25
VARIABLES_MAX = 500
VALUES_PER_VARIABLE = 60
TABLE_ROWS_MAX = 500

# LFS variables stored as whole numbers with implied decimals (LFS PUMF User Guide 2025,
# s. 4: 435 in ATOTHRS is 43.5 hours, 2345 in HRLYEARN is $23.45). The codebook's notes
# are not used: they mark YAWAY, a category, and leave out HRLYEARN. Checked 2026-12-25
# against table 14-10-0063's average hourly wage: equal to the cent in March 2006, 2010
# and 2017 and in October 2026.
LFS_URL_MARKER = "/71m0001x/"
LFS_IMPLIED_DECIMALS = {
    "UHRSMAIN": 1,
    "AHRSMAIN": 1,
    "UTOTHRS": 1,
    "ATOTHRS": 1,
    "HRSAWAY": 1,
    "PAIDOT": 1,
    "UNPAIDOT": 1,
    "XTRAHRS": 1,
    "HRLYEARN": 2,
}

# The monthly Labour Force Survey ZIPs; only recent months are published this way.
LFS_ZIP_URL = f"https://{ALLOWED_HOST}/n1/pub/71m0001x/2021001/{{month}}-CSV.zip"

# Used when StatCan's product pages are behind its bot check, so statcan_pumf_list_files
# cannot read them (#562). Each link was opened on 2026-12-31 (its ZIP directory read by
# range request) and is checked again before it is returned. The Canadian Income Survey
# 2023 PUMF was not found; only the 2021 Census individuals file is listed for the Census.
_PUB = f"https://{ALLOWED_HOST}/n1"
REGISTRY_CHECKED = "2026-12-31"
VERIFIED_LINKS: dict[str, tuple[tuple[str, str], ...]] = {
    "72M0003X": (
        ("Canadian Income Survey PUMF, 2022", f"{_PUB}/pub/72m0003x/2024001/2022.zip"),
        ("Canadian Income Survey PUMF, 2021", f"{_PUB}/pub/72m0003x/2024001/2021.zip"),
        ("Canadian Income Survey PUMF, 2020", f"{_PUB}/pub/72m0003x/2023002/2020.zip"),
        ("Canadian Income Survey PUMF, 2019", f"{_PUB}/en/pub/72m0003x/2021001/2019.zip"),
        ("Canadian Income Survey PUMF, 2018", f"{_PUB}/en/pub/72m0003x/2021001/2018-eng.zip"),
        ("Canadian Income Survey PUMF, 2017", f"{_PUB}/en/pub/72m0003x/2019001/2017-eng.zip"),
    ),
    "98M0001X": (
        (
            "2021 Census PUMF, individuals file",
            f"{_PUB}/pub/98m0001x/2023001/cen21_ind_98m0001x_part_rec21.zip",
        ),
    ),
}
# Words (matched against the search query) that bring a registry entry into
# statcan_pumf_search when StatCan's own search is blocked.
REGISTRY_TOPICS: dict[str, tuple[str, str, str]] = {
    "72M0003X": (
        "Canadian Income Survey PUMF",
        "Enquête canadienne sur le revenu, FMGD",
        r"72m0003x|\bcis\b|\becr\b|income|wage|earning|poverty|revenu|salaire|pauvret",
    ),
    "98M0001X": (
        "Census of Population PUMF, individuals file, 2021",
        "Recensement de la population, FMGD des particuliers, 2021",
        r"98m0001x|census|recensement",
    ),
}
