"""Constants for the House of Commons open data module.

Fetched live on 2026-09-30 from www.ourcommons.ca/en/open-data, and re-checked
2026-11-03. Feeds exist per language, and a member's page accepts the bare person id
in place of "first-last(id)". The French feeds moved to French paths on
www.noscommunes.ca by 2026-11-02: /members/fr/... now redirects to a 404 error page,
so French uses /deputes/fr/recherche, /position-des-partis, /conseil-des-ministres
and /{id}/fonctions. English is unchanged (/Members/en/..., as the open-data page
publishes it). An unknown person id still answers 302 to the error page in both.
"""

DOMAIN = "www.ourcommons.ca"
SITE = f"https://{DOMAIN}"
SITE_FR = "https://www.noscommunes.ca"


class _ByLang:
    """A URL template per language, used as `TEMPLATE.format(lang=..., ...)`."""

    def __init__(self, en: str, fr: str) -> None:
        self._templates = {"en": en, "fr": fr}

    def format(self, *, lang: str, **values: object) -> str:
        return self._templates[lang].format(**values)


MEMBERS_URL = _ByLang(SITE + "/Members/en/search/XML", SITE_FR + "/deputes/fr/recherche/XML")
ROLES_URL = _ByLang(
    SITE + "/Members/en/{person_id}/roles/XML", SITE_FR + "/deputes/fr/{person_id}/fonctions/XML"
)
STANDINGS_URL = _ByLang(
    SITE + "/Members/en/party-standings/XML", SITE_FR + "/deputes/fr/position-des-partis/XML"
)
# English moved from /Members/en/ministries to /members/en/ministry (found 2026-11-03 through
# the French page's language switch); the open-data page still links the old address.
MINISTRY_URL = _ByLang(
    SITE + "/members/en/ministry/xml", SITE_FR + "/deputes/fr/conseil-des-ministres/XML"
)
OPEN_DATA_PAGE = SITE + "/en/open-data"

# Members' expenditure reports (proactive disclosure), checked live 2026-11-07. The open-data
# page still shows the old PublicDisclosure/MemberExpenditures.aspx?Id=<document id> pattern,
# which answers 404; the reports moved to /ProactiveDisclosure, one page per fiscal quarter
# (/{fiscal year}/{quarter}, no id needed) holding the report's id, which names the summary
# CSV, and one id per member, which names that member's travel, hospitality and contract CSVs.
# French is on www.noscommunes.ca under /deputes with voyage, accueil and contrat.
DISCLOSURE_URL = _ByLang(
    SITE + "/ProactiveDisclosure/en/members", SITE_FR + "/ProactiveDisclosure/fr/deputes"
)
DETAIL_PATHS = {
    "en": {"travel": "travel", "hospitality": "hospitality", "contract": "contract"},
    "fr": {"travel": "voyage", "hospitality": "accueil", "contract": "contrat"},
}
CACHE_TTL_EXPENDITURES_SECONDS = 6 * 60 * 60
EXPENDITURES_LIMIT_DEFAULT = 50
EXPENDITURES_LIMIT_MAX = 500

# The largest body read from ourcommons.ca (a members or roles XML file, the
# expenditure pages and CSV files). No cap existed; the files are well under 1 MB
# when read, so 16 MB (twice recalls' page cap, under the 40 MB the CSV readers
# use) keeps a changed link from filling memory before it is parsed.
MAX_BODY_BYTES = 16 * 1024 * 1024

RATE_LIMIT_SOURCE = "ourcommons"
RATE_LIMIT_PER_SECOND = 2.0
RATE_LIMIT_CAPACITY = 4.0

CACHE_TTL_LIST_SECONDS = 60 * 60
CACHE_TTL_ROLES_SECONDS = 6 * 60 * 60

MEMBERS_LIMIT_DEFAULT = 50
MEMBERS_LIMIT_MAX = 400

PROVENANCE_SOURCE = "house-of-commons-open-data"

# Recorded votes (divisions), checked live 2026-11-28 (the feed answered HTTP 403 from the
# development machine on 2026-10-10 and 200 again by 2026-11-28). robots.txt there
# disallows only /Embed/, /ErrorPage/, /ParlDataWidgets/, /PublicationSearch/ and /Search/.
# English is on www.ourcommons.ca under /members/en/, French on www.noscommunes.ca under
# /deputes/fr/ (the old /members/fr/ path answers a 404 page, as for the member feeds).
#   votes/xml?s=45-1                       every vote of one session (parliament-session);
#                                          without `s` it is the newest session. The open-data
#                                          page documents `parlSession=`, which is ignored (it
#                                          returns the newest session whatever its value).
#   votes/{parl}/{session}/{number}/xml    one vote with a ballot per member who voted
#   {person id}/votes/xml?s=45-1           one member's votes in one session
#   votes                                  the HTML list page; its session menu names every
#                                          session the feeds have (13 on 2026-11-28, 38-1 to
#                                          45-1) and the first is the current one
# An unknown session, vote number or person id answers HTTP 200 with an empty array (not a
# redirect), so the vote is checked against the session's own list, the session against the
# menu and, for a session the menu lacks (it is cached for hours) or when the menu page cannot
# be read, against the session's own list too, and the person against the roles feed (a
# redirect for an unknown id).
VOTES_URL = _ByLang(SITE + "/members/en/votes/xml", SITE_FR + "/deputes/fr/votes/XML")
VOTE_DETAIL_URL = _ByLang(
    SITE + "/members/en/votes/{parliament}/{session}/{number}/xml",
    SITE_FR + "/deputes/fr/votes/{parliament}/{session}/{number}/XML",
)
MEMBER_VOTES_URL = _ByLang(
    SITE + "/members/en/{person_id}/votes/xml", SITE_FR + "/deputes/fr/{person_id}/votes/XML"
)
VOTES_PAGE = _ByLang(SITE + "/members/en/votes", SITE_FR + "/deputes/fr/votes")
VOTE_PAGE_URL = _ByLang(
    SITE + "/members/en/votes/{parliament}/{session}/{number}",
    SITE_FR + "/deputes/fr/votes/{parliament}/{session}/{number}",
)

