"""Federal research-council awards: NSERC, SSHRC and CIHR open-data files.

The three granting councils each publish, under the Open Government Licence -
Canada, one file per fiscal year of the payments they made: who was paid, at
which institution, under which program, for which project, with companion
co-applicant and partner files. Read live 2026-11-28; constants.py records
what was confirmed and store.py how a file over the 40 MB cap is read: in 2 MB range
requests, one at a time, to a capped folder on disk, resuming a dropped connection and
never joining two versions of a file.
"""

MODULE_NAME = "research_awards"
MODULE_DESCRIPTION = (
    "Federal research-council awards (tools prefixed research_awards_): the yearly open-data "
    "files of NSERC (natural sciences and engineering, fiscal years from 1991), SSHRC (social "
    "sciences and humanities, from 1998) and CIHR (health research, from 2000). One row per "
    "payment in a fiscal year (April to March): researcher or organization paid, institution, "
    "province, program, project title and keywords, research area, and the amount paid in that "
    "fiscal year in nominal dollars (an instalment of a multi-year award, never the award's "
    "total), with co-applicants, partner organizations and project summaries on request. "
    "Search by words of the title, recipient, institution, province, program, research area "
    "and amount; summarize amounts paid and distinct awards by council, institution, province, "
    "program, research area or fiscal year. Each council's own extra fields are kept; nothing "
    "is joined from elsewhere. For grants and contributions of every federal department "
    "(agreements over $25,000, no partners or summaries) use disclosure_."
)
MODULE_DESCRIPTION_FR = (
    "Subventions et bourses des conseils subventionnaires fédéraux (outils préfixés "
    "research_awards_) : fichiers annuels de données ouvertes du CRSNG (sciences naturelles et "
    "génie, exercices depuis 1991), du CRSH (sciences humaines, depuis 1998) et des IRSC "
    "(recherche en santé, depuis 2000). Une ligne par paiement dans un exercice (avril à mars) : "
    "chercheur ou organisme payé, établissement, province, programme, titre et mots-clés du "
    "projet, domaine de recherche et montant versé pendant l'exercice en dollars courants (un "
    "versement d'une subvention pluriannuelle, jamais sa valeur totale), avec cocandidats, "
    "organismes partenaires et résumés de projet sur demande. Recherche par mots du titre, "
    "bénéficiaire, établissement, province, programme, domaine et montant ; sommaires des "
    "montants versés et des octrois distincts par conseil, établissement, province, programme, "
    "domaine ou exercice. Les champs propres à chaque conseil sont conservés ; rien n'est joint "
    "d'ailleurs. Pour les subventions et contributions de tous les ministères fédéraux "
    "(ententes de plus de 25 000 $, sans partenaires ni résumés), utilisez disclosure_."
)
