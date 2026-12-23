"""Constants for the GLEIF LEI module. Codes and limits read live on 2026-12-23."""

from __future__ import annotations

BASE_URL = "https://api.gleif.org/api/v1"
SOURCE = "gleif"
TERMS_URL = "https://www.gleif.org/en/meta/lei-data-terms-of-use/"

# GLEIF's API documentation (api.gleif.org/docs, "Terms & Conditions"): "Rate limiting is
# currently set at 60 requests, per minute, per user, for all users." A bucket of 5 refilled
# at 0.75 a second sends at most 50 requests in any minute.
RATE_LIMIT_SOURCE = "gleif"
RATE_LIMIT_PER_SECOND = 0.75
RATE_LIMIT_CAPACITY = 5.0

# The Golden Copy behind the API was published at 08:00 UTC on the day checked.
CACHE_TTL_SECONDS = 6 * 60 * 60

MAX_SEARCH_LIMIT = 50
# The API refuses a page[size] above 200, and a page[number] * page[size] above 10,000.
MAX_CHILDREN_LIMIT = 200
MAX_RESULT_WINDOW = 10_000

# A sole proprietor is a person in business under their own name (114 Canadian records).
SOLE_PROPRIETOR = "SOLE_PROPRIETOR"

FEDERAL_REGISTRY = "RA000072"
NO_REGISTRY = "RA999999"

# Canadian entries of /registration-authorities, English and French names.
REGISTRIES: dict[str, tuple[str, str]] = {
    "RA000072": ("Corporations Canada (federal)", "Corporations Canada (fédéral)"),
    "RA000073": ("Alberta corporate registry", "Registre des sociétés de l'Alberta"),
    "RA000074": (
        "British Columbia corporate registry",
        "Registre des sociétés de la Colombie-Britannique",
    ),
    "RA000075": ("Manitoba Companies Office", "Office des compagnies du Manitoba"),
    "RA000076": (
        "New Brunswick corporate registry",
        "Registre corporatif du Nouveau-Brunswick",
    ),
    "RA000077": (
        "Newfoundland and Labrador registry of companies",
        "Registre des sociétés de Terre-Neuve-et-Labrador",
    ),
    "RA000078": (
        "Nova Scotia Registry of Joint Stock Companies",
        "Registre des sociétés de la Nouvelle-Écosse",
    ),
    "RA000079": ("Ontario corporate registry", "Registre des entreprises de l'Ontario"),
    "RA000080": (
        "Prince Edward Island corporate and business names registry",
        "Registre des entreprises de l'Île-du-Prince-Édouard",
    ),
    "RA000081": ("Quebec enterprise register", "Registraire des entreprises du Québec"),
    "RA000082": (
        "Saskatchewan corporate registry",
        "Registre des sociétés de la Saskatchewan",
    ),
    "RA000083": (
        "Northwest Territories corporate registries",
        "Registre des sociétés des Territoires du Nord-Ouest",
    ),
    "RA000084": ("Nunavut corporate registries", "Registre des sociétés du Nunavut"),
    "RA000085": ("Yukon corporate registry", "Registre des sociétés du Yukon"),
    "RA000830": (
        "SEDAR, Canadian Securities Administrators",
        "SEDAR, Autorités canadiennes en valeurs mobilières",
    ),
    "RA000831": (
        "Office of the Superintendent of Financial Institutions",
        "Bureau du surintendant des institutions financières",
    ),
    "RA001121": (
        "Canada Revenue Agency list of charities",
        "Liste des organismes de bienfaisance de l'Agence du revenu du Canada",
    ),
    NO_REGISTRY: ("No registry available for this entity", "Aucun registre pour cette entité"),
}

PROVINCES: dict[str, tuple[str, ...]] = {
    "AB": ("alberta",),
    "BC": ("british columbia", "colombie-britannique", "cb", "c.-b."),
    "MB": ("manitoba",),
    "NB": ("new brunswick", "nouveau-brunswick"),
    "NL": ("newfoundland and labrador", "terre-neuve-et-labrador", "newfoundland"),
    "NS": ("nova scotia", "nouvelle-ecosse"),
    "NT": ("northwest territories", "territoires du nord-ouest"),
    "NU": ("nunavut",),
    "ON": ("ontario",),
    "PE": ("prince edward island", "ile-du-prince-edouard", "pei"),
    "QC": ("quebec",),
    "SK": ("saskatchewan",),
    "YT": ("yukon",),
}

_NON_PUBLIC = (
    (
        "A parent may exist, but the entity says the relationship is not public (legal or "
        "contractual obstacles, harm from disclosure, or consent not obtained)."
    ),
    (
        "Une société mère peut exister, mais l'entité déclare que la relation n'est pas publique "
        "(obstacles juridiques ou contractuels, préjudice en cas de divulgation ou consentement "
        "non obtenu)."
    ),
)
# Reasons an entity may give for naming no parent. Meanings follow GLEIF's Reporting Exception
# ontology (gleif.org/ontology/v1.0/ReportingException) and the ROC statement of 2022-01-07,
# which folded the five older codes into NON_PUBLIC. The API spells one DISCOLSURE_DETRIMENTAL.
EXCEPTIONS: dict[str, tuple[str, str]] = {
    "NO_KNOWN_PERSON": (
        (
            "The entity reports no parent under the accounting consolidation definition because no "
            "known person controls it (for example, diversified shareholding)."
        ),
        (
            "L'entité ne déclare aucune société mère au sens de la consolidation comptable parce "
            "qu'aucune personne connue ne la contrôle (par exemple, un actionnariat dispersé)."
        ),
    ),
    "NATURAL_PERSONS": (
        (
            "The entity reports no parent under the accounting consolidation definition because "
            "one or more individuals control it with no consolidating company in between. The "
            "individuals are not named."
        ),
        (
            "L'entité ne déclare aucune société mère au sens de la consolidation comptable parce "
            "qu'une ou plusieurs personnes physiques la contrôlent sans société consolidante "
            "intermédiaire. Ces personnes ne sont pas nommées."
        ),
    ),
    "NON_CONSOLIDATING": (
        (
            "The entity reports no parent under the accounting consolidation definition because "
            "the legal entities that control it do not have to prepare consolidated statements."
        ),
        (
            "L'entité ne déclare aucune société mère au sens de la consolidation comptable parce "
            "que les entités juridiques qui la contrôlent n'ont pas à produire d'états consolidés."
        ),
    ),
    "NO_LEI": (
        "A parent exists but has no LEI and does not consent to obtain one, so it is not named.",
        (
            "Une société mère existe, mais elle n'a pas de LEI et ne consent pas à en obtenir un ; "
            "elle n'est donc pas nommée."
        ),
    ),
    "NON_PUBLIC": _NON_PUBLIC,
    "BINDING_LEGAL_COMMITMENTS": _NON_PUBLIC,
    "LEGAL_OBSTACLES": _NON_PUBLIC,
    "CONSENT_NOT_OBTAINED": _NON_PUBLIC,
    "DETRIMENT_NOT_EXCLUDED": _NON_PUBLIC,
    "DISCLOSURE_DETRIMENTAL": _NON_PUBLIC,
    "DISCOLSURE_DETRIMENTAL": _NON_PUBLIC,
}
