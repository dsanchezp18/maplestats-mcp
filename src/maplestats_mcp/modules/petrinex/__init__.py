"""Petrinex public data: Alberta and Saskatchewan oil and gas volumes and infrastructure.

Petrinex is the industry-and-government system where Alberta and Saskatchewan operators
report oil and gas volumes. Its documented public-data API (no login) serves monthly
conventional volumetrics by reporting facility, activity and product (well production
included) and nightly facility and well registers. Checked live 2026-11-29: the host's
robots.txt answers 404 (no policy published), and the terms page (petrinex.ca/terms) allows
use, reproduction, storage and transmission for non-commercial purposes with Crown copyright
acknowledged, and asks for the Government of Alberta's consent first for commercial use.
Every file is a zip of a zip of a CSV, read whole; Alberta's 66.8 MB well infrastructure
file is over the 40 MB file cap and is not read. The owner approved this module on 2026-11-28
knowing that; results say so in provenance.
"""

MODULE_NAME = "petrinex"
MODULE_DESCRIPTION = (
    "Petrinex public oil and gas data for Alberta and Saskatchewan, tools prefixed "
    "petrinex_: the months and files available; monthly conventional volumetrics by "
    "facility, operator, product, activity or well (gas in e3m3, liquids in m3, with "
    "amendment dates; the five most recent years); production summed by product, operator, "
    "facility, facility type or activity; and lookups in the facility and well registers "
    "(type, status, licensee, operator, UWI, linked facility). The public files exclude "
    "oil sands plants, waste plants and protected facilities, so totals are not provincial "
    "production, and no month is ever final. Petrinex's terms apply: non-commercial use "
    "only, Crown copyright acknowledged, commercial use needs the Government of Alberta's "
    "consent (see provenance.licence)."
)
MODULE_DESCRIPTION_FR = (
    "Données publiques de Petrinex sur le pétrole et le gaz de l'Alberta et de la "
    "Saskatchewan, outils préfixés petrinex_ : les mois et fichiers offerts ; la volumétrie "
    "classique mensuelle par installation, exploitant, produit, activité ou puits (gaz en "
    "e3m3, liquides en m3, avec les dates de modification ; les cinq années les plus "
    "récentes) ; la production additionnée par produit, exploitant, installation, type "
    "d'installation ou activité ; et la recherche dans les registres des installations et "
    "des puits (type, statut, titulaire, exploitant, UWI, installation liée). Les fichiers "
    "publics excluent les usines de sables bitumineux, les installations de traitement des "
    "déchets et les installations protégées : les totaux ne sont pas la production "
    "provinciale, et aucun "
    "mois n'est définitif. Les conditions de Petrinex s'appliquent : usage non commercial "
    "seulement, droit d'auteur de la Couronne mentionné, usage commercial sur "
    "consentement du gouvernement de l'Alberta (voir provenance.licence)."
)
