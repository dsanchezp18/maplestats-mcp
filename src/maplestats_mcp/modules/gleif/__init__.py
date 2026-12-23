"""Legal Entity Identifiers (LEI) of Canadian companies, from GLEIF's public API.

Checked live 2026-12-23 on https://api.gleif.org/api/v1/ (JSON:API, no key; its robots.txt
disallows nothing): 60,004 records with a Canadian legal address, of which 28,127 issued,
27,080 lapsed and 4,566 retired. The data come from GLEIF's Golden Copy, whose publication
time every answer carries.

Terms (https://www.gleif.org/en/meta/lei-data-terms-of-use/, read 2026-12-23; the owner
approved the source on that date): the data are CC0 1.0. A user claims no rights in them,
uses only the access offered, and must not give the impression that a product or service is
GLEIF's or an LEI issuer's, or is supported by, authorized by or associated with them
(liquidated damages of CHF 100,000 per case). So every text here says the data come from
GLEIF and that MapleStats is independent of it, and GLEIF's logo is used nowhere.
"""

MODULE_NAME = "gleif"
MODULE_DESCRIPTION = (
    "Legal Entity Identifiers (LEI) of Canadian companies, read from GLEIF's public data (CC0), "
    "tools prefixed gleif_: find an entity by name, business registry number, province or "
    "registration status, read one LEI's record (names, registry number, status, successor), "
    "and list its direct and ultimate parents or its direct subsidiaries. Federal registry "
    "numbers are also given in the form ised_corporations_ takes. Only entities that hold an "
    "LEI appear; a parent is the company that consolidates the entity's accounts, not a "
    "shareholder; an entity that names no parent gives a coded reason. MapleStats is "
    "independent of GLEIF."
)
MODULE_DESCRIPTION_FR = (
    "Identifiants d'entité juridique (LEI) des sociétés canadiennes, tirés des données "
    "publiques de la GLEIF (CC0), outils préfixés gleif_ : chercher une entité par nom, numéro "
    "de registre des entreprises, province ou statut d'enregistrement, lire la fiche d'un LEI "
    "(noms, numéro de registre, statut, successeur) et obtenir ses sociétés mères directe et "
    "ultime ou ses filiales directes. Les numéros du registre fédéral sont aussi donnés sous la "
    "forme qu'accepte ised_corporations_. Seules les entités qui détiennent un LEI figurent ; "
    "une société mère est celle qui consolide les comptes de l'entité, pas un actionnaire ; une "
    "entité qui ne nomme pas de société mère donne un motif codé. MapleStats est indépendant de "
    "la GLEIF."
)
