"""Constants for provincial public-sector salary disclosures, confirmed live 2026-12-11.

One entry per jurisdiction in JURISDICTIONS, the way modules/ckan keeps one
entry per portal: a second province (Ontario's Public Sector Salary
Disclosure, the "Sunshine List") is a new entry plus its file parser, not a
new module.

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
from maplestats_mcp.shared.licences import OGL_BC

JurisdictionKey = Literal["bc"]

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

    @property
    def base_url(self) -> str:
        return PORTALS[self.portal].base_url

    @property
    def dataset_url(self) -> str:
        return PORTALS[self.portal].dataset_url.format(id=self.dataset_name, lang="en")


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

JURISDICTIONS: Final[dict[str, Jurisdiction]] = {BC.key: BC}
