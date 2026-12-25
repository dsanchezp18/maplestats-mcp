SOURCE = "esdc-minimum-wage"
CKAN_PACKAGE_SHOW = "https://open.canada.ca/data/api/action/package_show"
DATASET_ID = "390ee890-59bb-4f34-a37c-9732781ef8a0"
DATASET_PAGE_EN = f"https://open.canada.ca/data/en/dataset/{DATASET_ID}"
DATASET_PAGE_FR = f"https://ouvert.canada.ca/data/fr/dataset/{DATASET_ID}"
# The catalogue serves the files itself (package_show, 2026-12-24). Their names carry a
# version (wages_general-2.csv), so the link is read from the record, never written here.
FILE_HOST = "open.canada.ca"
# The files are 25 and 30 KB.
MAX_FILE_BYTES = 2 * 1024 * 1024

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
