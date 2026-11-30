"""Constants for StatCan's standard definitions (variables, classifications, units).

Checked live 2026-11-29, while www150's catalogue and publication pages
answered scripts with Cloudflare's check (HTTP 403):

1. The list is one Drupal page on www.statcan.gc.ca, "Classifications,
   variables and statistical units" (French: "Classifications, variables et
   unités statistiques"), a single table of title | subject | type with no
   paging in the HTML: 424 rows in English (226 classifications, 165
   variables, 33 statistical units), 427 in French. A subject cell can name
   several subjects, joined by ";" or ",".
2. Every title links to an Integrated Metadata Base (IMDB) page on www23:
   `p3Var.pl?Function=DEC&Id=` (a variable), `p3Var.pl?Function=Unit&Id=` (a
   statistical unit) or `p3VD.pl?Function=getVD&TVD=` (a classification);
   French pages are `p3Var_f.pl` and `p3VD_f.pl`. A few links write the
   script name in lower case (`p3vd.pl`).
3. An unknown id redirects to www.statcan.gc.ca/error-erreur/stc_srvmsg404.html,
   which answers 503 (the same page IMDB's survey records use, see
   statcan/surveys).
4. The French IMDB pages are windows-1252 sent with no charset, so httpx
   reads them as UTF-8 with U+FFFD for every accented letter; the English
   pages write punctuation as numeric entities.
5. A classification's page lists its top level only (code | category). Its
   "Display definitions" button links the same page with `&D=1`, and `MLV=`
   in that link is the number of levels shown: 1 for the census
   classifications (core housing need, class of worker), 3 for the
   Classification of Instructional Programs. Only one-level definitions are
   read; the large standard classifications are RDaaS's (rdaas_).
"""

LIST_URL_EN = "https://www.statcan.gc.ca/en/concepts/search"
LIST_URL_FR = "https://www.statcan.gc.ca/fr/concepts/recherche"
IMDB_BASE = "https://www23.statcan.gc.ca/imdb"

RATE_LIMIT_SOURCE = "statcan-concepts"
RATE_LIMIT_PER_SECOND = 3.0
RATE_LIMIT_CAPACITY = 5.0

# The list changes when a standard is approved or revised, a few times a year.
CACHE_TTL_LIST_SECONDS = 24 * 60 * 60
CACHE_TTL_PAGE_SECONDS = 24 * 60 * 60

SEARCH_LIMIT_DEFAULT = 20
SEARCH_LIMIT_MAX = 100

# The largest top level seen is the Classification of Instructional Programs' 50 series.
CATEGORIES_MAX = 100
VERSIONS_MAX = 10

# kind -> (script, Function, id parameter). `kind` is also the prefix of a concept_id
# ("variable-226646").
KINDS: dict[str, tuple[str, str, str]] = {
    "variable": ("p3Var", "DEC", "Id"),
    "statistical_unit": ("p3Var", "Unit", "Id"),
    "classification": ("p3VD", "getVD", "TVD"),
}
