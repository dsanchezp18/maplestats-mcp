from __future__ import annotations

from datetime import date
from typing import NamedTuple

SOURCE = "esdc-minimum-wage"
CKAN_PACKAGE_SHOW = "https://open.canada.ca/data/api/action/package_show"
DATASET_ID = "390ee890-59bb-4f34-a37c-9732781ef8a0"
DATASET_PAGE_EN = f"https://open.canada.ca/data/en/dataset/{DATASET_ID}"
DATASET_PAGE_FR = f"https://ouvert.canada.ca/data/fr/dataset/{DATASET_ID}"
DATASTORE_SEARCH = "https://open.canada.ca/data/api/action/datastore_search"
# 597 rows in 2026; a table that outgrows one answer is an error, not a cut history.
MAX_ROWS = 5000

RATE_LIMIT_PER_SECOND = 2.0
RATE_LIMIT_CAPACITY = 4.0
CACHE_TTL_SECONDS = 24 * 60 * 60

DEFAULT_LIMIT = 200
MAX_LIMIT = 700

# Two-letter code -> (English, French), in the names the files use. "CA" is the federal
# jurisdiction, not a national rate.
JURISDICTIONS: dict[str, tuple[str, str]] = {
    "CA": ("Federal", "Fédéral"),
    "NL": ("Newfoundland and Labrador", "Terre-Neuve-et-Labrador"),
    "PE": ("Prince Edward Island", "Île-du-Prince-Édouard"),
    "NS": ("Nova Scotia", "Nouvelle-Écosse"),
    "NB": ("New Brunswick", "Nouveau-Brunswick"),
    "QC": ("Quebec", "Québec"),
    "ON": ("Ontario", "Ontario"),
    "MB": ("Manitoba", "Manitoba"),
    "SK": ("Saskatchewan", "Saskatchewan"),
    "AB": ("Alberta", "Alberta"),
    "BC": ("British Columbia", "Colombie-Britannique"),
    "YT": ("Yukon", "Yukon"),
    "NT": ("Northwest Territories", "Territoires du Nord-Ouest"),
    "NU": ("Nunavut", "Nunavut"),
}


class Correction(NamedTuple):
    """A general rate ESDC's file lacks, or gives under another date (`misdated`)."""

    code: str
    effective_date: date
    wage: float
    source_url: str
    misdated: date | None = None


# Compared on 2026-12-25 with each jurisdiction's own page. ESDC's database behind the file
# holds most of these, not flagged as the general rate, so the export drops them. One is
# skipped once the file has a rate for its date.
CORRECTIONS = (
    Correction(
        "PE",
        date(2024, 4, 1),
        15.40,
        "https://www.princeedwardisland.ca/en/news/two-minimum-wage-increases-expected-in-2024",
    ),
    Correction(
        "NB",
        date(2009, 4, 15),
        8.00,
        "https://www2.gnb.ca/content/dam/gnb/Departments/ag-pg/PDF/RegulationsReglements/2009/"
        "2009-7.pdf",
    ),
    Correction(
        "ON",
        date(2023, 10, 1),
        16.55,
        "https://www.ontario.ca/document/your-guide-employment-standards-act-0/minimum-wage",
    ),
    Correction(
        "MB",
        date(2023, 10, 1),
        15.30,
        "https://news.gov.mb.ca/news/print,index.html?item=58518",
    ),
    Correction(
        "SK",
        date(2023, 10, 1),
        14.00,
        "https://www.saskatchewan.ca/en/government/news-and-media/2023/september/26/"
        "minimum-wage-set-to-increase-october-1",
    ),
    Correction(
        "SK",
        date(2026, 10, 1),
        15.70,
        "https://www.saskatchewan.ca/government/news-and-media/2026/june/29/"
        "protecting-jobs-and-increasing-workers-wages",
    ),
    Correction(
        "BC",
        date(2025, 6, 1),
        17.85,
        "https://www2.gov.bc.ca/gov/content/employment-business/employment-standards-advice/"
        "employment-standards/wages/minimum-wage",
        misdated=date(2026, 6, 1),
    ),
)
