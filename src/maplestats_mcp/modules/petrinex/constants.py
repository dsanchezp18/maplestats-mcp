"""Constants for the Petrinex public-data module (every layout fact checked live 2026-11-29).

What the documented API serves, read from the live host and from Petrinex's own guide
(https://www.petrinex.ca/media/2v3lbjm5/t274_public_data_access.pdf) and learning aids:

- One GET per file, no login: `{API_BASE}/{AB|SK}/Vol/{YYYY-MM}/CSV` (conventional
  volumetrics for one production month) and `{API_BASE}/{AB|SK}/Infra/{name}/CSV` (an
  infrastructure report). XML works too; JSON answers 400 and any other jurisdiction (BC, MB)
  answers 400 "Unrecognized jurisdiction.".
- HEAD answers 405 and Range is ignored (always HTTP 200, `Transfer-Encoding: chunked`, no
  Content-Length), so a file's size is only known after it has been read and nothing can be
  read by range: a file is read whole, once, from the start.
- Every body is a zip named download.zip holding one member `<name>.csv.zip`, which holds
  one member `<name>.CSV`: UTF-8 without a BOM, CRLF line endings, a header row, and a
  blank line at the end. Outer and inner members are both deflated (the outer one holds the
  inner zip's bytes, so it saves nothing).
- A missing file answers 404 with a small JSON body `{"Message":"Requested resource
  doesn't exist."}`; a month outside the window, a future month, "2026-9" and "abc" all do.
- robots.txt answers 404 on www.petrinex.gov.ab.ca and www.petrinex.ca (2026-11-29): no
  policy is published for these paths.
"""

from __future__ import annotations

from dataclasses import dataclass

from maplestats_mcp.shared.csv_files import MAX_FILE_BYTES

SOURCE = "petrinex"
PUBLISHER = "Petrinex (for the Government of Alberta)"
HOST = "www.petrinex.gov.ab.ca"
API_BASE = f"https://{HOST}/publicdata/API/Files"
PUBLIC_DATA_URL = "https://www.petrinex.ca/public-data/"
TERMS_URL = "https://www.petrinex.ca/terms"
GUIDE_URL = "https://www.petrinex.ca/media/2v3lbjm5/t274_public_data_access.pdf"
CHECKED_ON = "2026-11-29"

JURISDICTIONS: dict[str, tuple[str, str]] = {
    "AB": ("Alberta", "Alberta"),
    "SK": ("Saskatchewan", "Saskatchewan"),
}

# --- rates, caches, caps (none of the shared caps is raised) --------------------------
# Petrinex publishes no rate limit. Every file is one large download, so one request every
# two seconds (and no burst) is slower than a person clicking the download page.
RATE_LIMIT_PER_SECOND = 0.5
RATE_LIMIT_CAPACITY = 1.0

# Infrastructure files are rebuilt nightly (the learning aids say so); a month's volumetric
# file is rebuilt when a facility's confidentiality or a UWI changes, and monthly after
# AER's reporting deadline. Two hours keeps a rerun cheap and a refresh visible.
FILE_TTL_SECONDS = 2 * 60 * 60
# Which month is the latest changes about once a month.
PROBE_TTL_SECONDS = 3 * 60 * 60

# A file is held whole under the shared file cap (shared/csv_files.MAX_FILE_BYTES, 40 MB,
# used as it stands). Observed 2026-11-29: the biggest file read here is AB's well-to-facility
# link at 14.9 MB zipped (8.1 MB the biggest month of volumes); AB's well infrastructure
# (66.8 MB) is over the cap and is not read (see INFRA_FILES).
FILE_MAX_BYTES = MAX_FILE_BYTES
# Inflated bytes of the CSV one call may read. The biggest read here inflates to 127 MB (AB
# 2022-01 volumetrics, 16:1); 512 MB is far above any honest file and stops a deflate bomb
# (the shared 40 MB cap bounds the zip, not what it inflates to).
MAX_INFLATED_BYTES = 512 * 1024 * 1024
# A call reads at most this many monthly files: each is one download (2 to 3 s for AB) and a
# parse of 0.5 million rows (3 to 10 s, by the host's CPU). Measured 2026-11-29: six AB months
# took 31.8 s on a fresh process with a fast CPU, but on the one-vCPU host five took 53 s of
# the 60 s ceiling (about 10 s of parse a month) and the sixth was refused, so one rule for
# both provinces is three months (about 30 s there), which leaves the ceiling its margin.
MAX_MONTHS = 3
# Seconds one call may spend on files (the shared tool timeout is 120 s; 30 s are left for the
# last parse and the answer, as bcer does). A call projected to pass it is refused with
# InvalidInput, never returned in part: see client._read_volume_months.
SCAN_MAX_SECONDS = 60.0
# Rows between checks of the parse deadline.
DEADLINE_CHECK_ROWS = 8192

