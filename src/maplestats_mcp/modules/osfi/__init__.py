"""Office of the Superintendent of Financial Institutions (OSFI): financial returns.

OSFI publishes the returns that federally regulated banks, trust and loan companies,
foreign bank branches, insurers, fraternal benefit societies and cooperative retail
associations file, as large CSVs on open.canada.ca (organization osfi-bsif, up to
1.2 GB each). This module reads them only through the portal's DataStore API with
exact filters; no file is downloaded. See constants.py for what was verified.
"""

MODULE_NAME = "osfi"
MODULE_DESCRIPTION = (
    "Office of the Superintendent of Financial Institutions (OSFI) financial returns "
    "(tools prefixed osfi_), from open.canada.ca: balance sheets (M4, monthly), income, "
    "capital (BCAR, LICAT, MCT), leverage, impaired loans and insurance returns for "
    "banks, trust and loan companies, foreign bank branches, property and casualty, "
    "life and mortgage insurers, fraternal societies and retail associations. Industry "
    "totals and each institution, from 1996. OSFI's files state no unit."
)
MODULE_DESCRIPTION_FR = (
    "Relevés financiers du Bureau du surintendant des institutions financières (BSIF) "
    "(outils préfixés osfi_), sur ouvert.canada.ca : bilans (M4, mensuels), revenus, "
    "fonds propres (normes de fonds propres, TSAV, TCM), levier, prêts douteux et "
    "relevés d'assurance des banques, sociétés de fiducie et de prêt, succursales de "
    "banques étrangères, assureurs multirisques, vie et hypothécaires, sociétés de "
    "secours mutuels et associations de détail. Totaux par secteur et par institution, "
    "depuis 1996. Les fichiers du BSIF n'indiquent aucune unité."
)
