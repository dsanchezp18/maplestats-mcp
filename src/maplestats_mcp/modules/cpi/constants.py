"""Tables, member ids and the categories of the cpi_ tool.

Member ids were read from the three tables' metadata on 2026-12-24. The index and weight
tables number the same product differently, by an offset that is not constant, so both ids
are written out where both are used.
"""

from __future__ import annotations

from dataclasses import dataclass

INDEX_TABLE = 18100004
WEIGHT_TABLE = 18100007
SPENDING_TABLE = 11100225
# Fixed, not "the latest": the checks below were made on this year's purchases, and a new
# survey can renumber its categories.
SURVEY_YEAR = "2023"

ALL_ITEMS = 2  # product member of INDEX_TABLE
CANADA_INDEX = 2  # geography member of INDEX_TABLE
# Months asked for: the survey year, the history a caller can ask for and the year before it.
INDEX_MONTHS = 120
MAX_TREND_MONTHS = 60

# Household tenure members of SPENDING_TABLE.
TENURE = {"all": 1, "owner_with_mortgage": 3, "owner_without_mortgage": 4, "renter": 5}
HOUSEHOLDS: dict[str, dict[str, str]] = {
    "all": {"en": "All households", "fr": "Tous les ménages"},
    "renter": {"en": "Renters", "fr": "Locataires"},
    "owner_with_mortgage": {
        "en": "Owners with a mortgage",
        "fr": "Propriétaires avec prêt hypothécaire",
    },
    "owner_without_mortgage": {
        "en": "Owners without a mortgage",
        "fr": "Propriétaires sans prêt hypothécaire",
    },
}
# Spending members used on their own.
RENT_PAID = 53
MORTGAGE_PAID = 57
# Weight members at basket reference period prices: rent, mortgage interest, replacement cost.
# Spending members Statistics Canada has no series for, by tenure. Any other missing one is a
# failed read, which would silently lower the basket.
NO_SERIES: dict[str, tuple[int, ...]] = {"owner_without_mortgage": (65,)}
# Mortgage interest over mortgage payments, all lenders, 2023: 372.3 of 576.2 billion dollars
# (table 11-10-0065-01, members 20 and 14). The CPI weights imply less; both are shown.
NATIONAL_INTEREST_SHARE = 0.646
WEIGHT_RENT, WEIGHT_INTEREST, WEIGHT_REPLACEMENT = 80, 84, 85


@dataclass(frozen=True)
class Category:
    key: str
    en: str
    fr: str
    index_id: int
    # Members of SPENDING_TABLE added and taken away. Empty for the two that are estimated.
    add: tuple[int, ...] = ()
    subtract: tuple[int, ...] = ()
    hint_en: str = ""
    hint_fr: str = ""


CATEGORIES: tuple[Category, ...] = (
    Category("groceries", "Groceries", "Épicerie", 4, (4, 364)),
    Category("restaurants", "Restaurants", "Restaurants", 75, (5,)),
    Category(
        "rent",
        "Rent and tenant costs",
        "Loyer et frais de locataire",
        80,
        (8,),
    ),
    Category(
        "mortgage_interest",
        "Mortgage interest",
        "Intérêts hypothécaires",
        85,
        hint_en="The interest only. The part that repays the loan is not in the CPI.",
        hint_fr="Les intérêts seulement. La part qui rembourse le prêt n'est pas dans l'IPC.",
    ),
    Category(
        "home_replacement",
        "Wear of the home (replacement cost)",
        "Coût de remplacement par le propriétaire (dépréciation)",
        86,
        hint_en="Statistics Canada's homeowners' replacement cost: not a bill, an estimate.",
        hint_fr="L'usure du logement selon Statistique Canada : une estimation, et non une "
        "facture.",
    ),
    Category("property_tax", "Property tax", "Impôt foncier", 87, (60,)),
    Category(
        "home_insurance",
        "Home and mortgage insurance",
        "Assurances habitation et hypothécaire",
        88,
        (61, 65),
    ),
    Category("home_repairs", "Home repairs", "Réparations du logement", 89, (58,)),
    Category(
        "other_owner_costs",
        "Selling costs, condo fees, other",
        "Frais de vente, de copropriété et autres",
        90,
        (59, 62),
        (65,),
        hint_en="This price index follows house prices more than condo fees.",
        hint_fr="Cet indice suit davantage le prix des maisons que les frais de copropriété.",
    ),
    Category("utilities", "Water, fuel, electricity", "Eau, combustibles, électricité", 91, (10,)),
    Category(
        "household_operations",
        "Phone, internet, child care, household",
        "Téléphone, Internet, garde d'enfants, ménage",
        97,
        (12, 290),
    ),
    Category(
        "furnishings", "Furniture and appliances", "Ameublement et articles ménagers", 116, (14,)
    ),
    Category("clothing", "Clothing and footwear", "Vêtements et chaussures", 139, (18,)),
    Category(
        "private_transport",
        "Car: purchase, gas, insurance, repairs",
        "Voiture : achat, essence, assurance, réparations",
        177,
        (24,),
    ),
    Category(
        "public_transport",
        "Transit, flights, taxis",
        "Transport en commun, avion, taxi",
        194,
        (25,),
    ),
    Category("health_care", "Health care", "Soins de santé", 202, (27,)),
    Category("personal_care", "Personal care", "Soins personnels", 212, (29,)),
    Category("recreation", "Recreation and travel", "Loisirs et voyages", 220, (30, 80)),
    Category("education_reading", "Education and reading", "Formation et lecture", 247, (35, 36)),
    Category(
        "alcohol_tobacco_cannabis",
        "Alcohol, tobacco, cannabis",
        "Alcool, tabac, cannabis",
        256,
        (359,),
    ),
)
BY_KEY = {c.key: c for c in CATEGORIES}
OWNER_KEYS = (
    "mortgage_interest",
    "home_replacement",
    "property_tax",
    "home_insurance",
    "home_repairs",
    "other_owner_costs",
)
# Categories a kind of household has none of, so a missing survey figure is not a gap.
NONE_OF: dict[str, tuple[str, ...]] = {
    "all": (),
    "renter": OWNER_KEYS,
    "owner_with_mortgage": ("rent",),
    "owner_without_mortgage": ("rent", "mortgage_interest"),
}
# The estimate for all households less the official CPI, in points, by month from January
# 2023 to November 2026 (checked on 2026-12-24): the mean of each year, and the largest gap.
CHECKED_MEAN_GAPS = {"2023": 0.38, "2024": 0.30, "2025": 0.07, "2026": 0.02}
CHECKED_MAX_GAP = 0.5