ROWS_DEFAULT = 50
ROWS_MAX = 500
GROUPS_DEFAULT = 25
GROUPS_MAX = 200
SEARCH_DEFAULT = 25
SEARCH_MAX = 200
# Bytes of rows one response keeps (shared/limits.DEFAULT_MAX_BYTES is 200,000 for the
# whole result; the rest is for totals, months, notes and provenance).
ROWS_RESPONSE_BYTES = 120_000
# Bytes of (activity, product) totals one response keeps: an unfiltered Alberta month has 242
# of them (about 40 KB), and several months add one per inventory activity and month. Rows
# 120 KB plus totals 40 KB leave about 40 KB of the 200,000 for notes and provenance.
TOTALS_RESPONSE_BYTES = 40_000

# A facility ID is province (2 letters), type (2 letters) and a 7-character identifier,
# 'ABBT0051211', in every one of the 125,326 Alberta and 37,829 Saskatchewan facilities
# checked 2026-11-29. The identifier alone does not name a facility: 1,814 Alberta identifiers
# are shared by two IDs ('0040001' is ABBT0040001 and ABCS0040001). A filter shorter than the
# identifier is refused, and one that matches several IDs is refused with the IDs listed.
FACILITY_ID_MIN_CHARS = 7
FACILITY_ID_LIST_MAX = 10

# --- files ------------------------------------------------------------------------------
# The volumetric file for a month has these 30 columns in every month and both
# jurisdictions checked (AB and SK: 2022-01, 2024-06, 2026-09 and 2026-10, same header).
VOLUME_COLUMNS: tuple[str, ...] = (
    "ProductionMonth",
    "OperatorBAID",
    "OperatorName",
    "ReportingFacilityID",
    "ReportingFacilityProvinceState",
    "ReportingFacilityType",
    "ReportingFacilityIdentifier",
    "ReportingFacilityName",
    "ReportingFacilitySubType",
    "ReportingFacilitySubTypeDesc",
    "ReportingFacilityLocation",
    "FacilityLegalSubdivision",
    "FacilitySection",
    "FacilityTownship",
    "FacilityRange",
    "FacilityMeridian",
    "SubmissionDate",
    "ActivityID",
    "ProductID",
    "FromToID",
    "FromToIDProvinceState",
    "FromToIDType",
    "FromToIDIdentifier",
    "Volume",
    "Energy",
    "Hours",
    "CCICode",
    "ProrationProduct",
    "ProrationFactor",
    "Heat",
)

FACILITY_FILE = "Facility Infrastructure"
WELL_LINK_FILE = "Well to Facility Link"

# Columns the facility and well-link readers use (the files have 43 and 31).
FACILITY_COLUMNS: tuple[str, ...] = (
    "FacilityID",
    "FacilityType",
    "FacilityIdentifier",
    "FacilityName",
    "FacilitySubType",
    "FacilitySubTypeDesc",
    "ExperimentalConfidential",
    "FacilityStartDate",
    "FacilityLocation",
    "FacilityLicenceStatus",
    "FacilityOperationalStatus",
    "FacilityOperationalStatusDate",
    "LicenceType",
    "LicenceNumber",
    "LicenceIssueDate",
    "LicenseeBAID",
    "LicenseeName",
    "OperatorBAID",
    "OperatorName",
    "OperatorStartDate",
)
# Present in AB's file only: AB-specific columns, read when there.
FACILITY_OPTIONAL_COLUMNS: tuple[str, ...] = (
    "OrphanWellFlg",
    "TierAggregateID",
    "TierAggregatePR",
    "MaxApprovedRawGasRate",
    "MaxApprovedSulphurInletRate",
)
WELL_LINK_COLUMNS: tuple[str, ...] = (
    "WellID",
    "WellIdentifier",
    "WellLegalSubdivision",
    "WellSection",
    "WellTownship",
    "WellRange",
    "WellMeridian",
    "WellEventSequence",
    "WellStatusFluid",
    "WellStatusMode",
    "WellStatusType",
    "WellStatusStructure",
    "WellStatusStartDate",
    "LinkedFacilityID",
    "LinkedFacilityType",
    "LinkedFacilityName",
    "LinkedFacilitySubTypeDesc",
    "LinkedStartDate",
    "LinkedFacilityOperatorBAID",
    "LinkedFacilityOperatorName",
)
# AB's file has a well name; SK's header has the column but every row is blank (checked).
WELL_LINK_OPTIONAL_COLUMNS: tuple[str, ...] = ("WellName", "WellLocationException")


