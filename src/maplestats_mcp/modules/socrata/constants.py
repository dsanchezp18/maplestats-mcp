"""Constants for every Socrata (SODA) portal this server covers.

Every portal below was verified live 2026-09-18 to run the identical
cross-domain discovery API, per-domain Views API, and SODA row-query
API, so one client serves all of them. Each keeps its own rate-limit
bucket (`socrata-<key>`). All are Canadian except `bts` (added
2026-11-29), a United States federal portal kept for its counts of
crossings at the land border.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Portal:
    domain: str
    name_en: str
    name_fr: str
    bilingual_content: bool = False
    note: str | None = None
    # One sentence added to the provenance caveats of every result for this portal. The
    # `note` is the long text of socrata_list_portals and too long to repeat on each
    # result; without this a rows or dataset result for a foreign portal reads like a
    # Canadian one (the portal key is the only hint, and a reader of the rows never sees
    # list_portals).
    caveat: str | None = None


PORTALS: dict[str, Portal] = {
    "ns": Portal(
        "data.novascotia.ca", "Open Data Nova Scotia", "Données ouvertes de la Nouvelle-Écosse"
    ),
    "nb": Portal(
        "gnb.socrata.com",
        "Government of New Brunswick Open Data",
        "Données ouvertes du gouvernement du Nouveau-Brunswick",
        bilingual_content=True,
    ),
    "calgary": Portal(
        "data.calgary.ca", "City of Calgary Open Data", "Données ouvertes de la Ville de Calgary"
    ),
    "edmonton": Portal(
        "data.edmonton.ca", "City of Edmonton Open Data", "Données ouvertes de la Ville d'Edmonton"
    ),
    "winnipeg": Portal(
        "data.winnipeg.ca", "City of Winnipeg Open Data", "Données ouvertes de la Ville de Winnipeg"
    ),
    # Checked live 2026-11-29: the discovery, Views and SODA APIs answer with no
    # app token (12 requests in a row, all HTTP 200); robots.txt is the same
    # Socrata default as the Canadian portals (Crawl-delay 1, /api/views and
    # /resource not disallowed). TransBorder Freight Data (kijm-95mr) is a
    # "story" page with no columns: its rows answer HTTP 403 "no row or column
    # access to non-tabular tables", so it is named in the note as not readable.
    "bts": Portal(
        "data.bts.gov",
        "U.S. Bureau of Transportation Statistics Open Data",
        "Données ouvertes du Bureau of Transportation Statistics des États-Unis",
        note=(
            "United States federal portal, not a Canadian source: kept for cross-border "
            "comparison. 153 datasets confirmed live 2026-11-29. Border Crossing Entry Data "
            "(keg4-3bc2) counts inbound crossings into the United States by port, month and "
            "measure (trucks, trains, buses, personal vehicles, passengers, pedestrians) from "
            "1996-01; filter border='US-Canada Border'. Counted by U.S. Customs and Border "
            "Protection, entries into the United States only. Monthly Transportation Statistics "
            "(crem-w557) holds national monthly totals, including TransBorder freight with Canada. TransBorder "
            "Freight Data (kijm-95mr) is a page of links, not a table: its rows cannot be "
            "queried. Licence metadata on these datasets: Public Domain (U.S. Government work, "
            "https://www.usa.gov/government-works); check each dataset's license_name."
        ),
        caveat=(
            "United States source, not a Canadian one (U.S. Bureau of Transportation "
            "Statistics). Its border crossing counts (Border Crossing Entry Data, keg4-3bc2, "
            "from U.S. Customs and Border Protection) are entries into the United States only, "
            "never crossings into Canada."
        ),
    ),
}

# French text of each portal's `note`, for lang="fr". A unit test checks that
# every portal with a note has one here.
NOTES_FR: dict[str, str] = {
    "bts": (
        "Portail fédéral des États-Unis, et non une source canadienne : retenu pour la "
        "comparaison transfrontalière. 153 jeux de données confirmés le 2026-11-29. Border "
        "Crossing Entry Data (keg4-3bc2) compte les entrées aux États-Unis par point d'entrée, "
        "mois et mesure (camions, trains, autobus, véhicules personnels, passagers, piétons) "
        "depuis 1996-01 ; filtrez border='US-Canada Border'. Comptages du U.S. Customs and "
        "Border Protection, entrées aux États-Unis seulement. Monthly Transportation Statistics "
        "(crem-w557) donne des totaux nationaux mensuels, dont le fret TransBorder avec le Canada. "
        "TransBorder Freight Data (kijm-95mr) est une page de liens et non un tableau : ses "
        "lignes ne peuvent pas être interrogées. Licence indiquée pour ces jeux de données : "
        "domaine public (œuvre du gouvernement des États-Unis, "
        "https://www.usa.gov/government-works) ; vérifiez le license_name de chaque jeu de "
        "données. Contenu en anglais seulement."
    ),
}

# French text of each portal's `caveat`, for lang="fr". A unit test checks that every
# portal with a caveat has one here.
CAVEATS_FR: dict[str, str] = {
    "bts": (
        "Source des États-Unis, et non canadienne (Bureau of Transportation Statistics). Ses "
        "comptages de passages à la frontière (Border Crossing Entry Data, keg4-3bc2, du U.S. "
        "Customs and Border Protection) ne portent que sur les entrées aux États-Unis, jamais "
        "sur les passages vers le Canada."
    ),
}

RATE_LIMIT_PER_SECOND = 2.0
RATE_LIMIT_CAPACITY = 5.0

CACHE_TTL_SEARCH_SECONDS = 10 * 60
CACHE_TTL_DATASET_SECONDS = 60 * 60
CACHE_TTL_ROWS_SECONDS = 5 * 60
CACHE_TTL_FACET_SECONDS = 24 * 60 * 60

SEARCH_LIMIT_DEFAULT = 10
SEARCH_LIMIT_MAX = 100
ROWS_LIMIT_DEFAULT = 10
ROWS_LIMIT_MAX = 1000
DESCRIPTION_EXCERPT_LENGTH = 300
