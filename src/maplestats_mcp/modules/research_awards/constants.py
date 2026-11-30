"""Constants for the research-council award files, confirmed live 2026-11-28.

Where the files are
- The list of files comes from three open.canada.ca records (CKAN package_show),
  because the councils' file names follow no rule: NSERC has
  NSERC_FY2025_Expenditures.csv, nserc_grt_fyr2019_award.csv and
  NSERC_FY2025Co-APP.csv; SSHRC has SSHRC_FYR1998_AWARD.csv,
  "Open Data_FY 2015-16_Expenditures_Revised_p.csv" and
  SSHRC_FY_2019_Expenditures.csv.xls.csv.
- NSERC: www.nserc-crsng.gc.ca/opendata/, fiscal years 1991 to 2025, three CSV
  files a year (awards, co-applicants, partners). Award files run from 9.5 MB to
  56.6 MB (FY2014 to FY2025 are over the 40 MB file cap) because each row carries
  the application summary. FY2008 to FY2013, read live 2026-11-30 (one-byte range
  requests): 32.4, 32.1, 34.1, 36.4, 38.2 and 38.9 MB, under the cap; their
  co-applicant and partner files are 0.5 to 0.7 MB. The server sends about 330 KB/s per connection, no
  compression, and honours Range (206 with Content-Range).
- SSHRC: the portal lists www.sshrc-crsh.gc.ca, which answers 302 to
  sshrc-crsh.canada.ca; that host answers GET (200, or 206 for a Range) but 404
  to HEAD. Fiscal years 1998 to 2024, three CSV files a year, 1.7 to 6.9 MB.
- CIHR: one XLSX workbook per fiscal year on open.canada.ca (302 to a signed
  Azure blob URL), 2000-01 to 2025-26, 3 to 12.6 MB, five sheets (awards, research
  team, research categories, partners, institutions), plus an in-year quarterly
  workbook (2026-27 Q2) whose AmountPaidFY column is empty.

What a row is (all three): one payment line for one fiscal year. A multi-year
award has one row in each year's file it was paid in (NSERC 305407-2017 is in
the FY2025 file with competition year 2017; the 2019 file's `installment`
column reads "inst:3 - 5"). The amount is what was paid in that fiscal year,
never the award's total; only CIHR also publishes totals (paid to date and
awarded), kept as separate fields. An award can have two rows in one year (a
grant that moved institution: SSHRC 430-2024-00843, CIHR 183669_1).

Keys: NSERC ApplicationID (stable across years; also the key of its co-applicant
and partner files). SSHRC `cle` links a year's three files; it is NOT stable
across years (2,966 of 6,248 file numbers shared by FY2023 and FY2024 kept their
cle), so the award id is File_Number where published (FY2020 on) and cle before.
CIHR FundingReferenceNumber (stable; FundingCode is being retired).

Encodings and headers vary by year: UTF-8 with BOM, UTF-8 without, or
Windows-1252; `ProgramNaneEN`, `FiscalYear-Exercice-financier`, `Clé`,
` AwardAmount ` holding " $302,000.00 ". layouts.py matches columns on folded names.

robots.txt: NSERC and CIHR disallow nothing under the paths used. SSHRC's file
disallows nothing under /opendata/ for `*` and the whole site for a list of
named AI crawlers (ClaudeBot, GPTBot, ...); this module identifies itself with
the shared client's own user agent. open.canada.ca disallows neither /data/api/
nor dataset downloads. All three records: Open Government Licence - Canada.
"""

from __future__ import annotations

from typing import Final, Literal

Council = Literal["nserc", "sshrc", "cihr"]
COUNCILS: Final[tuple[Council, ...]] = ("nserc", "sshrc", "cihr")

CKAN_PACKAGE_SHOW: Final = "https://open.canada.ca/data/api/3/action/package_show"
DATASET_IDS: Final[dict[str, str]] = {
    "nserc": "c1b0f627-8c29-427c-ab73-33968ad9176e",
    "sshrc": "b4e2b302-9bc6-4b33-b880-6496f8cef0f1",
    "cihr": "49edb1d7-5cb4-4fa7-897c-515d1aad5da3",
}
DATASET_PAGE: Final = "https://open.canada.ca/data/{lang}/dataset/{id}"
PORTAL_PAGE: Final = "https://open.canada.ca/data/{lang}/dataset"

