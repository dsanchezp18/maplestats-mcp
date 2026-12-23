"""Constants for the US Federal Register API.

Checked live 2026-12-23 (see client.py's module docstring).
"""

BASE_URL = "https://www.federalregister.gov/api/v1"
SEARCH_URL = f"{BASE_URL}/documents.json"
DOCUMENT_URL = BASE_URL + "/documents/{number}.json"
# Where the site sends a request it takes for a robot. Its web pages did so on
# 2026-12-23; the API did not.
UNBLOCK_HOST = "unblock.federalregister.gov"

SOURCE = "us-federal-register"

# The API states no rate limit; one request a second is this project's own choice.
RATE_LIMIT_PER_SECOND = 1.0
RATE_LIMIT_CAPACITY = 3.0

# A new issue comes out each US federal business day.
CACHE_TTL_SECONDS = 60 * 60

LIMIT_DEFAULT = 20
LIMIT_MAX = 100
# The API counts and serves at most this many matches: `count` stops at 10000, and a
# page past it answers 400 "Pagination limit exceeded".
API_MATCH_CAP = 10_000

# The tool's names for the API's document types.
TYPE_CODES = {
    "presidential_document": "PRESDOCU",
    "notice": "NOTICE",
    "proposed_rule": "PRORULE",
    "rule": "RULE",
}

# The API takes an agency's slug only ("invalid value" for "USTR"). A slug is the
# agency's name in lower case with hyphens (464 of the 474 agencies), so names are
# turned into slugs; these are the short names used in trade questions.
AGENCY_SHORT_NAMES = {
    "ustr": "trade-representative-office-of-united-states",
    "office-of-the-united-states-trade-representative": (
        "trade-representative-office-of-united-states"
    ),
    "cbp": "u-s-customs-and-border-protection",
    "uscbp": "u-s-customs-and-border-protection",
    "customs-and-border-protection": "u-s-customs-and-border-protection",
    "ita": "international-trade-administration",
    "itc": "international-trade-commission",
    "usitc": "international-trade-commission",
    "eop": "executive-office-of-the-president",
    "president": "executive-office-of-the-president",
    "white-house": "executive-office-of-the-president",
    "doc": "commerce-department",
    "department-of-commerce": "commerce-department",
    "dhs": "homeland-security-department",
    "department-of-homeland-security": "homeland-security-department",
    "bis": "industry-and-security-bureau",
    "bureau-of-industry-and-security": "industry-and-security-bureau",
    "usda": "agriculture-department",
    "department-of-agriculture": "agriculture-department",
}

SUMMARY_FIELDS = (
    "document_number",
    "title",
    "type",
    "subtype",
    "presidential_document_number",
    "abstract",
    "action",
    "publication_date",
    "effective_on",
    "signing_date",
    "agencies",
    "citation",
    "disposition_notes",
    "correction_of",
    "corrections",
    "html_url",
    "pdf_url",
)
# `excerpts` (passages of the legal text), `dates` and the full-text links are left
# out on purpose: the scope is metadata, abstracts and links to the document.
DOCUMENT_FIELDS = (
    *SUMMARY_FIELDS,
    "page_length",
    "docket_ids",
    "cfr_references",
    "comments_close_on",
    "topics",
)
