"""Canadian Socrata (SODA) open-data portals: Nova Scotia, New Brunswick,
Calgary, Edmonton, and Winnipeg, plus one United States portal (`bts`,
data.bts.gov, added 2026-11-29) kept for cross-border comparison: counts of
crossings into the United States at the land border, public domain.

Confirmed live 2026-09-18 against the cross-domain discovery API
(api.us.socrata.com), the per-domain Views API, and the SODA row-query
API. Unlike this codebase's CKAN portals, Socrata exposes dataset rows
directly through a queryable API (SoQL). Content is English-only except
New Brunswick, whose content is bilingual within each field. `lang="fr"`
gives this module's own text (errors, provenance, portal names) in French;
the portals' own titles and descriptions stay as published.
"""

MODULE_NAME = "socrata"
MODULE_DESCRIPTION = (
    "Socrata open-data portals for Nova Scotia, New Brunswick, Calgary, Edmonton, and "
    "Winnipeg: dataset search and detail, categories, tags, and direct SoQL row queries. "
    "Also one United States portal for cross-border comparison (portal 'bts', U.S. Bureau "
    "of Transportation Statistics: crossings into the U.S. at the land border by port and "
    "month). Call socrata_list_portals for every portal key."
)
MODULE_DESCRIPTION_FR = (
    "Portails de données ouvertes Socrata de la Nouvelle-Écosse, du Nouveau-Brunswick, de "
    "Calgary, d'Edmonton et de Winnipeg : recherche et détail des jeux de données, "
    "catégories, mots-clés et requêtes SoQL directes sur les lignes. Aussi un portail des "
    "États-Unis pour la comparaison transfrontalière (portail « bts », bureau des "
    "statistiques des transports des États-Unis : entrées aux États-Unis à la frontière terrestre par point "
    "d'entrée et par mois). Appelez socrata_list_portals pour la liste des clés de portail."
)