COUNCIL_NAMES: Final[dict[str, tuple[str, str]]] = {
    "nserc": (
        "Natural Sciences and Engineering Research Council of Canada (NSERC)",
        "Conseil de recherches en sciences naturelles et en génie du Canada (CRSNG)",
    ),
    "sshrc": (
        "Social Sciences and Humanities Research Council (SSHRC)",
        "Conseil de recherches en sciences humaines (CRSH)",
    ),
    "cihr": (
        "Canadian Institutes of Health Research (CIHR)",
        "Instituts de recherche en santé du Canada (IRSC)",
    ),
}
COUNCIL_SHORT: Final[dict[str, tuple[str, str]]] = {
    "nserc": ("NSERC", "CRSNG"),
    "sshrc": ("SSHRC", "CRSH"),
    "cihr": ("CIHR", "IRSC"),
}
# The field each council's `research_area` is taken from (named in every row).
AREA_FIELD: Final[dict[str, str]] = {
    "nserc": "ResearchSubjectGroup",
    "sshrc": "Main discipline",
    "cihr": "PrimaryInstitute",
}

NSERC_HOST: Final = "www.nserc-crsng.gc.ca"
SSHRC_HOST: Final = "sshrc-crsh.canada.ca"
# The portal still lists SSHRC files on the host that now only redirects.
SSHRC_OLD_HOST: Final = "www.sshrc-crsh.gc.ca"
CSV_HOSTS: Final = frozenset({NSERC_HOST, SSHRC_HOST})
XLSX_HOSTS: Final = frozenset({"open.canada.ca", "opencanada.blob.core.windows.net"})

CATALOGUE_LIMITER: Final = "research-awards-catalogue"
# One bucket per host (store.py appends the host): a file is read one request at a time.
FILES_LIMITER: Final = "research-awards-files"
FILES_PER_SECOND: Final = 1.0
FILES_BURST: Final = 2.0

# How a large CSV is read (store.py): one request at a time per host, never several at
# once. Parallel ranges read the 56.6 MB NSERC FY2025 file in 45 s (4 at a time,
# 2026-11-28), but the NSERC host then stopped accepting connections from the test
# machine for some minutes, and SSHRC's did the same, so the reader makes one request at a
# time and the time it takes is the price: at the 330 KB/s per connection measured on
# 2026-11-28 and 29 (up to 465 KB/s in one run) that file takes about 170 s, past one call's
# budget (LOAD_MAX_SECONDS): three calls of 75 s from a cold folder, two such years five.
# A call that runs out of time keeps the bytes it wrote to disk and the next call resumes
# from the last one. Each request asks for one CHUNK_BYTES window, far under the 40 MB
# file cap, and writes it to disk as it arrives; nothing is held whole in memory.
CHUNK_BYTES = 2 * 1024 * 1024
# The speed the messages and the count of calls still needed are reckoned at.
TYPICAL_BYTES_PER_SECOND: Final = 330_000
# A dropped connection, a short answer, a 429 or a 5xx asks again from the last byte
# written (Range bytes=N-, If-Match with the file's ETag; If-Unmodified-Since with its
# Last-Modified when it has no strong ETag). Only attempts that gained nothing count, so a
# link that drops every few MB still finishes within the call's time; after this many in a
# row the read fails and says so. Both hosts answer 206 to the right ETag and 412 to a
# wrong one (checked live 2026-11-29).
MAX_RESUMES: Final = 5
RESUME_PAUSE_SECONDS = 2.0
# A file found replaced while it is read (a 412, a size or validator that differs) is
# read again from byte 0 under its new validator, this many times at most in one call.
MAX_ROUNDS: Final = 3
CONNECT_TIMEOUT_SECONDS: Final = 15.0
READ_TIMEOUT_SECONDS: Final = 30.0
# One window of a host at a time, across tool calls and files: a call waits for its turn
# at most this long (and never past its own deadline) before it says the host is busy.
# The turn is taken per window, so calls and files alternate while requests stay one at
# a time.
HOST_WAIT_SECONDS = 30.0
# How often a wait for the operating-system lock of a host or a file (store.py: shared with
# the other server processes using the folder) looks at it again.
LOCK_POLL_SECONDS: Final = 0.1

# Seconds one call may spend reading files, kept 30 s under the tool timeout (as tc_cadors
# and the StatCan Delta scan are): what is left covers parsing the file in hand, which
# cannot be interrupted, and the answer. One deadline is set when the call starts and
# every wait and request below it is bounded by what is left of it.
LOAD_MAX_SECONDS = 75.0
LOAD_MARGIN_SECONDS: Final = 30.0
# Parsing a file (and the answer after it) ends this long before the tool timeout.
PARSE_MARGIN_SECONDS: Final = 3.0

