"""Provincial public-sector salary disclosures (tools prefixed salary_).

One tool family with a `jurisdiction` argument, the way modules/ckan takes a
`portal`: British Columbia first; another province's list (Ontario's Sunshine
List) is one more entry in constants.JURISDICTIONS plus its file parser.
"""

MODULE_NAME = "salary_disclosure"
MODULE_DESCRIPTION = (
    "Provincial public-sector salary disclosures (tools prefixed salary_), starting with "
    "British Columbia: every employee paid $75,000 or more from the Consolidated Revenue "
    "Fund (the Public Accounts' 'Other Employees' schedule), with name, position title and "
    "gross salary, one file per fiscal year from FYE2007 (April 2006 to March 2007) to the "
    "latest, about 200,000 rows (BC Data Catalogue, Open Government Licence - British "
    "Columbia). List the years and files; search rows by name, title words, fiscal year and "
    "pay range; and summarize count, total, median, mean and maximum pay by fiscal year or "
    "role category. The role category (inferred_category) is MapleStats' own grouping from "
    "title keywords, not published by BC. The $75,000 threshold is nominal and never "
    "indexed, so part of the growth in the number listed is wage inflation; the files have "
    "no ministry field, and FYE2007-2008 have no titles."
)
MODULE_DESCRIPTION_FR = (
    "Divulgation des salaires du secteur public provincial (outils préfixés salary_), en "
    "commençant par la Colombie-Britannique : chaque employé payé 75 000 $ ou plus sur le "
    "Trésor (annexe « Other Employees » des comptes publics), avec son nom, son titre de "
    "poste et son salaire brut, un fichier par exercice de FYE2007 (avril 2006 à mars 2007) "
    "au plus récent, environ 200 000 lignes (BC Data Catalogue, Licence du gouvernement "
    "ouvert - Colombie-Britannique). Liste des exercices et des fichiers ; recherche par nom, "
    "mots du titre, exercice et fourchette de salaire ; sommaires (nombre, total, médiane, "
    "moyenne et maximum) par exercice ou par catégorie d'emploi. La catégorie "
    "(inferred_category) est un regroupement fait par MapleStats à partir des mots du titre, "
    "non publié par la C.-B. Le seuil de 75 000 $ est en dollars courants et jamais indexé : "
    "une partie de la hausse du nombre de personnes listées tient à l'inflation salariale ; "
    "les fichiers n'ont pas de champ de ministère, et FYE2007-2008 n'ont pas de titres."
)
