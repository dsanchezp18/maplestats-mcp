"""Global Affairs Canada's international assistance projects, from its IATI activity files.

Checked live 2026-11-28. Global Affairs Canada (GAC, IATI publisher `gac-amc`, reporting
organisation CA-3) publishes its Project Browser's projects as six XML files in the
International Aid Transparency Initiative (IATI) activity standard, version 2.03, at
w05.international.gc.ca/projectbrowser-banqueprojets/iita-iati/. The IATI registry lists
the six; a review that day had counted five, and the sixth (`4c`, closed projects that
ended before 2017, 29.7 MB) is the largest. The open.canada.ca record "GAC IATI Activity
File" states the Open Government Licence - Canada and a daily update. The host has no
robots.txt (HTTP 404), and the Project Browser's own CSV export runs in JavaScript only.

Each file is fetched whole (9.6 to 29.7 MB of XML, under the 40 MB file cap; the host
gzips them to about a third), parsed as a stream in the parsing pool with defusedxml,
and reduced to a compact index of its projects, which is what the cache holds: the raw
XML is dropped as soon as it is read. See client.py for what the files hold and how
amounts are attributed to countries and sectors.
"""

MODULE_NAME = "gac_aid"
MODULE_DESCRIPTION = (
    "Global Affairs Canada (GAC) international assistance projects, tools prefixed "
    "gac_aid_: Canada's foreign aid by project, recipient country or region, sector (OECD "
    "DAC purpose codes), executing partner, status and year, from the IATI activity files "
    "behind GAC's Project Browser (about 8,900 projects: under implementation, in "
    "finalisation and closed). Search projects by words in the title or description "
    "(English or French), look one project up with its budgets and transactions by year, "
    "and total commitments and disbursements by country, sector, year or partner. "
    "Commitments and disbursements are reported separately, in Canadian dollars, and an "
    "amount attributed to one country or sector is the project amount times the percentage "
    "GAC reports for it, so totals do not double count. Open Government Licence - Canada."
)
MODULE_DESCRIPTION_FR = (
    "Projets d'aide internationale d'Affaires mondiales Canada (AMC), outils préfixés "
    "gac_aid_ : l'aide internationale du Canada par projet, pays ou région bénéficiaire, "
    "secteur (codes-objet du CAD de l'OCDE), partenaire d'exécution, état et année, d'après "
    "les fichiers d'activités IITA (IATI) de la Banque de projets d'AMC (environ "
    "8 900 projets : en cours de mise en œuvre, en finalisation et clos). Recherche de "
    "projets par mots du titre ou de la description (français ou anglais), fiche d'un "
    "projet avec ses budgets et ses transactions par année, et totaux des engagements et "
    "des décaissements par pays, secteur, année ou partenaire. Engagements et décaissements "
    "sont présentés séparément, en dollars canadiens, et un montant attribué à un pays ou à "
    "un secteur est le montant du projet multiplié par le pourcentage qu'AMC déclare, de "
    "sorte que les totaux ne comptent rien en double. Licence du gouvernement ouvert - "
    "Canada."
)
