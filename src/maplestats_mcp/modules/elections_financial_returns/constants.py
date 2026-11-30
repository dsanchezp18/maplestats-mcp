BASE_URL = "https://www.elections.ca/WPAPPS/WPF/EN/CC"
HOME_URL = "https://www.elections.ca/WPAPPS/WPF/EN/Home"
# The portal has a French twin under /FR/ with the same ids and form fields;
# only the submit-button values differ (confirmed live 2026-10-03: the French
# RefreshEventList returns "45e élection générale" for event 62).
BASE_URLS = {"en": BASE_URL, "fr": "https://www.elections.ca/WPAPPS/WPF/FR/CC"}
HOME_URLS = {"en": HOME_URL, "fr": "https://www.elections.ca/WPAPPS/WPF/FR/Home"}
FIND_BUTTON = {"en": "Find Candidates", "fr": "Trouver les candidats"}
SELECT_BUTTON = {"en": "Search Selected", "fr": "Chercher"}
RATE_LIMIT_SOURCE = "elections_financial_returns"
# Unpublished rate limit -- kept conservative, matching this project's other
# legacy-portal modules (see cmhc/constants.py) that also have no published
# figure to cite.
RATE_LIMIT_PER_SECOND = 3.0
RATE_LIMIT_CAPACITY = 3.0
CACHE_TTL_SECONDS = 3600

# Confirmed live 2026-09-21: this is the internal numeric code for the
# "Candidates" political entity on the portal's own Home/RefreshEventList
# and Home/RefreshReportType endpoints (selectedEntityCode=1). Every other
# political entity type (leadership/nomination contestants, registered
# associations/parties) uses a genuinely different search-form shape --
# see the module docstring -- and is out of scope here.
ENTITY_CODE_CANDIDATES = "1"

# The "Select Time Period" dropdown's option values on Home/Index, each a
# distinct Canada Elections Act regime -- confirmed live 2026-09-21. These
# are fixed legislative windows, not portal data, so they are hardcoded
# rather than discovered per call.
ACT_PERIODS: dict[str, str] = {
    "after_2019": "C76",
    "2015_2019": "C23",
    "2007_2014": "C2",
    "2004_2006": "C24",
}

# "Select Financial Return Type" for Candidates -- confirmed live 2026-09-21
# via Home/RefreshReportType?selectedEntityCode=1 across every ACT_PERIODS
# value. Only "campaign_returns" carries the 13-part detailed statement this
# module's get_financial_return_part covers; the other two are single
# summary documents and were not mapped in this pass.
REPORT_TYPES: dict[str, str] = {
    "campaign_returns": "8",
    "statement_of_surplus": "6",
    "statement_of_unpaid_claims_or_loans": "7",
}

# "Return Status" radio group on CC/Index -- confirmed live 2026-09-21.
# Confirmed live that "amended" actually serves Elections Canada's own
# reviewed data (EXPORT_HEADER.RETURN_STATUS reads
# "Data_as_reviewed_by_Elections_Canada") even for a candidate with no
# filed amendment, not strictly "has this candidate amended their return."
RETURN_STATUS: dict[str, str] = {
    "submitted": "1",
    "amended": "2",
}

# "Return Part" dropdown under reportOption=2 (Complete Financial Return) --
# confirmed live 2026-09-21 against a real candidate's full report. Label
# text matches the portal's own dropdown text verbatim.
PART_LABELS: dict[str, str] = {
    "1": "Part 1 - Declaration",
    "2A": "Part 2a - Statement of Contributions Received",
    "2B": "Part 2b - Statement of Operating Loans",
    "2C": "Part 2c - Statement of Contributions Returned to Contributors or Remitted to the Chief Electoral Officer",
    "2D": "Part 2d - Statement of Transfers Received",
    "2E": "Part 2e - Statement of Cash Inflows Other than Contributions, Loans and Transfers",
    "2F": "Part 2f - Summary of Contributions, Loans, Transfers and Other Cash Inflows",
    "3A": "Part 3a - Statement of Electoral Campaign Expenses and Other Outflows",
    "3B": "Part 3b - Statement of Litigation and Candidate's Personal Expenses not Funded by the Campaign",
    "3C": "Part 3c - Summary of Electoral Campaign Expenses and Other Outflows",
    "4": "Part 4 - Statement of Non-Monetary Transfers Sent to Affiliated Political Entities",
    "5": "Part 5 - Statement of Unpaid Loans and Claims, from Parts 2b and 3a",
    "6": "Part 6 - Campaign Bank Reconciliation",
}