@dataclass(frozen=True)
class InfraFile:
    """One infrastructure report of the API (same names for AB and SK)."""

    name: str
    title_en: str
    title_fr: str
    read_by: str | None
    # Jurisdiction -> what was observed (rows, zipped and inflated size) and what is done with it.
    note_en: dict[str, str]
    note_fr: dict[str, str]


# Sizes are the zipped download and the inflated CSV read on 2026-11-29; they change as the
# registers grow and are rebuilt nightly (AB's well link had 235,042 rows at midnight UTC and
# 235,033 that evening).
INFRA_FILES: tuple[InfraFile, ...] = (
    InfraFile(
        "Facility Infrastructure",
        "Facilities: type, subtype, name, legal location, operational and licence status, "
        "licensee and operator",
        "Installations : type, sous-type, nom, emplacement cadastral, statut opérationnel "
        "et de licence, titulaire et exploitant",
        "petrinex_search_facilities",
        {
            "AB": "125,326 rows, 7.8 MB zipped (35.6 MB inflated). Rebuilt nightly.",
            "SK": "37,829 rows, 1.9 MB zipped (10.6 MB inflated). Rebuilt nightly.",
        },
        {
            "AB": "125 326 lignes, 7,8 Mo zippés (35,6 Mo décompressés). Reconstruit chaque nuit.",
            "SK": "37 829 lignes, 1,9 Mo zippés (10,6 Mo décompressés). Reconstruit chaque nuit.",
        },
    ),
    InfraFile(
        "Well to Facility Link",
        "Wells: identifier (UWI), status, and the facility each reports to, with its operator",
        "Puits : identifiant (UWI), statut, et installation à laquelle chacun déclare, avec "
        "son exploitant",
        "petrinex_search_wells",
        {
            "AB": "235,042 rows, 14.9 MB zipped (62.8 MB inflated); one row per well and "
            "linked facility. Rebuilt nightly.",
            "SK": "80,043 rows, 3.8 MB zipped (19.4 MB inflated); one row per well and "
            "linked facility; well names are blank. Rebuilt nightly.",
        },
        {
            "AB": "235 042 lignes, 14,9 Mo zippés (62,8 Mo décompressés) ; une ligne par puits "
            "et installation liée. Reconstruit chaque nuit.",
            "SK": "80 043 lignes, 3,8 Mo zippés (19,4 Mo décompressés) ; une ligne par puits "
            "et installation liée ; les noms de puits sont vides. Reconstruit chaque nuit.",
        },
    ),
    InfraFile(
        "Well Infrastructure",
        "Wells in full: 72 columns (spud and finished-drilling dates, depths, field and "
        "pool, licensee, commingling, status codes)",
        "Puits en détail : 72 colonnes (dates de forage, profondeurs, champ et réservoir, "
        "titulaire, mélange, codes de statut)",
        None,
        {
            "AB": "66.8 MB zipped (296 MB inflated), over this server's 40 MB file cap, so it "
            "is not read and no tool serves its extra fields; download it from the URL.",
            "SK": "13.4 MB zipped (63.5 MB inflated), under the cap but not read, so that AB "
            "and SK wells are described by the same file.",
        },
        {
            "AB": "66,8 Mo zippés (296 Mo décompressés), au-delà de la limite de 40 Mo de ce "
            "serveur : il n'est pas lu et aucun outil ne sert ses champs supplémentaires ; "
            "téléchargez-le à l'adresse indiquée.",
            "SK": "13,4 Mo zippés (63,5 Mo décompressés), sous la limite mais non lu, afin que "
            "les puits de l'AB et de la SK soient décrits par le même fichier.",
        },
    ),
    InfraFile(
        "Well Licence",
        "Well licences: licensee, status, purpose, substance, formations, projected depth",
        "Licences de puits : titulaire, statut, but, substance, formations, profondeur prévue",
        None,
        {
            "AB": "18.3 MB zipped (108 MB inflated). Not read.",
            "SK": "4.6 MB zipped (30 MB inflated). Not read.",
        },
        {
            "AB": "18,3 Mo zippés (108 Mo décompressés). Non lu.",
            "SK": "4,6 Mo zippés (30 Mo décompressés). Non lu.",
        },
    ),
    InfraFile(
        "Facility Licence",
        "Facility licences: licensee, status, location",
        "Licences d'installations : titulaire, statut, emplacement",
        None,
        {
            "AB": "1.2 MB zipped (5.5 MB inflated). Not read: the facility file carries the "
            "same licence fields.",
            "SK": "0.2 MB zipped (1 MB inflated). Not read: the facility file carries the same "
            "licence fields.",
        },
        {
            "AB": "1,2 Mo zippés (5,5 Mo décompressés). Non lu : le fichier des installations "
            "porte les mêmes champs de licence.",
            "SK": "0,2 Mo zippé (1 Mo décompressé). Non lu : le fichier des installations "
            "porte les mêmes champs de licence.",
        },
    ),
    InfraFile(
        "Facility Operator History",
        "Operators of each facility over time (start and end dates)",
        "Exploitants de chaque installation au fil du temps (dates de début et de fin)",
        None,
        {
            "AB": "7.3 MB zipped (49 MB inflated). Not read.",
            "SK": "1.4 MB zipped (11 MB inflated). Not read.",
        },
        {
            "AB": "7,3 Mo zippés (49 Mo décompressés). Non lu.",
            "SK": "1,4 Mo zippés (11 Mo décompressés). Non lu.",
        },
    ),
    InfraFile(
        "Business Associate",
        "Companies: identifier, legal name, corporate status, amalgamations",
        "Entreprises : identifiant, dénomination, statut, fusions",
        None,
        {
            "AB": "0.8 MB zipped (2.8 MB inflated). Not read: it also carries company addresses "
            "and phone numbers, which no tool here serves.",
            "SK": "0.8 MB zipped (2.9 MB inflated). Not read: it also carries company addresses "
            "and phone numbers, which no tool here serves.",
        },
        {
            "AB": "0,8 Mo zippé (2,8 Mo décompressés). Non lu : il contient aussi les adresses "
            "et numéros de téléphone des entreprises, qu'aucun outil ici ne sert.",
            "SK": "0,8 Mo zippé (2,9 Mo décompressés). Non lu : il contient aussi les adresses "
            "et numéros de téléphone des entreprises, qu'aucun outil ici ne sert.",
        },
    ),
)

