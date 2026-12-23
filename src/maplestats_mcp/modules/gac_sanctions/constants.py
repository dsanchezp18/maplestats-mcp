"""Address, limits and standing notes of the gac_sanctions module (checked live 2026-12-23)."""

from __future__ import annotations

SOURCE = "gac_sanctions"
FILE_URL = (
    "https://www.international.gc.ca/world-monde/assets/office_docs/"
    "international_relations-relations_internationales/sanctions/sema-lmes.xml"
)
# The open.canada.ca record that lists FILE_URL and states the licence.
RECORD_URL = "https://open.canada.ca/data/en/dataset/ab076f2e-94b1-4039-bb3d-58002deb826d"
RECORD_URL_FR = "https://ouvert.canada.ca/data/fr/dataset/ab076f2e-94b1-4039-bb3d-58002deb826d"

RATE_LIMIT_PER_SECOND = 1.0
RATE_LIMIT_CAPACITY = 2.0
# The file changes when a regulation does, several times a month (Last-Modified was nine
# days old on 2026-12-23). An hour keeps a new listing from being missed for long.
CACHE_TTL_SECONDS = 3600
# 2.9 MB on 2026-12-23.
MAX_FILE_BYTES = 20 * 1024 * 1024
DOWNLOAD_TIMEOUT_SECONDS = 60.0

SEARCH_DEFAULT = 20
SEARCH_MAX = 100
QUERY_MAX_CHARS = 200
QUERY_MAX_WORDS = 20

# Other names people use for a regulation, folded as match.words() folds, by the start of
# the English label the file gives it.
REGULATION_ALIASES: dict[str, str] = {
    "burma": "Myanmar",
    "birmanie": "Myanmar",
    "russian federation": "Russia",
    "federation de russie": "Russia",
    "magnitsky": "Justice for Victims",
    "magnitski": "Justice for Victims",
    "jvcfor": "Justice for Victims",
    "jvcfoa": "Justice for Victims",
    "rjvdec": "Justice for Victims",
    "ljvdec": "Justice for Victims",
    "hamas": "Hamas",
    "settler violence": "Extremist Settler",
    "violence des colons": "Extremist Settler",
}

# Bill C-219 renamed the Special Economic Measures Act on 2026-12-16; GAC's list page
# still uses the old name beside the new one, and so do these notes.
NOTES: tuple[tuple[str, str], ...] = (
    (
        (
            "This consolidated list is administrative: it has no force of law and may lag the "
            "regulations, which prevail. Check the regulation a name is listed under before "
            "relying on a result."
        ),
        (
            "Cette liste consolidée est administrative : elle n'a pas force de loi et peut être "
            "en retard sur les règlements, qui prévalent. Vérifiez le règlement où un nom est "
            "inscrit avant de vous fier à un résultat."
        ),
    ),
    (
        (
            "It covers Canada's autonomous sanctions only: regulations under the Special Economic "
            "Measures Act (renamed the Global Sanctions and Special Economic Measures Act on "
            "2026-12-16) and the Justice for Victims of Corrupt Foreign Officials Act. United "
            "Nations sanctions lists and terrorist entities listed under the Criminal Code are "
            "not in it."
        ),
        (
            "Elle ne couvre que les sanctions autonomes du Canada : les règlements pris en vertu "
            "de la Loi sur les mesures économiques spéciales (devenue le 2026-12-16 la Loi sur les "
            "sanctions internationales et les mesures économiques spéciales) et de la Loi sur la "
            "justice pour les victimes de dirigeants étrangers corrompus. Les listes de sanctions "
            "des Nations Unies et les entités terroristes inscrites en vertu du Code criminel n'y "
            "figurent pas."
        ),
    ),
)
IDENTITY_NOTE = (
    (
        "A similar or identical name is not an identification: different people, companies and "
        "ships share names. Compare the date of birth, aliases or IMO number the list publishes; "
        "many records have none."
    ),
    (
        "Un nom semblable ou identique n'est pas une identification : des personnes, des sociétés "
        "et des navires différents portent le même nom. Comparez la date de naissance, les alias "
        "ou le numéro OMI publiés dans la liste ; beaucoup d'inscriptions n'en ont pas."
    ),
)
ABSENCE_NOTE = (
    (
        "No match here does not mean that a person, entity or ship is not sanctioned elsewhere: "
        "by the United Nations, by another country or under another Canadian law."
    ),
    (
        "L'absence de résultat ne signifie pas qu'une personne, une entité ou un navire n'est pas "
        "sanctionné ailleurs : par les Nations Unies, par un autre pays ou en vertu d'une autre "
        "loi canadienne."
    ),
)
COUNT_NOTE = (
    (
        "Counts are listings in the current file, not distinct people: the same person can be "
        "listed under several regulations. Names since removed are not in the file, so a year's "
        "count is what is still listed from that year, not what was listed in it."
    ),
    (
        "Les nombres sont des inscriptions au fichier actuel, et non des personnes distinctes : "
        "une même personne peut être inscrite à plusieurs règlements. Les noms retirés depuis ne "
        "sont plus dans le fichier : le nombre d'une année est ce qui reste inscrit de cette "
        "année-là, et non tout ce qui y a été inscrit."
    ),
)
COUNTRY_NOTE = (
    (
        "`listed_under` is the regulation, usually named for a country; it is not a nationality "
        "or a place of residence."
    ),
    (
        "`listed_under` est le règlement, qui porte le plus souvent le nom d'un pays ; ce n'est ni "
        "une nationalité ni un lieu de résidence."
    ),
)
COUNTRY_NOTE_SUMMARY = (
    "A country here is the regulation, not the nationality of those listed.",
    "Un pays désigne ici le règlement, et non la nationalité des personnes inscrites.",
)
SCRIPT_NOTE = (
    (
        "Many records give the name in Latin letters only, and MapleStats does not transliterate: "
        "search the Latin spelling too."
    ),
    (
        "Beaucoup d'inscriptions ne donnent le nom qu'en caractères latins, et MapleStats ne "
        "translittère pas : cherchez aussi l'orthographe latine."
    ),
)
NOTHING_NOTE = (
    "Nothing matched: try the last name alone or another spelling.",
    "Aucun résultat : essayez le nom de famille seul ou une autre orthographe.",
)
