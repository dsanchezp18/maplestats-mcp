"""Provincial public-sector salary disclosures (tools prefixed salary_).

One tool family with a `jurisdiction` argument, the way modules/ckan takes a
`portal`: British Columbia, Alberta and Ontario, one entry each in
constants.JURISDICTIONS. The other provinces publish PDF only (see constants).
"""

MODULE_NAME = "salary_disclosure"
MODULE_DESCRIPTION = (
    "Provincial public-sector salary disclosures (tools prefixed salary_): British Columbia's "
    "public service paid $75,000 or more (FYE2007 on, names, titles, gross salary; Open "
    "Government Licence - British Columbia); Alberta's government employees over its yearly "
    "threshold ($133,813 for 2025; 2019 on, ministry, title, class, base salary, benefits and "
    "severance, no names; Open Government Licence - Alberta); and Ontario's Public Sector "
    "Salary Disclosure, the sunshine list of everyone paid $100,000 or more by a public sector "
    "employer (2021 on, about 400,000 rows a year, read through ontario.ca's search service; "
    "King's Printer copyright, non-commercial reuse). List the years and files; search rows by "
    "name, title, employer, year and pay; and summarize count, total, median, mean and maximum "
    "by year, sector, role category or salary band. The role category (inferred_category) is "
    "MapleStats' own grouping from title keywords. BC's and Ontario's thresholds are nominal "
    "and never indexed."
)
MODULE_DESCRIPTION_FR = (
    "Divulgation des salaires du secteur public provincial (outils préfixés salary_) : "
    "fonction publique de la Colombie-Britannique payée 75 000 $ ou plus (dès FYE2007, noms, "
    "titres, salaire brut ; Licence du gouvernement ouvert - Colombie-Britannique) ; employés "
    "du gouvernement de l'Alberta au-dessus de son seuil annuel (133 813 $ pour 2025 ; dès "
    "2019, ministère, titre, classe, salaire de base, avantages et indemnités de départ, sans "
    "noms ; Licence du gouvernement ouvert - Alberta) ; et la divulgation des traitements dans "
    "le secteur public de l'Ontario, la liste de toute personne payée 100 000 $ ou plus par un "
    "employeur public (dès 2021, environ 400 000 lignes par année, lue par le service de "
    "recherche d'ontario.ca ; droit d'auteur de l'Imprimeur du Roi, réutilisation non "
    "commerciale). Liste des années et des fichiers ; recherche par nom, titre, employeur, "
    "année et salaire ; sommaires (nombre, total, médiane, moyenne et maximum) par année, "
    "secteur, catégorie d'emploi ou tranche de salaire. La catégorie (inferred_category) est "
    "un regroupement fait par MapleStats à partir des titres. Les seuils de la C.-B. et de "
    "l'Ontario sont en dollars courants et jamais indexés."
)