# --- code tables ------------------------------------------------------------------------
# Units are from Petrinex's AB and SK conventional volumetrics learning aids (the tables of
# "Volumetric Product Codes"); the static code reports (bbreports/PRAProductCodes.csv) give
# names but no units. "e3m3" is the aids' "103m3": thousand cubic metres. Checked on
# 2026-11-29 against Statistics Canada (WDS, the tables' values are in cubic metres, gas with a
# thousands scalar), with the PROD totals of this module:
# - SK gas 2026-07 to 2026-09 (table 25-10-0086-01, gross withdrawals): 282,451, 284,792 and
#   273,490 e3m3 against 283,944.5, 284,468.7 and 273,432.6 thousand m3 (99.5% to 100.1%),
#   which fixes the gas unit as thousand cubic metres.
# - SK oil 2026-06 to 2026-08 (25-10-0063-01, net field production of crude oil): 99.7% to
#   99.8% of it, in m3.
# - AB oil, same months: 99.6% to 99.7% of heavy plus light and medium crude plus in-situ
#   crude bitumen production (mined bitumen is outside the public file); AB condensate 99.5%
#   to 100.05% of StatCan's; AB gas 94.3% to 96.0% of gross withdrawals (the public file's
#   exclusions, see client._SCOPE_EN).
# A code with no unit here has none in the aids (STEAM, blank there) or is newer than them
# (SK's POLYMER, BRINE, ALKWTR, ASP, FLUEGAS, HYDGN, CO2-SP, NAPHTHA, SO2, SURF): its unit
# is None and results say so.
UNIT_GAS = "e3m3"
UNIT_LIQUID = "m3"
UNIT_TONNES = "tonnes"

