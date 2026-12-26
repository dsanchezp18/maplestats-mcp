"""Constants for Canada Energy Regulator open data.

Confirmed live 2026-09-23:
- Files live at https://www.cer-rec.gc.ca/open/... (English) and
  .../ouvert/... (French); legacy www.neb-one.gc.ca links 301-redirect
  there.
- English files are UTF-8 with a BOM; French files are Windows-1252
  ("Année" arrives as "Ann\\xe9e" in UTF-8 decoding).
- A mistyped path answers HTTP 200 with the site's HTML page, not 404.
- Throughput files run from ~0.2 to a few MB each.
"""

CATALOGUE_ORG = "cer-rec"
ALLOWED_HOSTS = frozenset({"www.cer-rec.gc.ca", "www.neb-one.gc.ca"})

RATE_LIMIT_SOURCE = "cer"
RATE_LIMIT_PER_SECOND = 2.0
RATE_LIMIT_CAPACITY = 4.0

CACHE_TTL_FILE_SECONDS = 6 * 60 * 60

ROWS_DEFAULT = 100
ROWS_MAX = 2000
# "Week End" is the date of the weekly refinery runs; their French file keeps the name.
DATE_COLUMNS = ("Date", "Week End", "Year", "Année", "Annee")
# A file with a Year column and no Date column can carry the month beside it; the two give
# each row a month span instead of a whole-year one.
MONTH_COLUMNS = ("Month", "Mois")
# Names of a month, accents removed and lower-cased: English and French, full and abbreviated.
MONTH_NAMES = (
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