# The House's own responses say `Cache-Control: public, max-age=120` and a vote can land
# any sitting afternoon, so the lists stay 10 minutes; one vote's ballots do not change.
CACHE_TTL_VOTES_SECONDS = 10 * 60
CACHE_TTL_VOTE_BALLOTS_SECONDS = 60 * 60
CACHE_TTL_SESSIONS_SECONDS = 6 * 60 * 60
# A menu that failed is not asked again for 2 minutes: a hung page costs 3 attempts of up to
# 60 s, and the call can go on without it for a session given in full.
CACHE_TTL_SESSIONS_FAILED_SECONDS = 2 * 60

# A vote row is about 450 bytes of JSON, so 300 rows stay under the 200,000-byte response
# budget; the ballots of one vote are one per sitting member (about 340 at most).
VOTES_LIMIT_DEFAULT = 50
VOTES_LIMIT_MAX = 300
BALLOTS_LIMIT_MAX = 400

# How the House labels a vote's result, in both languages (read live 2026-11-28: en "Agreed
# To", "Negatived", "Tie"; fr "Adoptée", "Rejetée", "Égalité"). Same shape as
# PARTY_GROUPS: the feed's en and fr values, then extra exact-match aliases.
RESULT_GROUPS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("Agreed To", "Adoptée"), ("agreed", "adopted", "carried", "passed")),
    (("Negatived", "Rejetée"), ("rejected", "defeated", "failed", "lost")),
    (("Tie", "Égalité"), ("tied",)),
)
# A ballot is Yea/Nay/Paired in English and Pour/Contre/Pairé in French; the canonical
# value (yea, nay, paired) comes from the feed's own IsVoteYea/IsVoteNay/IsVotePaired flags.
POSITION_GROUPS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("Yea", "Pour"), ("yes", "oui")),
    (("Nay", "Contre"), ("no", "non")),
    (("Paired", "Pairé"), ("pair", "paire")),
)
POSITIONS = ("yea", "nay", "paired")

# Each feed names parties and provinces in its own language (read live
# 2026-10-03: en "NDP", "Green Party", "British Columbia"; fr "NPD",
# "Parti vert", "Colombie-Britannique"), so a filter typed in one language
# matched nothing in the other. Each group is (the feed's en and fr values,
# extra exact-match aliases such as abbreviations). A filter that is a
# substring of a value, or equals an alias, matches every value of its group. The votes
# tools (votes.py) take a whole value or an alias only, so every short name people use for
# a caucus ("Bloc", "Liberals", "néo-démocrates") is an alias here, folded (lower case, no
# accents).
PARTY_GROUPS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("Conservative", "Conservateur"),
        (
            "cpc",
            "pcc",
            "conservatives",
            "conservateurs",
            "conservative party",
            "parti conservateur",
            "conservative party of canada",
            "parti conservateur du canada",
        ),
    ),
    (
        ("Liberal", "Libéral"),
        (
            "lpc",
            "plc",
            "liberals",
            "liberaux",
            "liberal party",
            "parti liberal",
            "liberal party of canada",
            "parti liberal du canada",
        ),
    ),
    # "bloc quebecois" is reached through the value itself; "Bloc" alone is the name people
    # use for the caucus and is not the whole of any value.
    (("Bloc Québécois",), ("bloc", "bq", "bloquiste", "bloquistes")),
    (
        # The expenditure reports spell the caucus out in full.
        ("NDP", "NPD", "New Democratic Party", "Nouveau Parti démocratique"),
        (
            "new democratic party",
            "new democrats",
            "nouveau parti democratique",
            "neo-democrates",
            "neo democrates",
        ),
    ),
    (
        ("Green Party", "Parti vert"),
        (
            "green",
            "greens",
            "gpc",
            "pvc",
            "vert",
            "verts",
            "green party of canada",
            "parti vert du canada",
        ),
    ),
    (
        ("Independent", "Indépendant"),
        ("ind", "independents", "independante", "independants", "independantes"),
    ),
)
PROVINCE_GROUPS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("Alberta",), ("ab",)),
    (("British Columbia", "Colombie-Britannique"), ("bc", "cb")),
    (("Manitoba",), ("mb",)),
    (("New Brunswick", "Nouveau-Brunswick"), ("nb",)),
    (("Newfoundland and Labrador", "Terre-Neuve-et-Labrador"), ("nl", "tnl")),
    (("Nova Scotia", "Nouvelle-Écosse"), ("ns", "ne")),
    (("Northwest Territories", "Territoires du Nord-Ouest"), ("nt", "nwt", "tno")),
    (("Nunavut",), ("nu",)),
    (("Ontario",), ("on",)),
    (("Prince Edward Island", "Île-du-Prince-Édouard"), ("pe", "pei", "ipe")),
    (("Quebec", "Québec"), ("qc",)),
    (("Saskatchewan",), ("sk",)),
    (("Yukon",), ("yt", "yk")),
)