PRODUCTS: dict[str, tuple[str | None, str]] = {
    "ACGAS": (UNIT_GAS, "Acid gas"),
    "AIR": (UNIT_GAS, "Air"),
    "BRKWTR": (UNIT_LIQUID, "Brackish water"),
    "C1-MX": (UNIT_LIQUID, "Methane mix"),
    "C2-MX": (UNIT_LIQUID, "Ethane mix"),
    "C2-SP": (UNIT_LIQUID, "Ethane spec"),
    "C3-MX": (UNIT_LIQUID, "Propane mix"),
    "C3-SP": (UNIT_LIQUID, "Propane spec"),
    "C4-MX": (UNIT_LIQUID, "Butane mix"),
    "C4-SP": (UNIT_LIQUID, "Butane spec"),
    "C5-MX": (UNIT_LIQUID, "Pentanes mix"),
    "C5-SP": (UNIT_LIQUID, "Pentanes spec"),
    "C6-MX": (UNIT_LIQUID, "Hexane mix"),
    "C6-SP": (UNIT_LIQUID, "Hexane spec"),
    "CO2": (UNIT_GAS, "Carbon dioxide"),
    "CO2-MX": (UNIT_LIQUID, "Carbon dioxide mix"),
    "COND": (UNIT_LIQUID, "Condensate"),
    "DIESEL": (UNIT_LIQUID, "Diesel oil"),
    "ENTGAS": (UNIT_GAS, "Entrained gas"),
    "FSHWTR": (UNIT_LIQUID, "Fresh water"),
    "GAS": (UNIT_GAS, "Gas"),
    "HELIUM": (UNIT_LIQUID, "Helium"),
    "IC4-MX": (UNIT_LIQUID, "Iso-butane mix"),
    "IC4-SP": (UNIT_LIQUID, "Iso-butane spec"),
    "IC5-MX": (UNIT_LIQUID, "Iso-pentane mix"),
    "IC5-SP": (UNIT_LIQUID, "Iso-pentane spec"),
    "LITEMX": (UNIT_LIQUID, "Lite mix"),
    "N2": (UNIT_GAS, "Nitrogen"),
    "NC4-MX": (UNIT_LIQUID, "Normal butane mix"),
    "NC4-SP": (UNIT_LIQUID, "Normal butane spec"),
    "NC5-MX": (UNIT_LIQUID, "Normal pentane mix"),
    "NC5-SP": (UNIT_LIQUID, "Normal pentane spec"),
    "O2": (UNIT_GAS, "Oxygen"),
    "OIL": (UNIT_LIQUID, "Crude oil, crude bitumen"),
    "SAND": (UNIT_LIQUID, "Sand"),
    "SBASE": (UNIT_TONNES, "Sulphur, basepad"),
    "SBLOC": (UNIT_TONNES, "Sulphur, block"),
    "SFORM": (UNIT_TONNES, "Sulphur, formed"),
    "SLATE": (UNIT_TONNES, "Sulphur, slate"),
    "SMOLT": (UNIT_TONNES, "Sulphur, molten"),
    "SOLV": (UNIT_GAS, "Solvent"),
    "SPRILL": (UNIT_TONNES, "Sulphur, prill"),
    "STEAM": (None, "Steam"),
    "SUL": (UNIT_TONNES, "Sulphur"),
    "SYNCRD": (UNIT_LIQUID, "Synthetic crude"),
    "WASTE": (UNIT_LIQUID, "Waste"),
    "WATER": (UNIT_LIQUID, "Water"),
    # Newer codes in SK's static product report with no unit in the learning aids.
    "ALKWTR": (None, "Alkaline water"),
    "ASP": (None, "Alkaline surfactant polymer"),
    "BRINE": (None, "Brine"),
    "CO2-SP": (None, "Carbon dioxide spec"),
    "FLUEGAS": (None, "Flue gas"),
    "HYDGN": (None, "Hydrogen"),
    "NAPHTHA": (None, "Naphtha"),
    "POLYMER": (None, "Polymer"),
    "SO2": (None, "Sulphur dioxide"),
    "SURF": (None, "Surfactant"),
}

