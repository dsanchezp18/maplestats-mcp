"""Constants for IRCC's "Monthly IRCC Updates" open data files.

Checked live 2026-09-25: the 12 datasets titled "... - Monthly IRCC
Updates" on open.canada.ca (organization `cic`) list 96 CSV resources, all
served from www.ircc.canada.ca/opendata-donneesouvertes/data/ODP-*.csv
without a challenge. The largest is about 30 MB (ODP-PR-PT_NOC4.csv).
"""

CKAN_SEARCH_URL = "https://open.canada.ca/data/api/3/action/package_search"
CKAN_QUERY = 'title:"Monthly IRCC Updates"'
CKAN_ROWS = 50
DATASET_PAGE_URL = "https://open.canada.ca/data/en/dataset/"
FILE_HOST = "www.ircc.canada.ca"
FILE_PREFIX = "https://www.ircc.canada.ca/opendata-donneesouvertes/data/"

RATE_LIMIT_SOURCE = "ircc-monthly"
RATE_LIMIT_PER_SECOND = 1.0
RATE_LIMIT_CAPACITY = 2.0

# Files are refreshed once a month; the catalogue changes even less often.
CATALOGUE_TTL_SECONDS = 24 * 60 * 60
TABLE_TTL_SECONDS = 12 * 60 * 60
MAX_FILE_BYTES = 64 * 1024 * 1024

ROWS_DEFAULT = 100
ROWS_MAX = 5000
VALUES_SHOWN_MAX = 200

# Cell text for a count IRCC suppresses (0 < n < 5, per its notes).
SUPPRESSED = "--"

MONTHS = {
    m: i
    for i, m in enumerate(
        ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
        start=1,
    )
}

# Every spelling of a month the files or their French twins use, accents removed and
# lower-cased (see client._fold): English and French names, with the abbreviations IRCC
# uses ('Jan', 'sept.', 'févr.'). The EN_MONTH column is 'Jan'...'Dec' in every file
# checked live 2026-09-25; the longer forms are accepted so a renamed export is still read
# instead of being pooled into one row with no period.
_MONTH_NAMES = (
    ("jan", "january", "janv", "janvier"),
    ("feb", "february", "fev", "fevr", "fevrier"),
    ("mar", "march", "mars"),
    ("apr", "april", "avr", "avril"),
    ("may", "mai"),
    ("jun", "june", "juin"),
    ("jul", "july", "juil", "juillet"),
    ("aug", "august", "aout"),
    ("sep", "sept", "september", "septembre"),
    ("oct", "october", "octobre"),
    ("nov", "november", "novembre"),
    ("dec", "december", "decembre"),
)
MONTH_LOOKUP = {name: i for i, names in enumerate(_MONTH_NAMES, start=1) for name in names}
MONTH_ABBR_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
MONTH_ABBR_FR = (
    "janv.",
    "févr.",
    "mars",
    "avr.",
    "mai",
    "juin",
    "juil.",
    "août",
    "sept.",
    "oct.",
    "nov.",
    "déc.",
)

# The December 31 tables: XLSX only, one file per language (EN_, FR_), yearly from 2000.
# Checked live 2026-12-25: 8 of them, in the study permit and work permit datasets, e.g.
# EN_ODP_annual-TR-Study-IS_PT_study_level_year_end.xlsx; two are named in lower case.
YEAR_END_FILE = r"en_\S*year_end\S*\.xlsx"
YEAR_END_MAX_ROWS = 5000
# Share of rows with equal counts above which both language files are in the same order.
SAME_ORDER_SHARE = 0.9
YEAR_END_VALUE = "permit holders on December 31"
TOTAL_LABEL = "Total"

