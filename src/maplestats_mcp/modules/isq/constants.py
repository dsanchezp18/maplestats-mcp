"""Constants for statistique.quebec.ca's detailed tables (checked 2026-09-26)."""

HOST = "statistique.quebec.ca"
SITE = f"https://{HOST}"
SITEMAP_URL = SITE + "/sitemap.xml"
TABLE_PATH = "/produit/tableau/"
KEN = SITE + "/pls/ken/ken411_data_explt_v2."

RATE_LIMIT_SOURCE = "isq"
RATE_LIMIT_PER_SECOND = 1.0
RATE_LIMIT_CAPACITY = 2.0

SITEMAP_TTL_SECONDS = 24 * 60 * 60
TABLE_TTL_SECONDS = 6 * 60 * 60
MAX_BYTES = 20 * 1024 * 1024

SEARCH_LIMIT_DEFAULT = 25
SEARCH_LIMIT_MAX = 200
# With lang="fr", search reads the page title of this many hits (one paced
# request each on a cold cache, about 1 s apiece) to give titles with accents.
SEARCH_TITLES_MAX = 10
ROWS_DEFAULT = 200
ROWS_MAX = 5000

# Helper fields the page script uses for sorting and layout, not data.
LAYOUT_FIELDS = frozenset({"tri_coln", "gras", "saut"})

# Names for the untitled label columns tables use most (checked on 26 tables).
FIELD_LABELS = {
    "de_group": "Groupe",
    "de_coln": "Libellé",
    "de_detl": "Détail",
    "mesr": "Unité",
    # Page filters the header gives no label for (39 tables sampled 2026-12-25).
    "tertr": "Territoire",
    "de_tertr": "Territoire",
    "de_tertr_refrn": "Territoire",
    "de_regn": "Région",
    "sexe": "Sexe",
    "genre": "Genre",
    "age": "Âge",
    "de_stat": "Statistique",
    "annee": "Année",
    "de_annee": "Année",
    "de_temps_refrn": "Période",
    "nm_temps_refrn": "Période",
}
