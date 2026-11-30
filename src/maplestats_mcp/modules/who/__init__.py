"""WHO Global Health Observatory (GHO): international health indicators, Canada beside peers.

Reads the GHO OData API (ghoapi.azureedge.net/api, no key), checked live 2026-11-29: 3,093
indicators (life expectancy, mortality, risk factors, health systems, immunisation), values by
country, WHO region, World Bank income group or the world, with sex, age and other
breakdowns, estimate bounds and WHO's comments. The API is current and documented (its page
is live; the newer data.who.int portal documents no API), but WHO may change or withdraw
access without notice.

Terms (WHO terms and conditions of use for WHO data, read 2026-11-29; the owner decided the
module ships under them): licensed for public health purposes only, not for commercial use,
sale or transfer to third parties outside that use, or to promote a commercial enterprise;
figures altered only minimally; WHO's name and emblem not used and its endorsement not
implied; WHO may modify or withdraw access at any time; attribution "WHO, title of dataset,
year, date of access" with the countries that supplied the data. Every response repeats them
in provenance.licence (commercial_use "not_allowed") and gives a citation (see constants.py).
"""

MODULE_NAME = "who"
MODULE_DESCRIPTION = (
    "World Health Organization Global Health Observatory (WHO GHO), tools prefixed who_: "
    "search 3,093 international health indicators by words (life expectancy, mortality, "
    "tobacco and alcohol use, obesity, immunisation, health workforce and more), get one "
    "indicator's values for Canada or any country, WHO region, income group or the world "
    "(by year, sex and other breakdowns, with WHO's estimate bounds and comments), compare "
    "Canada with peer countries on one indicator in one reference year with ranks, and "
    "look up the breakdown dimensions. Labels and comments are WHO's, in English only. "
    "WHO's data terms apply (public health purposes, not for commercial use or promotion, "
    "WHO credited with the access date and the countries that supplied the data, no WHO "
    "endorsement implied): see provenance.licence."
)
MODULE_DESCRIPTION_FR = (
    "Observatoire mondial de la santé de l'Organisation mondiale de la santé (OMS GHO), "
    "outils préfixés who_ : chercher parmi 3 093 indicateurs de santé internationaux par "
    "mots (espérance de vie, mortalité, tabac et alcool, obésité, vaccination, personnel "
    "de santé, etc.), obtenir les valeurs d'un indicateur pour le Canada ou tout pays, "
    "région de l'OMS, groupe de revenu ou le monde (par année, sexe et autres ventilations, "
    "avec les bornes d'estimation et les commentaires de l'OMS), comparer le Canada à des "
    "pays comparables sur un indicateur pour une année de référence avec les rangs, et "
    "consulter les dimensions de ventilation. Les libellés et commentaires sont ceux de "
    "l'OMS, en anglais seulement. Les conditions d'utilisation des données de l'OMS "
    "s'appliquent (fins de santé publique, pas d'usage ni de promotion commerciale, OMS "
    "citée avec la date d'accès et les pays fournisseurs, aucun appui de l'OMS sous-entendu) : "
    "voir provenance.licence."
)
