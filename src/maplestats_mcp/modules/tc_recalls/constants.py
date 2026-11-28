"""Constants for Transport Canada's vehicle recall API.

Confirmed live 2026-09-23:
- Search: /recall[/make-name/{make}][/model-name/{model}][/year-range/{a}-{b}]
  returns 25 rows by default, oldest first; `limit` (up to at least
  5000) and 1-based `page` page through results.
- Summary: /recall-summary/recall-number/{n} returns one row per affected
  model and year, with paired `_ETXT`/`_FTXT` English/French fields.
- Every response is {"ResultSet": [[{"Name", "Value": {"Type", "Literal"}}]]};
  no match is an empty ResultSet, not a 404. Dates are "M/D/YYYY h:mm:ss AM".
"""

BASE_URL = "https://data.tc.gc.ca/v1.3/api/{lang}/vehicle-recall-database/"

RATE_LIMIT_SOURCE = "tc-recalls"
RATE_LIMIT_PER_SECOND = 3.0
RATE_LIMIT_CAPACITY = 5.0

CACHE_TTL_SECONDS = 6 * 60 * 60

LIMIT_DEFAULT = 50
LIMIT_MAX = 500

# The API returns rows oldest first with no sort option and no total, so a
# search reads every matching row (pages of FETCH_PAGE_SIZE; Ford alone has
# 5,181, live 2026-10-03) and sorts and pages them here.
FETCH_PAGE_SIZE = 5000
FETCH_PAGES_MAX = 20

# Model years a search accepts. A search with only one end of the range given runs to the
# other end of these bounds: year_from alone to the newest model year (next calendar
# year's, on sale from the autumn before it), year_to alone from the oldest, so "2019
# and later" is not read as 2019 alone.
# UNVERIFIED: 1900 is only the floor the client has always accepted for year_from. No
# fixture or earlier note records the earliest model year the API itself accepts (the
# only old date noted, 1975, is the first Ford recall's date, not a model year), and the
# live steps use year_from alone, never year_to alone. If the API rejects a range that
# starts at 1900, a search with year_to alone fails with its HTTP error: run
# `tc_recalls_search` with year_to alone live and lower this to the earliest year it takes.
MODEL_YEAR_FIRST = 1900
MODEL_YEAR_LAST = 2100
