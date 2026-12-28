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

# Appended when statistique.quebec.ca does not answer. StatCan's Québec economic
# regions carry the administrative regions' names, and 17-10-0151 has net
# intraprovincial migration (member lists read live 2026-12-28).
REGIONS_FALLBACK_EN = (
    "For Québec's administrative regions (not MRCs), Statistics Canada publishes the same "
    "regions as economic regions: population in table 17-10-0150 and its components of "
    "change, interregional (intraprovincial) migration included, in 17-10-0151 (wds_ tools)."
)
REGIONS_FALLBACK_FR = (
    "Pour les régions administratives du Québec (pas les MRC), Statistique Canada publie "
    "les mêmes régions comme régions économiques : la population au tableau 17-10-0150 et "
    "les facteurs d'accroissement, dont la migration interrégionale (intraprovinciale), au "
    "17-10-0151 (outils wds_)."
)
