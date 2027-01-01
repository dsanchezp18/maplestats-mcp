"""Constants for the Senate of Canada votes pages.

Confirmed live 2026-09-24: /en/in-the-chamber/votes/<session> lists the
session's votes in table#votes-table (sessions from 42-1 on); each
vote's page, /en/in-the-chamber/votes/details/<id>/<session>, lists
senators in table#sc-vote-details-table with Yea/Nay/Abstention columns
where the marked column carries data-order="aaa". French pages live
under /fr/dans-la-chambre/votes/ with the same ids.
"""

BASE_URL = "https://sencanada.ca"
LIST_PATHS = {"en": "/en/in-the-chamber/votes/", "fr": "/fr/dans-la-chambre/votes/"}
DETAIL_PATHS = {
    "en": "/en/in-the-chamber/votes/details/",
    "fr": "/fr/dans-la-chambre/votes/details/",
}

# Earliest session with a votes table (41-2 and earlier answer HTTP 200 with
# no table, confirmed live 2026-10-03).
FIRST_SESSION = "42-1"

RATE_LIMIT_SOURCE = "senate"
RATE_LIMIT_PER_SECOND = 1.0
RATE_LIMIT_CAPACITY = 3.0

CACHE_TTL_SECONDS = 60 * 60

# sencanada.ca reports its own failures as a 303 to a static page named after the
# status, /statuscodes/500.html?returnUrl=..., and not with the status itself (live
# 2027-01-01: every votes page, in both languages, while the home page answered 200).
STATUS_PAGE = r"/statuscodes/(\d{3})\.html"
