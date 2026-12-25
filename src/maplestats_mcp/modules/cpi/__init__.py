"""cpi_: inflation for a kind of household, or for the user's own spending.

An estimate by MapleStats, not a data source: the CPI components (18-10-0004), the basket
weights (18-10-0007) and the Survey of Household Spending by tenure (11-10-0225) are read
through the StatCan WDS client, and the formula comes back with the result.
"""

MODULE_NAME = "cpi"
MODULE_DESCRIPTION = (
    "Inflation for a kind of household (renters, owners with or without a mortgage) or for "
    "the user's own spending by category, beside Statistics Canada's official CPI: 12-month "
    "rate, what each category adds, monthly history and the formula. A MapleStats estimate "
    "for Canada, not an official statistic."
)
MODULE_DESCRIPTION_FR = (
    "Inflation d'un type de ménage (locataires, propriétaires avec ou sans prêt hypothécaire) "
    "ou de vos propres dépenses par catégorie, à côté de l'IPC officiel de Statistique "
    "Canada : taux sur 12 mois, apport de chaque catégorie, historique mensuel et formule. "
    "Estimation de MapleStats pour le Canada, et non une statistique officielle."
)