# The same parts named in French, as on the candidate's electoral campaign
# return (form EC 20121), for lang="fr".
PART_LABELS_FR: dict[str, str] = {
    "1": "Partie 1 – Déclaration",
    "2A": "Partie 2a – État des contributions reçues",
    "2B": "Partie 2b – État des prêts de fonctionnement",
    "2C": "Partie 2c – État des contributions retournées aux donateurs ou remises au directeur "
    "général des élections",
    "2D": "Partie 2d – État des cessions reçues",
    "2E": "Partie 2e – État des rentrées de fonds autres que les contributions, les prêts et les "
    "cessions",
    "2F": "Partie 2f – Sommaire des contributions, prêts, cessions et autres rentrées de fonds",
    "3A": "Partie 3a – État des dépenses de campagne électorale et autres sorties de fonds",
    "3B": "Partie 3b – État des frais de litige et des dépenses personnelles du candidat non "
    "payés par la campagne",
    "3C": "Partie 3c – Sommaire des dépenses de campagne électorale et autres sorties de fonds",
    "4": "Partie 4 – État des cessions non monétaires envoyées aux entités politiques affiliées",
    "5": "Partie 5 – État des prêts et créances impayés, tirés des parties 2b et 3a",
    "6": "Partie 6 – Rapprochement bancaire de la campagne",
}

# "Complete Financial Return" -- confirmed live 2026-09-21 as the ReportOption
# radio value that exposes the 13-part PART_LABELS breakdown above (the
# other three ReportOption values -- Financial Return Summary, Summary by
# Electoral District, Corrections and Revisions -- are single-document
# views, not per-part, and were not mapped in this pass).
REPORT_OPTION_COMPLETE = "2"

DOWNLOAD_FORMAT_JSON = "3"

# Confirmed live 2026-09-21: an unfiltered search (every filter left at
# "-1"/"All") returned 1,926 candidate rows in one unpaginated response for
# the 45th general election alone. Capped here for the same
# agent-facing-compactness reason SEARCH_ROWS_MAX/DATASTORE_ROWS_MAX are
# capped elsewhere in this project (see the CRA row in docs/ROADMAP.md) -- a
# caller should narrow with last_name/party_id/province_id rather than
# pull the full roster through this tool.
CANDIDATE_SEARCH_MAX = 300

# --- Contributions search (WPF "Search for Contributions", /CCS/) ---------------------
# Everything below was read from the live form and its answers on 2026-11-28/29; see
# contributions.py's docstring for the request sequence.
CONTRIBUTIONS_URLS = {
    "en": "https://www.elections.ca/WPAPPS/WPF/EN/CCS",
    "fr": "https://www.elections.ca/WPAPPS/WPF/FR/CCS",
}
# The value of the form's submit button, as each language's page writes it.
CONTRIBUTIONS_FIND_BUTTON = {"en": "Search", "fr": "Rechercher"}
# "Political Entity" list (EntityTypeIds); "all" ticks the form's "Select All" box.
CONTRIBUTION_ENTITY_TYPES: dict[str, str] = {
    "candidates": "1",
    "leadership_contestants": "2",
    "nomination_contestants": "3",
    "registered_associations": "5",
    "registered_parties": "6",
}
# "Type of Contributor" list (SelectedContribClassIds).
CONTRIBUTOR_TYPES: dict[str, str] = {
    "individuals": "1",
    "corporations": "2",
    "trade_unions": "3",
    "unincorporated_associations": "4",
    "governments": "5",
}
# "Type of Contribution" radio (ValueType).
CONTRIBUTION_KINDS: dict[str, str] = {"all": "3", "monetary": "1", "non_monetary": "2"}
# "Province/Territory" list (SelectedProvinceId), keyed by the two-letter code the
# export's Province column uses.
CONTRIBUTION_PROVINCE_IDS: dict[str, str] = {
    "NL": "10",
    "PE": "11",
    "NS": "12",
    "NB": "13",
    "QC": "24",
    "ON": "35",
    "MB": "46",
    "SK": "47",
    "AB": "48",
    "BC": "59",
    "YT": "60",
    "NT": "61",
    "NU": "62",
}
# The export always carries every row of a search (12,491 rows were 7.3 MB of JSON and
# took 12 s on 2026-11-29, about 590 bytes a row), so a search is read only when the
# portal's own count is at most this many rows (about 6 MB); a wider one is refused
# before any download. This is this module's limit, not the portal's.
CONTRIBUTIONS_MAX_ROWS = 10_000
CONTRIBUTIONS_PAGE_MAX = 200
CONTRIBUTIONS_GROUPS_MAX = 200
# This many days (a leap year counted from both ends) is the longest window one search
# may span unless a candidate's name or a party is given: those two reach the portal and
# narrow the search to a recipient, while a contributor name alone is the open-ended
# question the window bounds, and a longer window is a way to read the register in bulk.
# This is this module's rule, not the portal's.
CONTRIBUTIONS_MAX_SPAN_DAYS = 366
# A search with only a name took 14.5 s and one with only an entity type did not answer
# in 30 s, so this flow waits longer than the module's other requests.
CONTRIBUTIONS_TIMEOUT_SECONDS = 90.0