# The local store (store.py): complete files and the `.part` files of downloads in
# progress, named by the file's URL and its ETag and Last-Modified, so bytes of two
# versions never mix. Sized as on_fir's and tc_cadors' caps are (five to seven times the
# largest file). The largest file is NSERC FY2025 at 56.6 MB (live 2026-11-29: 56,565,312
# bytes; FY2024 56,525,716), so FILE_MAX_BYTES is about 5.7 times that, checked against
# the declared size and again while the file is written (a link that serves something else
# is cut off long before it fills a disk). STORE_MAX_BYTES is the most the folder may
# hold, the least recently used files going first: nine of the largest years. Nothing here
# uses the shared 96 MB download cache.
FILE_MAX_BYTES: Final = 320 * 1024 * 1024
STORE_MAX_BYTES: Final = 512 * 1024 * 1024
# A download that nobody continued for this long is removed (the file has likely been
# replaced by then); a complete file is checked against the host with one one-byte
# request at most this often.
PART_IDLE_SECONDS: Final = 6 * 3600
RECHECK_SECONDS: Final = 3600

# Records are cut from the bytes on disk in blocks (records.RecordSplitter). A record is at
# most this long: the longest real summary is a few KB, and a stray double quote that
# opens a field the file never closes would otherwise make the rest of the file one record.
PARSE_BLOCK_BYTES: Final = 1024 * 1024
RECORD_MAX_BYTES: Final = 256 * 1024

CATALOGUE_TTL: Final = 6 * 3600
FILE_TTL: Final = 12 * 3600
XLSX_BYTES_TTL: Final = 2 * 3600

# What one call may read. At most MAX_FILES_PER_CALL council-year award files, and at most
# MAX_TEAM_FILES_PER_CALL co-applicant and partner files (include_team reads two for each
# NSERC or SSHRC year). Files read stay on disk, so a call over more finishes over repeated
# calls; the limits keep what one call holds in memory bounded. What a parsed file takes is
# what the response cache counts for it (shared/cache.approx_size), measured in the live
# smoke test of 2026-11-29: NSERC FY2025 78.6 MB from its 56.6 MB file (22,100 rows), SSHRC
# FY2024 34.5 MB from 6.9 MB (11,906 rows), CIHR 2025-26 36.6 MB from 12 MB (8,532 rows).
# PARSED_PER_FILE_BYTE is that ratio for each council (rounded up), and a call may take on
# MAX_PARSED_BYTES_PER_CALL of them, reckoned from the size each file declares: the three
# councils' latest years together (150 MB), or two of the largest NSERC years alone (158 MB),
# but not three. The cache's own budget (MAPLE_CACHE_MAX_MB, 128 by default) keeps the
# newest of them. The councils are read side by side (they are different hosts) and each
# council's years in turn.
MAX_FILES_PER_CALL: Final = 6
MAX_TEAM_FILES_PER_CALL: Final = 6
PARSED_PER_FILE_BYTE: Final[dict[str, float]] = {"nserc": 1.4, "sshrc": 5.0, "cihr": 3.0}
MAX_PARSED_BYTES_PER_CALL: Final = 160 * 1024 * 1024
# A CIHR workbook the portal gives no size for is reckoned at the largest seen.
CIHR_SIZE_DEFAULT: Final = 13_000_000

SEARCH_LIMIT_DEFAULT: Final = 20
SEARCH_LIMIT_MAX: Final = 100
SUMMARY_ROWS_MAX: Final = 10
GROUPS_DEFAULT: Final = 25
GROUPS_MAX: Final = 200

# (code, English, French, other spellings seen in the files)
PROVINCES: Final[tuple[tuple[str, str, str, tuple[str, ...]], ...]] = (
    ("NL", "Newfoundland and Labrador", "Terre-Neuve-et-Labrador", ("Newfoundland", "NF")),
    ("PE", "Prince Edward Island", "Île-du-Prince-Édouard", ("PEI",)),
    ("NS", "Nova Scotia", "Nouvelle-Écosse", ()),
    ("NB", "New Brunswick", "Nouveau-Brunswick", ()),
    ("QC", "Quebec", "Québec", ("PQ",)),
    ("ON", "Ontario", "Ontario", ()),
    ("MB", "Manitoba", "Manitoba", ()),
    ("SK", "Saskatchewan", "Saskatchewan", ()),
    ("AB", "Alberta", "Alberta", ()),
    ("BC", "British Columbia", "Colombie-Britannique", ()),
    ("YT", "Yukon", "Yukon", ("YK", "Yukon Territory")),
    ("NT", "Northwest Territories", "Territoires du Nord-Ouest", ("NWT",)),
    ("NU", "Nunavut", "Nunavut", ()),
)