# Words a request may name a product by.
PRODUCT_ALIASES: dict[str, str] = {
    "natural gas": "GAS",
    "raw gas": "GAS",
    "crude": "OIL",
    "crude oil": "OIL",
    "bitumen": "OIL",
    "crude bitumen": "OIL",
    "condensate": "COND",
    "sulphur": "SUL",
    "sulfur": "SUL",
    "freshwater": "FSHWTR",
    "fresh water": "FSHWTR",
    "pétrole": "OIL",
    "petrole": "OIL",
    "pétrole brut": "OIL",
    "bitume": "OIL",
    "gaz": "GAS",
    "gaz naturel": "GAS",
    "eau": "WATER",
    "condensat": "COND",
    "soufre": "SUL",
}

# Activity codes (the static activity reports and the learning aids, AB and SK together).
ACTIVITIES: dict[str, str] = {
    "DIFF": "Metering difference",
    "DISP": "Disposition",
    "EMIS": "Emissions",
    "FIRE": "Fire",
    "FLARE": "Flare",
    "FLARWAST": "Flared or wasted",
    "FRAC": "Fractionated yield",
    "FUEL": "Fuel",
    "FURPROC": "Further processing",
    "IMBAL": "Imbalance",
    "INJ": "Well injection",
    "INVADJ": "Inventory adjustment",
    "INVCL": "Closing inventory",
    "INVOP": "Opening inventory",
    "LDINJ": "Load fluid injected",
    "LDINVADJ": "Load fluid inventory adjustment",
    "LDINVCL": "Load fluid closing inventory",
    "LDINVOP": "Load fluid opening inventory",
    "LDREC": "Load fluid recovered",
    "MINED": "Mined",
    "PLTUSE": "Plant use",
    "PROC": "Plant process",
    "PROD": "Production",
    "PURDISP": "Purchase disposition",
    "PURREC": "Purchase receipt",
    "REC": "Receipt",
    "RECYC": "Recycle",
    "ROYALTY": "Royalty",
    "SHR": "Shrinkage",
    "SHUTIN": "Shut-in",
    "SPILL": "Spillage",
    "STINJ": "Storage facility injection",
    "STINVADJ": "Storage facility inventory adjustment",
    "STINVCL": "Storage facility closing inventory",
    "STINVOP": "Storage facility opening inventory",
    "STREC": "Storage facility recovered",
    "THEFT": "Theft",
    "UTIL": "Utility",
    "VENT": "Vented",
}

# Opening and closing inventories are stocks at a point in time: adding two months of them
# counts the same oil twice (this month's opening is last month's closing). They are totalled
# one month at a time and never added across months. INVADJ and its variants are flows.
STOCK_ACTIVITIES = frozenset({"INVOP", "INVCL", "LDINVOP", "LDINVCL", "STINVOP", "STINVCL"})

# Facility types (the static facility-code reports; where AB and SK word one type
# differently the AB wording is used).
FACILITY_TYPES: dict[str, str] = {
    "BT": "Battery",
    "CS": "Compressor station",
    "CT": "Custom treating facility",
    "GP": "Gas plant",
    "GS": "Gas gathering system",
    "GT": "Geothermal facility",
    "IF": "Injection or disposal facility",
    "MS": "Metering station",
    "OS": "Oil sands processing plant",
    "PL": "Pipeline",
    "RF": "Refinery",
    "SA": "Oil satellite",
    "TM": "Tank terminal",
    "WP": "Waste plant",
    "WS": "Water source",
    "WT": "Fresh or formation water source",
}

# The mask the public files print where a value would identify a confidential well or a
# security-blanket facility (the learning aids' "***" rules).
MASK = "***"
