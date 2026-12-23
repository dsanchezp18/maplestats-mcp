"""Canada's consolidated autonomous sanctions list, from Global Affairs Canada's XML file.

Checked live 2026-12-23. Global Affairs Canada (GAC) publishes the names listed in the
regulations made under the Special Economic Measures Act and the Justice for Victims of
Corrupt Foreign Officials Act as one flat XML file (sema-lmes.xml, 2.9 MB, 5,830 records,
no key). The open.canada.ca record "Consolidated Canadian Autonomous Sanctions List"
(ab076f2e-94b1-4039-bb3d-58002deb826d) lists that same file and states the Open
Government Licence - Canada; the host's robots.txt does not disallow its path.

The list says of itself that it is administrative, has no force of law and may be behind
the regulations. Every result repeats that, and says that a similar name is not an
identification. See parse.py for the file's fields and match.py for how names compare.
"""

MODULE_NAME = "gac_sanctions"
MODULE_DESCRIPTION = (
    "Global Affairs Canada consolidated autonomous sanctions list, tools prefixed "
    "gac_sanctions_: the people, entities and ships listed in regulations under the Special "
    "Economic Measures Act and the Justice for Victims of Corrupt Foreign Officials Act "
    "(about 5,800 listings). Search by name or alias, regulation (country), kind, ship IMO "
    "number or listing date, each result saying how the name matched, and count listings by "
    "regulation, kind or year listed. The list has no force of law and may lag the "
    "regulations; UN lists and Criminal Code terrorist entities are not in it, and a similar "
    "name is not an identification. Open Government Licence - Canada."
)
MODULE_DESCRIPTION_FR = (
    "Liste consolidée des sanctions autonomes canadiennes d'Affaires mondiales Canada, outils "
    "préfixés gac_sanctions_ : les personnes, entités et navires inscrits aux règlements pris "
    "en vertu de la Loi sur les mesures économiques spéciales et de la Loi sur la justice pour "
    "les victimes de dirigeants étrangers corrompus (environ 5 800 inscriptions). Recherche "
    "par nom ou alias, règlement (pays), type, numéro OMI d'un navire ou date d'inscription, "
    "chaque résultat indiquant comment le nom correspond, et nombre d'inscriptions par "
    "règlement, type ou année. La liste n'a pas force de loi et peut être en retard sur les "
    "règlements ; les listes de l'ONU et les entités terroristes du Code criminel n'y figurent "
    "pas, et un nom semblable n'est pas une identification. Licence du gouvernement ouvert – "
    "Canada."
)
