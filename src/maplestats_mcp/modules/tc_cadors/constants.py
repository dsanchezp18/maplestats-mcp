"""Constants for Transport Canada's CADORS open files.

Confirmed live 2026-11-28 (HEAD and full reads of every file):
- https://opendatatc.tc.canada.ca/CADORS_<name>.csv, Azure blob storage, `Accept-Ranges:
  bytes`, an ETag and a Last-Modified (12:54 UTC that day; the open.canada.ca record
  says daily). No robots.txt on the host (404). UTF-8, no byte-order mark, LF line ends;
  three aircraft rows hold CRLF inside a quoted owner field.
- Occurrence_Information: 99,062,034 bytes, 409,153 rows, one per CADORS number (no
  duplicate), dates 1964-06-09 to 2026-11-12 (four rows before 1992), in no date order:
  every year is spread through the file, so no part of it holds "the newest".
- Aircraft_Information: 91,603,984 bytes, 333,360 rows, 297,000 occurrences (112,153
  occurrences have no aircraft row); Aircraft_Event_Information: 31,020,376 bytes,
  434,614 rows; Occurrence_Event_Information: 13,190,771 bytes, 197,596 rows;
  Occurrence_Category: 33,630,624 bytes, 564,715 rows. Every CADORS number in them is in
  the occurrence file, and every aircraft event's aircraft number is in the aircraft file.
- Times are "HHMM Z" (UTC) or blank; "Day" clusters at 13-21 Z, which confirms UTC.
  Numbers are decimals ("0E-18" is zero, "1979.000000000000000000").
- No file has a narrative or summary column. The record's five *_METADATA.TXT links
  answer 404.
Confirmed live 2026-11-29: the five Last-Modified times of one build lie within a minute
(12:53:51 to 12:54:45), an open-ended `Range: bytes=N-` is answered 206 with a
Content-Range, and `If-Match` with the file's ETag is answered 206, with any other value
412 (x-ms-error-code ConditionNotMet). The files are replaced daily with a new ETag.
"""

from __future__ import annotations

from dataclasses import dataclass

BASE_URL = "https://opendatatc.tc.canada.ca/"
RECORD_URL = "https://open.canada.ca/data/en/dataset/a348c1d1-2392-4595-b5e2-c6a244a7e87f"

SOURCE = "tc-cadors"
RATE_LIMIT_PER_SECOND = 4.0
RATE_LIMIT_CAPACITY = 4.0

# The local store (store.py) is checked against the host with one HEAD per file at most
# this often. The files are rewritten once a day, every one with a new ETag even when its
# content is unchanged, so a store is a daily build and an hour is a fine grain.
RECHECK_SECONDS = 60 * 60
# The five files of one daily build carry Last-Modified times within a minute of each
# other (live 2026-11-29: 12:53:51 to 12:54:45). Files further apart than this are not one
# build, and a call never joins them.
VINTAGE_WINDOW_SECONDS = 60 * 60
# Checks of the remote state a call repeats when a file is replaced under it (a 412 to
# its If-Match, or a rebuild that straddles the call) before it gives up.
MAX_ROUNDS = 3
# Dropped connections one file's download resumes from in one call, and the pause
# before each resume.
MAX_RESUMES = 5
RESUME_WAIT_SECONDS = 2.0
HEAD_TIMEOUT_SECONDS = 15.0
READ_TIMEOUT_SECONDS = 30.0
# Bytes read from the socket before each write to disk and each look at the clock.
STREAM_CHUNK_BYTES = 1024 * 1024
# Seconds one call may spend loading files, kept 30 s under the tool timeout (as the
# StatCan Delta scan is): what is left covers the conversion of the file in hand, which
# cannot be interrupted, and the query. A load that runs out keeps the bytes it has and
# the next call resumes from the last one, while the file's ETag is unchanged.
LOAD_MAX_SECONDS = 75.0
LOAD_TIMEOUT_MARGIN_SECONDS = 30.0

# On-disk caps, sized as on_fir's are (MAX_ZIP_BYTES 80 MB for a largest year of 11.4 MB,
# MAX_CSV_BYTES 1 GB for 170 MB: five to seven times the largest file). The largest CADORS
# file is the occurrence file at 99 MB (live 2026-11-29), so FILE_MAX_BYTES is about five
# times that: growth has room (the file gained about 6% in a year), and a link that serves
# something else is cut off at half a gigabyte, long before it fills a disk. It is
# checked against the declared size and again while the file is written. STORE_MAX_BYTES
# is the most the converted files of the folder may hold, the least recently used going
# first: one build is 20 MB of Parquet (6.0 + 8.4 + 2.7 + 0.8 + 2.4 MB, measured the same
# day), so the cap leaves room for many superseded builds still inside their grace.
FILE_MAX_BYTES = 512 * 1024 * 1024
STORE_MAX_BYTES = 512 * 1024 * 1024
# A superseded Parquet file is removed only once it has been unused this long, so a query
# that opened it just before a new build finished never loses it.
PRUNE_GRACE_SECONDS = 10 * 60
# A paused download is kept while its ETag is the host's current one, however long it
# has stood idle; a part for another ETag, or for a file no call has asked about, goes
# after this long (the host rebuilds daily, so a day and a half is past any resume).
PART_GRACE_SECONDS = 36 * 60 * 60
# After a check that could not reach the host, calls within this time answer from the
# build on disk without asking again.
FAILED_CHECK_SECONDS = 5 * 60
# Files the host holds from two builds are joined, with both dates stated, once the newest
# of them is this old: a rewrite takes about a minute, so by then the older file is one the
# host failed to replace, not one it is about to.
SETTLE_SECONDS = 3 * 60 * 60
# Scans (queries) that may run together; a conversion runs alone, so DuckDB's memory limit,
# which is per connection, bounds the total.
MAX_CONCURRENT_SCANS = 2

