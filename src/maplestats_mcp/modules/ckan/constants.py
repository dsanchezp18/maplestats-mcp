"""Constants for every Canadian CKAN open-data portal this server covers.

Every portal below runs the stock CKAN Action API 3, so one client
serves all of them. What genuinely differs per portal was confirmed
live against each deployment when it was first added (2026-09) and is
recorded here as data rather than as ten copies of the client:

- federal: bilingual `_translated` dicts and `_fra` license fields; no
  tags or groups at all (tag_list/group_list return `[]`); subject
  terms live in the bilingual `keywords` field instead. Its own schema
  fields (update frequency, publication and coverage dates, publisher
  at publication, subject) are bare {"en", "fr"} dicts or codes.
- on: bilingual `_translated` dicts; Ontario-specific metadata
  (access level, current-as-of date, geographic coverage).
- bc: English-only; `organization_list(all_fields=True)` returns 25 per
  call (true of every CKAN, so rosters are paged) and
  `group_list(all_fields=True)` returns 403 anonymously, so
  both rosters come from package_search facets; some string fields are
  the literal "null".
- qc, montreal: French-only content; montreal ignores an unknown sort
  field and returns 409 for a malformed fq.
- toronto: English-only; curated `excerpt`, no groups; package id and
  name differ; 404 bodies are HTML, not a CKAN envelope.
- yt: English-only content under bilingual site chrome; no DataStore
  extension (`datastore_search` answers "Action name not known").
- ab: English-only; its DataStore answers HTTP 500 for every resource,
  so row queries are disabled.
- nt, regina: English-only, standard CKAN.
- niagara: English-only, CKAN 2.9 behind Cloudflare. Answered 20 of 20
  API calls with JSON on 2026-11-08 after a Cloudflare challenge on
  2026-11-03. Package id and name differ; its one group ("key-thing")
  holds no datasets, so groups are off. Most files sit on the member
  municipalities' ArcGIS Hub sites, read through `arcgis_hub_*`.

Each portal keeps its own rate-limit bucket (`ckan-<key>`) so a burst
against one catalogue never throttles another.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from maplestats_mcp import config

OrganizationSource = Literal["all_fields", "facet"]
GroupSource = Literal["all_fields", "facet", "none"]


@dataclass(frozen=True)
class Portal:
    base_url: str
    name_en: str
    name_fr: str
    # Landing-page templates take {lang} and {id}; {id} is the package
    # `name` when `landing_uses_name`, else its UUID.
    dataset_url: str
    organization_url: str
    group_url: str | None = None
    content_language: Literal["bilingual", "en", "fr"] = "en"
    landing_uses_name: bool = False
    rate_per_second: float = 2.0
    rate_capacity: float = 5.0
    # Seconds per request attempt; raise it only for a portal measured slow.
    timeout_seconds: float = 30.0
    organizations: OrganizationSource = "all_fields"
    groups: GroupSource = "all_fields"
    has_tags: bool = True
    has_datastore: bool = True
    # datastore_search_sql answers anonymous SELECTs (checked 2026-12-05: BC, Québec,
    # NWT, Montréal and Niagara do; federal and Regina do not know the action;
    # Ontario's and Toronto's front ends answer it with an HTML error page). Montréal's
    # front end drops a GET whose `sql` holds double quotes, so it is always POSTed.
    # Without it ckan_datastore_aggregate pages through datastore_search instead.
    has_datastore_sql: bool = False
    # Portal-specific package/resource fields surfaced under `extras`,
    # each read through `<field>_translated` when the portal has one.
    extra_fields: tuple[str, ...] = ()
    resource_extra_fields: tuple[str, ...] = ()
    note: str | None = None
    note_fr: str | None = None
    # File reader (ckan_describe_resource / ckan_read_resource). `file_hosts`
    # are exact hosts or "*.suffix" patterns a resource URL and every
    # redirect target must match. `request_interval_seconds` paces the
    # resource_show and package_show calls the reader makes; downloads use
    # `download_delay_seconds`. `shared_bucket` reuses another module's
    # bucket so two tools over one site cannot double its pace.
    file_hosts: tuple[str, ...] = ()
    request_interval_seconds: float = 10.0
    download_delay_seconds: float = 1.0
    shared_bucket: str | None = None
    # Set when the file reader must not read this portal's files (the reason is
    # given to the caller); the catalogue and DataStore tools still work.
    file_reader_off_reason: str | None = None
    file_reader_off_reason_fr: str | None = None


# CanadaBuys (PSPC procurement) is not part of MapleStats. Its module was removed on
# 2026-10-03 (its terms rule out automated access), and canadabuys.canada.ca's robots.txt
# reads `User-agent: *` / `Disallow: /` (checked 2026-11-24). The generic CKAN reader still
# reached its files through the federal portal's "*.canada.ca" rule, so on 2026-11-24 the
# owner had it shut out entirely: these hosts (and their subdomains, such as
# sosa.canadabuys.canada.ca) are never read, and the federal portal's CanadaBuys datasets
# are left out of searches and refused by id, including their copies on PSPC's
# donnees-data.tpsgc-pwgsc.gc.ca. Ids confirmed with package_search q=canadabuys that day.
EXCLUDED_HOSTS: tuple[str, ...] = ("canadabuys.canada.ca", "achatscanada.canada.ca")
EXCLUDED_DATASETS: dict[str, frozenset[str]] = {
    "federal": frozenset(
        {
            "4fe645a1-ffcd-40c1-9385-2c771be956a4",  # CanadaBuys contract history
            "a1acb126-9ce8-40a9-b889-5da2b1dd20cb",  # CanadaBuys award notices
            "6abd20d4-7a1c-4b38-baa2-9525d0bb2fd2",  # CanadaBuys tender notices
            "53753f06-8b28-42d7-89f7-04cd014323b0",  # Archived, contract history
            "ffd38960-1853-4c19-ba26-e50bea2cb2d5",  # Archived, tender notices
            "f5c8a5a0-354d-455a-99ab-8276aa38032e",  # Standing Offers and Supply Arrangements
        }
    ),
}
EXCLUDED_REASON = (
    "CanadaBuys procurement data are not available through MapleStats: the publisher's "
    "terms and robots.txt rule out automated access. Federal contracts over $10,000 are in "
    "disclosure_search_contracts."
)
EXCLUDED_REASON_FR = (
    "Les données d'approvisionnement d'AchatsCanada ne sont pas offertes par MapleStats : "
    "les conditions et le robots.txt de l'éditeur excluent l'accès automatisé. Les contrats "
    "fédéraux de plus de 10 000 $ se trouvent dans disclosure_search_contracts."
)


PORTALS: dict[str, Portal] = {
    "federal": Portal(
        base_url="https://open.canada.ca/data/api/3/action/",
        name_en="Government of Canada Open Data (open.canada.ca)",
        name_fr="Portail du gouvernement ouvert (ouvert.canada.ca)",
        dataset_url="https://open.canada.ca/data/{lang}/dataset/{id}",
        organization_url="https://open.canada.ca/data/{lang}/organization/{id}",
        content_language="bilingual",
        groups="none",
        has_tags=False,
        # open.canada.ca's own schema fields (ckanext-canada), confirmed live in
        # package_show on 2026-11-09. Several are bare {"en", "fr"} dicts with no
        # `_translated` twin; `frequency` is an ISO 8601 code (FREQUENCY_LABELS).
        extra_fields=(
            "frequency",
            "date_published",
            "date_modified",
            "portal_release_date",
            "time_period_coverage_start",
            "time_period_coverage_end",
            "org_title_at_publication",
            "jurisdiction",
            "subject",
            "audience",
            "collection",
            "data_series_name",
            "data_series_issue_identification",
            "program_page_url",
            "maintainer_email",
        ),
        resource_extra_fields=("date_published",),
        note=(
            "~48,000 federal datasets, including CRA, OSFI, Health Canada, ESDC, "
            "CRTC and Elections Canada data. No tags or groups; subject terms are "
            "in each dataset's bilingual `keywords`. Full-text DataStore `query` "
            "is rejected on resources over 100,000 rows; use `filters` instead."
        ),
        note_fr=(
            "Environ 48 000 jeux de données fédéraux, dont ceux de l'ARC, du BSIF, "
            "de Santé Canada, d'EDSC, du CRTC et d'Élections Canada. Aucun mot-clé "
            "ni groupe CKAN : les thèmes figurent dans le champ bilingue `keywords`. "
            "La recherche plein texte DataStore (`query`) est refusée au-delà de "
            "100 000 lignes ; utilisez plutôt `filters`."
        ),
        file_hosts=(
            "open.canada.ca",
            "opencanada.blob.core.windows.net",
            "*.gc.ca",
            "*.canada.ca",
        ),
        request_interval_seconds=20.0,
    ),
    "on": Portal(
        base_url="https://data.ontario.ca/api/3/action/",
        name_en="Ontario Data Catalogue (data.ontario.ca)",
        name_fr="Catalogue de données de l'Ontario (data.ontario.ca)",
        dataset_url="https://data.ontario.ca/{lang}/dataset/{id}",
        organization_url="https://data.ontario.ca/{lang}/organization/{id}",
        group_url="https://data.ontario.ca/{lang}/group/{id}",
        content_language="bilingual",
        extra_fields=(
            "access_level",
            "current_as_of",
            "geographic_coverage",
            "geographic_granularity",
            "update_frequency",
            "author",
            "maintainer",
            "maintainer_branch",
            "maintainer_email",
        ),
        resource_extra_fields=("data_last_updated", "data_range_start", "data_range_end"),
        file_hosts=("data.ontario.ca", "files.ontario.ca", "*.gov.on.ca"),
    ),
    "bc": Portal(
        base_url="https://catalogue.data.gov.bc.ca/api/3/action/",
        has_datastore_sql=True,
        name_en="BC Data Catalogue (catalogue.data.gov.bc.ca)",
        name_fr="Catalogue de données de la Colombie-Britannique",
        dataset_url="https://catalogue.data.gov.bc.ca/dataset/{id}",
        organization_url="https://catalogue.data.gov.bc.ca/organization/{id}",
        group_url="https://catalogue.data.gov.bc.ca/group/{id}",
        organizations="facet",
        groups="facet",
        resource_extra_fields=("resource_storage_location", "object_name"),
        note=(
            "Organization and group rosters list only publishers/groups with at "
            "least one dataset (built from search facets)."
        ),
        note_fr=(
            "Les listes d'organisations et de groupes ne comprennent que ceux qui "
            "ont au moins un jeu de données (construites à partir des facettes)."
        ),
        file_hosts=("catalogue.data.gov.bc.ca", "*.gov.bc.ca"),
    ),
    "ab": Portal(
        base_url="https://open.alberta.ca/api/3/action/",
        name_en="Open Alberta (open.alberta.ca)",
        name_fr="Données ouvertes de l'Alberta (open.alberta.ca)",
        dataset_url="https://open.alberta.ca/dataset/{id}",
        organization_url="https://open.alberta.ca/organization/{id}",
        groups="none",
        has_datastore=False,
        extra_fields=(
            "creator",
            "contact",
            "contact_email",
            "createdate",
            "issuedate",
            "updatefrequency",
            "language",
            "subject",
            "subject1",
            "subject2",
            "subject3",
            "subject4",
            "subject5",
            "subject6",
        ),
        note=(
            "DataStore is broken portal-side: datastore_search and datastore_info "
            "return HTTP 500 for every resource sampled (15 of 15, rechecked "
            "2026-09-23), so row queries are disabled; download resource URLs instead."
        ),
        note_fr=(
            "Le DataStore est défaillant du côté du portail : datastore_search et "
            "datastore_info renvoient une erreur HTTP 500 pour chaque ressource "
            "vérifiée (15 sur 15, en septembre 2026) ; les requêtes de lignes sont "
            "donc désactivées. Téléchargez plutôt les ressources."
        ),
        file_hosts=("open.alberta.ca",),
        download_delay_seconds=10.0,
        shared_bucket="ab-opendata",
    ),
    "qc": Portal(
        base_url="https://www.donneesquebec.ca/recherche/api/3/action/",
        has_datastore_sql=True,
        name_en="Données Québec (donneesquebec.ca)",
        name_fr="Données Québec (donneesquebec.ca)",
        dataset_url="https://www.donneesquebec.ca/recherche/dataset/{id}",
        organization_url="https://www.donneesquebec.ca/recherche/organization/{id}",
        group_url="https://www.donneesquebec.ca/recherche/group/{id}",
        content_language="fr",
        landing_uses_name=True,
        rate_per_second=1.0,
        rate_capacity=3.0,
        # organization_list takes 15-21 s for a 3 KB answer (measured
        # 2026-09-26, every attempt); at 30 s all three attempts timed out
        # in a live smoke run, so this portal gets twice the default.
        timeout_seconds=60.0,
        extra_fields=("language", "update_frequency", "spatial_data", "methodologie", "temporal"),
        note="Provincial and municipal Quebec datasets; content is in French.",
        note_fr="Jeux de données provinciaux et municipaux du Québec, en français.",
        file_hosts=(
            "www.donneesquebec.ca",
            "donnees.montreal.ca",
            "montreal-prod.storage.googleapis.com",
            "stqc380donopppdtce01.blob.core.windows.net",
            "*.gouv.qc.ca",
            "donneesouvertes.affmunqc.net",
        ),
    ),
    "nt": Portal(
        base_url="https://opendata.gov.nt.ca/api/3/action/",
        has_datastore_sql=True,
        name_en="Northwest Territories Open Data (opendata.gov.nt.ca)",
        name_fr="Données ouvertes des Territoires du Nord-Ouest (opendata.gov.nt.ca)",
        dataset_url="https://opendata.gov.nt.ca/dataset/{id}",
        organization_url="https://opendata.gov.nt.ca/organization/{id}",
        group_url="https://opendata.gov.nt.ca/group/{id}",
        rate_per_second=1.0,
        rate_capacity=3.0,
        extra_fields=("geographic_range", "source", "topic", "update_frequency"),
        file_hosts=("opendata.gov.nt.ca", "*.gov.nt.ca"),
    ),
    "yt": Portal(
        base_url="https://open.yukon.ca/api/3/action/",
        name_en="Yukon Open Data (open.yukon.ca)",
        name_fr="Données ouvertes du Yukon (open.yukon.ca)",
        dataset_url="https://open.yukon.ca/{lang}/dataset/{id}",
        organization_url="https://open.yukon.ca/{lang}/organization/{id}",
        group_url="https://open.yukon.ca/{lang}/group/{id}",
        rate_per_second=1.0,
        rate_capacity=3.0,
        has_datastore=False,
        extra_fields=("custodian", "update_frequency", "homepage_url"),
        note="No DataStore extension: row-level queries are unavailable.",
        note_fr="Aucune extension DataStore : pas de requêtes au niveau des lignes.",
        file_hosts=("open.yukon.ca",),
    ),
    "montreal": Portal(
        base_url="https://donnees.montreal.ca/api/3/action/",
        has_datastore_sql=True,
        name_en="City of Montreal Open Data (donnees.montreal.ca)",
        name_fr="Données ouvertes de la Ville de Montréal (donnees.montreal.ca)",
        dataset_url="https://donnees.montreal.ca/{lang}/dataset/{id}",
        organization_url="https://donnees.montreal.ca/{lang}/organization/{id}",
        group_url="https://donnees.montreal.ca/{lang}/group/{id}",
        content_language="fr",
        landing_uses_name=True,
        extra_fields=("update_frequency",),
        note="Content is in French; an unknown `sort` field is silently ignored.",
        note_fr="Contenu en français ; un champ `sort` inconnu est ignoré sans erreur.",
        file_hosts=("donnees.montreal.ca", "montreal-prod.storage.googleapis.com"),
    ),
    "toronto": Portal(
        base_url="https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/",
        name_en="City of Toronto Open Data (open.toronto.ca)",
        name_fr="Données ouvertes de la Ville de Toronto (open.toronto.ca)",
        dataset_url="https://open.toronto.ca/dataset/{id}/",
        organization_url="https://open.toronto.ca/catalogue/?organization={id}",
        landing_uses_name=True,
        groups="none",
        extra_fields=(
            "dataset_category",
            "is_retired",
            "information_url",
            "limitations",
            "civic_issues",
            "topics",
            "refresh_rate",
            "owner_division",
            "owner_section",
            "owner_unit",
            "last_refreshed",
        ),
        resource_extra_fields=("record_count",),
        file_reader_off_reason=(
            "Toronto's CKAN robots.txt disallows /dataset/*/resource/*/download/* (the path of "
            "every file on the portal) for all automated agents, so this server does not "
            "download its files. Rows of resources with an active DataStore can be read with "
            "ckan_datastore_search, and toronto_* reads several of them as tidy tables."
        ),
        file_reader_off_reason_fr=(
            "le serveur CKAN de Toronto interdit à tous les agents automatisés le chemin "
            "/dataset/*/resource/*/download/*; ce serveur ne télécharge donc pas ses fichiers. "
            "Les lignes des ressources dont le DataStore est actif se lisent avec "
            "ckan_datastore_search, et toronto_* en présente plusieurs en tableaux ordonnés."
        ),
    ),
    "regina": Portal(
        base_url="https://openregina.ca/api/3/action/",
        name_en="City of Regina Open Data (openregina.ca)",
        name_fr="Données ouvertes de la Ville de Regina (openregina.ca)",
        dataset_url="https://openregina.ca/dataset/{id}",
        organization_url="https://openregina.ca/organization/{id}",
        group_url="https://openregina.ca/group/{id}",
        file_hosts=("openregina.ca", "0pendatafiles.blob.core.windows.net"),
    ),
    "niagara": Portal(
        base_url="https://niagaraopendata.ca/api/3/action/",
        has_datastore_sql=True,
        name_en="Niagara Open Data (niagaraopendata.ca)",
        name_fr="Données ouvertes de Niagara (niagaraopendata.ca)",
        dataset_url="https://niagaraopendata.ca/dataset/{id}",
        organization_url="https://niagaraopendata.ca/organization/{id}",
        landing_uses_name=True,
        # Fronted by Cloudflare, which challenged every request on 2026-11-03.
        rate_per_second=1.0,
        rate_capacity=3.0,
        groups="none",
        extra_fields=("geographic_coverage", "geographic_granularity", "update_frequency"),
        note=(
            "Regional catalogue of Niagara Region, its municipalities (Niagara Falls, "
            "Welland, St. Catharines, Fort Erie, Lincoln, Niagara-on-the-Lake) and Brock "
            "University: 546 datasets on 2026-11-08. Each publisher has its own Open "
            "Government Licence 2.0 (commercial use allowed with attribution); a few "
            "datasets are CC BY 4.0 or have no licence. Many resources link to the "
            "municipalities' ArcGIS Hub sites (arcgis_hub_* portals niagara_region, "
            "niagara_falls, st_catharines)."
        ),
        note_fr=(
            "Catalogue régional de la Région de Niagara, de ses municipalités (Niagara "
            "Falls, Welland, St. Catharines, Fort Erie, Lincoln, Niagara-on-the-Lake) et "
            "de l'Université Brock : 546 jeux de données le 2026-11-08, en anglais. Chaque "
            "éditeur a sa propre Open Government Licence 2.0 (usage commercial permis avec "
            "attribution) ; quelques jeux sont sous CC BY 4.0 ou sans licence. Beaucoup de "
            "ressources renvoient aux sites ArcGIS Hub des municipalités (portails "
            "arcgis_hub_* niagara_region, niagara_falls, st_catharines)."
        ),
        file_hosts=("niagaraopendata.ca",),
    ),
}

# Update-frequency codes (ISO 8601 durations plus a few words) with their English
# and French labels, as open.canada.ca's dataset schema lists them
# (scheming_dataset_schema_show, `frequency` choices, read 2026-11-09). A dataset's
# `frequency` extra gets a `frequency_label` beside it from this table.
FREQUENCY_LABELS: dict[str, tuple[str, str]] = {
    "as_needed": ("As needed", "Au besoin"),
    "continual": ("Continual", "Continue"),
    "P1D": ("Daily", "Quotidien"),
    "P0.33W": ("Three times per week", "Trois fois par semaine"),
    "P0.5W": ("Two times per week", "Deux fois par semaine"),
    "P1W": ("Weekly", "Hebdomadaire"),
    "P2W": ("Every two weeks", "Quinzomadaire"),
    "P0.5M": ("Twice monthly", "Bimensuel"),
    "P1M": ("Monthly", "Mensuel"),
    "P2M": ("Every two months", "Bimestriel"),
    "P3M": ("Quarterly", "Trimestriel"),
    "P4M": ("Every four months", "Trois fois par année"),
    "P6M": ("Twice a year", "Semestriel"),
    "P1Y": ("Annually", "Annuel"),
    "P2Y": ("Every two years", "Biennal"),
    "P3Y": ("Every three years", "Triennal"),
    "P4Y": ("Every four years", "Quadriennal"),
    "P5Y": ("Every five years", "Quinquennal"),
    "irregular": ("Irregular", "Irrégulier"),
    "not_planned": ("Not planned (no further updates)", "Non planifié (aucune mise à jour prévue)"),
    "unknown": ("Unknown", "Inconnu"),
}

CACHE_TTL_SEARCH_SECONDS = 10 * 60
CACHE_TTL_PACKAGE_SECONDS = 60 * 60
CACHE_TTL_ORGANIZATION_SECONDS = 24 * 60 * 60
CACHE_TTL_RESOURCE_SECONDS = 60 * 60
CACHE_TTL_LICENSE_SECONDS = 7 * 24 * 60 * 60
CACHE_TTL_TAG_SECONDS = 60 * 60
CACHE_TTL_GROUP_SECONDS = 24 * 60 * 60
CACHE_TTL_DATASTORE_SECONDS = 15 * 60

# package_search silently truncates `rows` above 1000 on most of these
# deployments; 100 keeps responses compact for an agent choosing what
# to open next.
# The fields in which portals state how often a dataset is updated: federal
# `frequency` (an ISO 8601 code, labelled from FREQUENCY_LABELS), `update_frequency`
# (Ontario, Québec, NWT, Yukon, Montréal, Niagara), Alberta's `updatefrequency` and
# Toronto's `refresh_rate`. A portal's `extra_fields` names the one it uses; search
# results carry it as `update_frequency` (package_search returns the same fields as
# package_show; checked live 2026-11-09 on federal, Québec, NWT, Montréal, Toronto).
FREQUENCY_FIELDS = ("frequency", "update_frequency", "updatefrequency", "refresh_rate")
# The fields in which portals name the unit inside the publisher that owns a dataset:
# Toronto's `owner_division` (every dataset is published by "City of Toronto"; the
# division is only here, checked live 2026-11-10 on dinesafe and ttc-subway-delay-data)
# Yukon's `custodian`, and Ontario's `maintainer_branch` (bilingual; `maintainer` is null
# on the same record, checked live 2026-12-26 on historical-fish-stocking-data). Search
# results carry the first one present as `owner_unit`.
OWNER_FIELDS = ("owner_division", "custodian", "maintainer_branch")

SEARCH_ROWS_DEFAULT = 10
SEARCH_ROWS_MAX = 100
NOTES_EXCERPT_LENGTH = 300

# tag_list has no server-side limit (BC returns ~7,000 tags at once), so
# an unfiltered listing is capped client-side.
TAG_LIST_MAX = 200
FACET_LIMIT = 500
# organization_list/group_list with all_fields return at most 25 per call
# (CKAN's default cap), so rosters are read in pages of that size, up to
# ROSTER_MAX entries (Open Alberta's 405 organizations, 2026-10-03, need 17).
ROSTER_PAGE = 25
ROSTER_MAX = 2000

# File reader: a file larger than this is refused (declared length) or the
# download aborted (undeclared). Cached for 2 hours inside a total byte budget.
FILE_MAX_BYTES = 40 * 1024 * 1024
FILE_CACHE_TTL_SECONDS = 2 * 60 * 60
# 50 since 2026-11-08 (was 100): a model reads every row it gets; `limit` (up to
# 1000) and `offset` page for more, and filters/columns narrow first.
FILE_ROWS_DEFAULT = 50
FILE_ROWS_MAX = 1000
# Two API calls (resource_show, package_show) make one read; the bucket holds
# both, then refills at the portal's request interval.
RESOLVE_BUCKET_CAPACITY = 2.0

# datastore_search's own cap is far higher (32,000 rows on federal).
DATASTORE_ROWS_DEFAULT = 20
DATASTORE_ROWS_MAX = 1000

# ckan_datastore_aggregate. Where a portal has no datastore_search_sql the rows are
# paged through datastore_search, DATASTORE_ROWS_MAX per request (the same per-request
# cap as above), with only the needed columns and the exact-match conditions applied
# by the portal. A table still over AGGREGATE_SCAN_MAX_ROWS after those is refused
# (the same row cap as proactive_disclosure's scans), and a scan stops after
# aggregate_scan_seconds(): a partial total would read as a whole one.
AGGREGATE_SCAN_MAX_ROWS = 100_000
AGGREGATE_SCAN_MAX_SECONDS = 60.0
AGGREGATE_GROUPS_DEFAULT = 50
AGGREGATE_GROUPS_MAX = 1000
AGGREGATE_CONDITIONS_MAX = 20

# ckan_search_pdf reads PDFs under the file reader's FILE_MAX_BYTES and within the
# parsing pool's time budget (shared/executor.py), at most PDF_MAX_PAGES pages a call
# (the 2025-26 Alberta annual report has about 170; `pages` picks a range in a longer
# file), and returns at most PDF_HITS_MAX passages.
PDF_MAX_PAGES = 600
PDF_HITS_DEFAULT = 10
PDF_HITS_MAX = 50
PDF_CONTEXT_MAX = 10


def aggregate_scan_seconds() -> float:
    """Seconds one scan may run: AGGREGATE_SCAN_MAX_SECONDS, kept 30 s under the tool timeout."""
    return min(AGGREGATE_SCAN_MAX_SECONDS, max(5.0, config.get_tool_timeout_seconds() - 30.0))
