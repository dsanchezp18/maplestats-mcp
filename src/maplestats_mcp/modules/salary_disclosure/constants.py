"""Constants for provincial public-sector salary disclosures, confirmed live 2026-12-11.

One entry per jurisdiction in JURISDICTIONS, the way modules/ckan keeps one
entry per portal. Each names how its rows are reached (`backend`):

- "catalogue_files" (BC): one CSV per year listed in a CKAN package, read and
  kept parsed in process.
- "single_file" (Alberta): one CSV holding every year, found through a CKAN
  package, read and split by year in process.
- "search_api" (Ontario): the search service behind ontario.ca's own table,
  queried for rows and for server-side counts, sums and medians; see
  ontario.py. Ontario's yearly CSVs are 25 to 49 MB from 2020 on, over
  FILE_MAX_BYTES, which stays as it is.

The other provinces publish their lists as PDF only (Manitoba, Saskatchewan,
Nova Scotia, New Brunswick, Newfoundland and Labrador; surveyed 2026-12-11);
P.E.I. and Quebec publish no list of the public service.

British Columbia ("bc"), read live 2026-12-11 with package_show on the BC Data
Catalogue (the `bc` portal of modules/ckan) and by downloading all 20 files:

- Dataset `crf-detailed-schedules-of-payments-employees-with-a-gross-salary-
  of-75-000-or-more` (id e8a3fc19-6016-4c90-a5c0-eb35233d708e), published by
  Financial Reporting and Advisory Services (Office of the Comptroller
  General) from the Public Accounts' "Other Employees" schedule of the
  Consolidated Revenue Fund. Open Government Licence - British Columbia.
- One CSV resource per fiscal year, FYE2007 to FYE2026. The fiscal year is
  only in the resource name ("FYE 2026 Employees with ...", "FYE 2024 -
  Employees with ..."); the file names follow two patterns
  (fye26-other-employees.csv, fye-2016-employees-with-a-gross-salary-of-
  75000-or-more.csv), so the year is read from the name and checked against
  the file's own title line where it has one. FYE N runs April 1, N-1 to
  March 31, N.
- Files are 0.13 to 1.8 MB (FYE2014's ~200 stray empty columns make it the
  largest), 11 MB in all, served by catalogue.data.gov.bc.ca itself (no
  redirect) as text/csv or with no content type.
- The parsed rows, 201,486 in all, match the reference R parser
  (payroll-explorer's prep_data.R) year by year; see parsers.py for the
  layout quirks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from maplestats_mcp.modules.ckan.constants import PORTALS
from maplestats_mcp.shared.licences import OGL_ALBERTA, OGL_BC, ON_PSSD_TERMS

JurisdictionKey = Literal["bc", "ab", "on"]
Backend = Literal["catalogue_files", "single_file", "search_api"]
YearBasis = Literal["fiscal_april_march", "calendar"]

SEARCH_LIMIT_DEFAULT: Final = 25
SEARCH_LIMIT_MAX: Final = 100
# salary_summarize's salary bands (group_by salary_band), in dollars.
BAND_WIDTH_DEFAULT: Final = 10_000
BAND_WIDTH_MIN: Final = 1_000
BAND_WIDTH_MAX: Final = 100_000
# A file over this is not a salary schedule (the largest is 1.8 MB).
FILE_MAX_BYTES: Final = 20 * 1024 * 1024
FILE_TIMEOUT_SECONDS: Final = 60.0
# The files change once a year, after the Public Accounts. Parsed years are keyed
# by resource id and last_modified, so a re-published file is read again as soon
# as the catalogue entry (refreshed every CATALOGUE_TTL) says it changed.
CATALOGUE_TTL: Final = 6 * 3600
YEAR_TTL: Final = 24 * 3600
# Years downloaded at once on a cold cache; each download still waits for the
# portal's file bucket (one a second, shared with ckan_read_resource).
LOAD_CONCURRENCY: Final = 4
# Ontario's search service (Elasticsearch behind ontario.ca's own table) pages hits
# from+size up to its index.max_result_window, 10,000 (it refuses a deeper page).
SEARCH_WINDOW_MAX: Final = 10_000
# ontario.ca's robots.txt asks for one request a second.
ONTARIO_RATE_PER_SECOND: Final = 1.0
ONTARIO_TIMEOUT_SECONDS: Final = 60.0


@dataclass(frozen=True)
class Jurisdiction:
    key: str
    name_en: str
    name_fr: str
    publisher_en: str
    publisher_fr: str
    portal: str  # key in modules/ckan/constants.PORTALS
    dataset_id: str
    dataset_name: str
    title_en: str
    title_fr: str
    threshold: int
    licence: str
    parser: str  # key in parsers.PARSERS
    # Allowed hosts for the files (and any redirect), exact names.
    file_hosts: tuple[str, ...]
    freshness_en: str
    freshness_fr: str
    # First fiscal year whose file has position titles (None: every year has them).
    titles_from: int | None = None
    backend: Backend = "catalogue_files"
    year_basis: YearBasis = "fiscal_april_march"
    has_names: bool = True
    # Threshold by year where it changes (Alberta indexes it); `threshold` is the latest.
    thresholds: tuple[tuple[int, int], ...] = ()
    # The page to cite when it is not the portal's dataset page (Ontario).
    page_url: str | None = None
    # Ontario only: the index of yearly files, and the search indexes' name pattern.
    files_index_url: str | None = None
    search_index: str | None = None
    # Group labels the row's `sector` takes (Ontario's sectors), for group_by="sector".
    sectors: tuple[tuple[str, str], ...] = ()

    @property
    def base_url(self) -> str:
        return PORTALS[self.portal].base_url

    @property
    def dataset_url(self) -> str:
        if self.page_url:
            return self.page_url
        return PORTALS[self.portal].dataset_url.format(id=self.dataset_name, lang="en")

    def threshold_for(self, year: int) -> int | None:
        """The listing threshold of `year`, None where the publisher does not state it."""
        if not self.thresholds:
            return self.threshold
        return dict(self.thresholds).get(year)


BC = Jurisdiction(
    key="bc",
    name_en="British Columbia",
    name_fr="Colombie-Britannique",
    publisher_en=(
        "Government of British Columbia, Office of the Comptroller General "
        "(Financial Reporting and Advisory Services), Public Accounts"
    ),
    publisher_fr=(
        "Gouvernement de la Colombie-Britannique, Bureau du contrôleur général "
        "(Financial Reporting and Advisory Services), comptes publics"
    ),
    portal="bc",
    dataset_id="e8a3fc19-6016-4c90-a5c0-eb35233d708e",
    dataset_name="crf-detailed-schedules-of-payments-employees-with-a-gross-salary-of-75-000-or-more",
    title_en=(
        "CRF Detailed Schedules of Payments - Employees with a gross salary of $75,000 or more"
    ),
    title_fr=(
        "Annexes détaillées des paiements du Fonds du revenu consolidé - employés dont le "
        "salaire brut est d'au moins 75 000 $"
    ),
    threshold=75_000,
    licence=OGL_BC,
    parser="bc",
    file_hosts=("catalogue.data.gov.bc.ca",),
    freshness_en=(
        "one file per fiscal year, added with the Public Accounts (August or September "
        "after the March 31 year end)"
    ),
    freshness_fr=(
        "un fichier par exercice, ajouté avec les comptes publics (août ou septembre après "
        "la fin de l'exercice le 31 mars)"
    ),
    titles_from=2009,
)

# Alberta ("ab"), read live 2026-12-11: open.alberta.ca's package
# public-disclosure-of-salary-and-severance (Open Government Licence - Alberta)
# links one CSV, alberta-salary-disclosure.csv on salaries.dataservices.alberta.ca
# (1.2 MB, 11,954 rows, calendar years 2019-2024, UTF-8 with a BOM), and an OData
# service with the same rows. The columns are Ministry, Year, PositionTitle,
# PositionClass, BaseSalary, CashBenefits, NonCashBenefits, Severance: no names (the
# table on alberta.ca shows them; the open file does not). That host's robots.txt is
# "Disallow: /"; the maintainer approved reading the file on 2026-12-11, one
# download a day at most (YEAR_TTL). Thresholds are from alberta.ca/salary-disclosure
# (read 2026-12-11), which states none for 2019 and 2020.
AB = Jurisdiction(
    key="ab",
    name_en="Alberta",
    name_fr="Alberta",
    publisher_en="Government of Alberta, Public Service Commission (Public Service Compensation "
    "Disclosure)",
    publisher_fr="Gouvernement de l'Alberta, Commission de la fonction publique (divulgation de "
    "la rémunération de la fonction publique)",
    portal="ab",
    dataset_id="094c9b54-a1ca-4aad-935e-2541e5a23b3f",
    dataset_name="public-disclosure-of-salary-and-severance",
    title_en="Public disclosure of salary and severance",
    title_fr="Divulgation publique des salaires et des indemnités de départ",
    threshold=133_813,
    licence=OGL_ALBERTA,
    parser="ab",
    file_hosts=("salaries.dataservices.alberta.ca",),
    freshness_en="one file covering every year, updated each June with the previous calendar year",
    freshness_fr="un fichier pour toutes les années, mis à jour chaque juin avec l'année civile "
    "précédente",
    backend="single_file",
    year_basis="calendar",
    has_names=False,
    thresholds=(
        (2021, 114_647),
        (2022, 118_316),
        (2023, 125_888),
        (2024, 130_042),
        (2025, 133_813),
    ),
)

# Ontario ("on"), read live 2026-12-11. 1996-2020 are CSVs on data.ontario.ca (one
# dataset per year, public-sector-salary-disclosure-<year>); 2021 onward are on
# ontario.ca, whose index pssdfiles.json links each year's CSV, JSON and ODS. Each of
# those years is also an Elasticsearch index, es_pssd_<year>_compendium_en, that the
# page's own table queries through GET /<index>/_search?source=<query JSON>: rows with
# Sector, Last Name, First Name, Salary, Benefits, Employer, Job Title, Year; Salary is
# numeric (stats, percentiles and histograms work); the text fields have a ".folded"
# sub-field for matching and no keyword field (no terms aggregation or sort on them).
# Indexes exist for 2021-2025 only, so this module covers those years; the maintainer
# approved querying the service on 2026-12-11. The 2025 index holds 404,922 rows.
ON = Jurisdiction(
    key="on",
    name_en="Ontario",
    name_fr="Ontario",
    publisher_en="Government of Ontario, Treasury Board Secretariat (Public Sector Salary "
    "Disclosure)",
    publisher_fr="Gouvernement de l'Ontario, Secrétariat du Conseil du Trésor (divulgation des "
    "traitements dans le secteur public)",
    portal="on",
    dataset_id="public-sector-salary-disclosure",
    dataset_name="public-sector-salary-disclosure",
    title_en="Public Sector Salary Disclosure (all sectors and seconded employees)",
    title_fr="Divulgation des traitements dans le secteur public (tous les secteurs et employés "
    "détachés)",
    threshold=100_000,
    licence=ON_PSSD_TERMS,
    parser="on",
    file_hosts=("www.ontario.ca",),
    freshness_en="one list per calendar year, published in March of the next year",
    freshness_fr="une liste par année civile, publiée en mars de l'année suivante",
    backend="search_api",
    year_basis="calendar",
    page_url="https://www.ontario.ca/page/public-sector-salary-disclosure",
    files_index_url="https://www.ontario.ca/public-sector-salary-disclosure_artifacts/pssdfiles.json",
    search_index="es_pssd_{year}_compendium_en",
    # (label, phrase matched in Sector). Counted on the 2025 file: the phrases cover
    # every row, and "Seconded" gathers the seconded-employee sectors.
    sectors=(
        ("School Boards", "School Boards"),
        ("Municipalities & Services", "Municipalities"),
        ("Hospitals & Boards of Public Health", "Hospitals"),
        ("Government of Ontario - Ministries", "Ministries"),
        ("Universities", "Universities"),
        ("Crown Agencies", "Crown Agencies"),
        ("Other Public Sector Employers", "Other Public Sector Employers"),
        ("Colleges", "Colleges"),
        ("Ontario Power Generation", "Ontario Power Generation"),
        ("Government of Ontario - Legislative Assembly and Offices", "Legislative Assembly"),
        ("Government of Ontario - Judiciary", "Judiciary"),
        ("Seconded employees", "Seconded"),
    ),
)

JURISDICTIONS: Final[dict[str, Jurisdiction]] = {BC.key: BC, AB.key: AB, ON.key: ON}