LIMIT_DEFAULT = 25
LIMIT_MAX = 100
# Deepest row a search reaches (page * limit): a search keeps one answer small.
SEARCH_WINDOW_MAX = 2000
GROUPS_DEFAULT = 100
GROUPS_MAX = 500
MATCHED_VALUES_SHOWN = 10

# Transport Canada's own words, https://tc.canada.ca/en/aviation/civil-aviation-online-
# services-applications and its French page, read 2026-11-28.
CAVEAT_EN = (
    "Transport Canada: 'Reports contain preliminary, unsubstantiated information that is "
    "subject to change.'"
)
CAVEAT_FR = (
    "Transports Canada : « Les rapports contiennent des informations préliminaires, non "
    "corroborées et susceptibles d'être modifiées. »"
)


@dataclass(frozen=True)
class CadorsFile:
    key: str
    url: str
    columns: tuple[str, ...]  # lower-cased; the header mixes cases ("Injuries")


OCCURRENCE = CadorsFile(
    "occurrence",
    BASE_URL + "CADORS_Occurrence_Information.csv",
    (
        "cadorsnumber",
        "occurrencetypedescriptione",
        "occurrencetypedescriptionf",
        "occurrencedate",
        "occurrencetime",
        "dayornight",
        "fatalities",
        "injuries",
        "aerodromeid",
        "aerodromelocation",
        "occurrencelocation",
        "subdivision_enm",
        "subdivision_fnm",
        "tc_region_enm",
        "tc_region_fnm",
        "country_enm",
        "country_fnm",
        "worldareanamee",
        "worldareanamef",
        "aornumber",
        "occurrence_class_type_elbl",
        "occurrence_class_type_flbl",
        "tsboccurrencenumber",
    ),
)
AIRCRAFT = CadorsFile(
    "aircraft",
    BASE_URL + "CADORS_Aircraft_Information.csv",
    (
        "cadorsnumber",
        "aircraftnumber",
        "aircraftregistration",
        "foreignaircraftregistration",
        "flightnumber",
        "flight_rule_enm",
        "flight_rule_fnm",
        "categorydescriptione",
        "categorydescriptionf",
        "country_enm",
        "country_fnm",
        "aircraft_make_name_nm",
        "aircraft_model_name_nm",
        "aircraftyearbuilt",
        "homebuiltaircraft",
        "engine_manufacturer_name_nm",
        "engine_model_name_nm",
        "enginetypedescriptione",
        "enginetypedescriptionf",
        "geartypedescriptione",
        "geartypedescriptionf",
        "phasenamee",
        "phasenamef",
        "damagedescriptione",
        "damagedescriptionf",
        "operator",
        "operatortypedescriptione",
        "operatortypedescriptionf",
        "operation_sector_elbl",
        "operation_sector_flbl",
        "owner",
    ),
)
AIRCRAFT_EVENT = CadorsFile(
    "aircraft_event",
    BASE_URL + "CADORS_Aircraft_Event_Information.csv",
    ("cadorsnumber", "aircraftnumber", "event_seq_num", "event_name_enm", "event_name_fnm"),
)
OCCURRENCE_EVENT = CadorsFile(
    "occurrence_event",
    BASE_URL + "CADORS_Occurrence_Event_Information.csv",
    ("cadorsnumber", "event_name_enm", "event_name_fnm"),
)
CATEGORY = CadorsFile(
    "category",
    BASE_URL + "CADORS_Occurrence_Category.csv",
    ("cadorsnumber", "occurrence_category_etxt", "occurrence_category_ftxt"),
)

ALL_FILES = (OCCURRENCE, AIRCRAFT, AIRCRAFT_EVENT, OCCURRENCE_EVENT, CATEGORY)

# Postal abbreviations for the `province` filter; the file writes the names in full.
PROVINCE_CODES = {
    "AB": "Alberta",
    "BC": "British Columbia",
    "MB": "Manitoba",
    "NB": "New Brunswick",
    "NL": "Newfoundland and Labrador",
    "NS": "Nova Scotia",
    "NT": "Northwest Territories",
    "NU": "Nunavut",
    "ON": "Ontario",
    "PE": "Prince Edward Island",
    "QC": "Quebec",
    "SK": "Saskatchewan",
    "YT": "Yukon",
}
