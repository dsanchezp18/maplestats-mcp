"""Words of a data query, and their French or English equivalents.

Most catalogues are written in one language: StatCan and a few others are
bilingual, the international and most provincial ones are English, Québec's and
Montréal's are French. A query is therefore matched, and sent upstream, with the
equivalents below. Words are stored as shared/search.tokenize folds them
(no accents, singular).
"""

from __future__ import annotations

import re

from maplestats_mcp.shared.search import tokenize
from maplestats_mcp.shared.search_places import CITY_NAMES, PROVINCE_NAMES, normalize

# French to English. One pair per word; phrases are replaced before single words.
PHRASES: tuple[tuple[str, str], ...] = (
    ("mises en chantier", "housing starts"),
    ("mise en chantier", "housing starts"),
    ("permis de construire", "building permits"),
    ("permis de batir", "building permits"),
    ("taux directeur", "policy rate"),
    ("taux de change", "exchange rate"),
    ("indice des prix a la consommation", "consumer price index"),
    ("produit interieur brut", "gross domestic product"),
    ("qualite de l air", "air quality"),
    ("salaire minimum", "minimum wage"),
    ("feux de foret", "wildfire"),
    ("gaz a effet de serre", "greenhouse gas"),
)
PAIRS: tuple[tuple[str, str], ...] = (
    ("chomage", "unemployment"),
    ("emploi", "employment"),
    ("logement", "housing"),
    ("loyer", "rent"),
    ("inoccupation", "vacancy"),
    ("prix", "price"),
    ("salaire", "wage"),
    ("revenu", "income"),
    ("depense", "expenditure"),
    ("impot", "tax"),
    ("taxe", "tax"),
    ("dette", "debt"),
    ("banque", "bank"),
    ("taux", "rate"),
    ("interet", "interest"),
    ("change", "exchange"),
    ("croissance", "growth"),
    ("demographie", "population"),
    ("naissance", "birth"),
    ("deces", "death"),
    ("immigrant", "immigrant"),
    ("immigration", "immigration"),
    ("sante", "health"),
    ("hopital", "hospital"),
    ("education", "education"),
    ("ecole", "school"),
    ("etudiant", "student"),
    ("crime", "crime"),
    ("criminalite", "crime"),
    ("energie", "energy"),
    ("petrole", "oil"),
    ("gaz", "gas"),
    ("essence", "gasoline"),
    ("electricite", "electricity"),
    ("environnement", "environment"),
    ("climat", "climate"),
    ("eau", "water"),
    ("air", "air"),
    ("foret", "forest"),
    ("agriculture", "agriculture"),
    ("ferme", "farm"),
    ("peche", "fishery"),
    ("mine", "mining"),
    ("minier", "mining"),
    ("commerce", "trade"),
    ("exportation", "export"),
    ("importation", "import"),
    ("fabrication", "manufacturing"),
    ("vente", "sale"),
    ("detail", "retail"),
    ("transport", "transportation"),
    ("circulation", "traffic"),
    ("route", "road"),
    ("vehicule", "vehicle"),
    ("batiment", "building"),
    ("permis", "permit"),
    ("construction", "construction"),
    ("zonage", "zoning"),
    ("parc", "park"),
    ("limite", "boundary"),
    ("recensement", "census"),
    ("menage", "household"),
    ("famille", "family"),
    ("pauvrete", "poverty"),
    ("aine", "senior"),
    ("femme", "women"),
    ("homme", "men"),
    ("autochtone", "indigenous"),
    ("subvention", "grant"),
    ("contrat", "contract"),
    ("election", "election"),
    ("vote", "vote"),
    ("depute", "member"),
    ("entreprise", "business"),
    ("faillite", "insolvency"),
    ("brevet", "patent"),
    ("assurance", "insurance"),
    ("tourisme", "tourism"),
    ("feu", "fire"),
    ("incendie", "fire"),
    ("inondation", "flood"),
    ("seisme", "earthquake"),
    ("temperature", "temperature"),
    ("precipitation", "precipitation"),
    ("medicament", "drug"),
    ("rappel", "recall"),
    ("vaccin", "vaccine"),
)
FR_EN = dict(PAIRS)
EN_FR = {en: fr for fr, en in PAIRS if en != fr}

# Words that say "I want data", not what about.
FILLER = frozenset(
    tokenize(
        "data dataset datasets statistics statistic stats table tables series information "
        "open find show latest recent canada canadian donnees jeu jeux statistique "
        "tableau tableaux serie series canadien canadienne ouvertes "
        "the of in on for by and or to with a an is are what where which from per over "
        "about does do me my give list all available city province"
    )
)
_PLACE_WORDS = frozenset(word for name in (*CITY_NAMES, *PROVINCE_NAMES) for word in tokenize(name))


def content_words(query: str) -> list[str]:
    """The query's words that say what it is about: no filler, no place names."""
    # The words as typed (upstream engines stem for themselves), chosen by their folded form.
    words = re.findall(r"[^\W_]+(?:-[^\W_]+)*", query)
    kept = []
    for word in words:
        folded = tokenize(word)
        if folded and not all(t in FILLER or t in _PLACE_WORDS for t in folded):
            kept.append(word)
    return kept or words


def upstream_query(query: str, language: str) -> str:
    """The query for a catalogue written in `language` ("en", "fr" or "both")."""
    text = " ".join(content_words(query))
    if language == "both":
        return text
    plain = f" {normalize(text)} "
    if language == "en":
        for french, english in PHRASES:
            plain = plain.replace(f" {french} ", f" {english} ")
        words = [FR_EN.get(t, t) for w in plain.split() for t in tokenize(w)]
    else:
        for french, english in PHRASES:
            plain = plain.replace(f" {english} ", f" {french} ")
        words = [EN_FR.get(t, t) for w in plain.split() for t in tokenize(w)]
    return " ".join(words) or text


def term_variants(query: str) -> list[frozenset[str]]:
    """One set per content word of the query: the word and what it may be written as."""
    plain = f" {normalize(query)} "
    groups: list[frozenset[str]] = []
    for french, english in PHRASES:
        for found, other in ((french, english), (english, french)):
            if f" {found} " in plain:
                plain = plain.replace(f" {found} ", " ")
                both = zip(tokenize(found), tokenize(other), strict=False)
                groups += [frozenset(pair) for pair in both]
    for word in tokenize(plain):
        if word in FILLER or word in _PLACE_WORDS:
            continue
        variants = {word}
        if word in FR_EN:
            variants.add(tokenize(FR_EN[word])[0])
        if word in EN_FR:
            variants.add(tokenize(EN_FR[word])[0])
        groups.append(frozenset(variants))
    if not groups:
        groups = [frozenset({word}) for word in tokenize(query)]
    return list(dict.fromkeys(groups))