# The permanent resident CSVs hold only rounded parts, with 1 to 4 suppressed, so a province
# summed from one falls short: Alberta in 2025 is 51,515 from the CMA file, 51,525 from the
# category file and 51,620 in IRCC's workbooks (checked live 2026-12-26). Every permanent
# resident workbook prints the same province and Canada totals by month, quarter and year;
# the gender one is the smallest (67 KB), so it is the one read.
PUBLISHED_TOTALS_URL = f"{FILE_PREFIX}EN_ODP-PR-Gender.xlsx"
PUBLISHED_TOTALS_TABLES = frozenset(
    {
        "ODP-PR-PT_IMMCAT",
        "ODP-PR-PT_CMA",
        "ODP-PR-CSD",
        "ODP-PR-PT_NOC4",
        "ODP-PR-Gender",
        "ODP-PR-AgeGroup",
        "ODP-PR-Citz",
        "ODP-PR-Citz_immcat",
    }
)
PUBLISHED_TOTALS_MAX_ROWS = 500
PUBLISHED_TOTALS_SHOWN = 60
PUBLISHED_NOTE = (
    " `published_totals` holds IRCC's own totals for the same places and periods, all "
    "permanent residents. Report those for a province or Canada, and take 'the rest of' a "
    "province as its published total minus the parts, not as a sum of rounded rows."
)
PUBLISHED_NOTE_FR = (
    " `published_totals` contient les totaux publiés par IRCC pour les mêmes lieux et périodes, "
    "tous résidents permanents confondus. Utilisez-les pour une province ou le Canada, et "
    "calculez « le reste de » la province comme son total publié moins les parties, et non "
    "comme une somme de lignes arrondies."
)
PUBLISHED_FAILED_NOTE = " IRCC's published totals could not be read for this answer."
PUBLISHED_FAILED_NOTE_FR = " Les totaux publiés par IRCC n'ont pas pu être lus pour cette réponse."
YEAR_END_NOTE = (
    " Each figure counts people holding a valid permit on December 31 of the year (a stock). "
    "The other permit tables count permits that became effective during a period, so the two "
    "are not comparable. 'Total' values are IRCC's published totals. IRCC gives no national "
    "count by study level, program or CMA: that is the sum of the provinces here, without "
    "the 'Province / Territory not stated' permits."
)
YEAR_END_NOTE_FR = (
    " Chaque chiffre compte les personnes dont le permis est valide le 31 décembre de l'année "
    "(un stock). Les autres tableaux de permis comptent les permis entrés en vigueur pendant "
    "une période ; les deux ne sont pas comparables. Les valeurs « Total » sont les totaux "
    "publiés par IRCC. IRCC ne donne pas de nombre national par niveau d'études, programme ou "
    "RMR : c'est ici la somme des provinces, sans les permis dont la province n'est pas indiquée."
)
YEAR_END_FRESHNESS = "yearly; December 31 counts, preliminary and subject to revision"
YEAR_END_FRESHNESS_FR = "annuelle ; nombres au 31 décembre, provisoires et sujets à révision"

ROUNDING_NOTE = (
    "IRCC rounds every count to a multiple of 5 and shows counts from 1 to 4 "
    "as '--' (suppressed); its files say 'not for calculations'. Sums of "
    "rounded cells can differ from IRCC's published totals."
)
ROUNDING_NOTE_FR = (
    "IRCC arrondit chaque nombre au multiple de 5 et affiche les nombres de "
    "1 à 4 par « -- » (supprimés) ; ses fichiers indiquent « pas pour les "
    "calculs ». La somme de cellules arrondies peut différer des totaux "
    "publiés par IRCC."
)

FRESHNESS = "monthly; IRCC adds the latest month and may revise earlier ones"
FRESHNESS_FR = "mensuelle ; IRCC ajoute le dernier mois et peut réviser les mois précédents"
ARCHIVED_LEFT_OUT = "archived datasets left out"
ARCHIVED_LEFT_OUT_FR = "jeux de données archivés exclus"
CATALOGUE_FRESHNESS = "IRCC refreshes the files monthly"
CATALOGUE_FRESHNESS_FR = "IRCC met à jour les fichiers chaque mois"
