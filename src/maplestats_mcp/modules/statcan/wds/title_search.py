"""Which StatCan table titles answer a plain question, best first.

wds_search_cubes compared raw pieces of words with every title and gave each word the
same weight, so on 2026-12-23 "cost of eggs" returned municipal operating costs, "crime
rate by city" capacity utilization ("rate" is inside "corporate" and "operating") and
"suicide rate youth" interest rates. Here a word matches at the start of a title's word,
a rare word outweighs a common one, and an everyday word also finds the words StatCan's
titles use for it.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

# Everyday words (folded, singular) and what the titles say instead, checked against the
# inventory on 2026-12-23. English is enough: a haystack holds both titles, and the words
# themselves are always tried too.
_FOOD_PRICES = ("retail prices for food", "retail prices for selected products")
_CAUSES = ("causes of death",)
_TELEWORK = ("telework", "place of work status")
_LOW_INCOME = ("poverty", "low income")
_FOOD_INSECURITY = ("food insecurity", "food security")
_HOUSE_PRICES = ("housing price", "property price")
_CPI = ("consumer price index",)
_LIVING_COSTS = (*_CPI, "household spending", "market basket measure")
_BODY_MASS = ("overweight", "body mass index")
_METRO = ("census metropolitan",)
_CHILD_CARE = ("child care",)
EVERYDAY: dict[str, tuple[str, ...]] = {
    "gdp": ("gross domestic product",),
    "pib": ("gross domestic product",),
    "cpi": _CPI,
    "ipc": _CPI,
    "inflation": _CPI,
    "cost of living": _LIVING_COSTS,
    "cout de la vie": _LIVING_COSTS,
    "lfs": ("labour force",),
    "epa": ("labour force",),
    "job": ("employment",),
    "salary": ("wage", "earnings"),
    "cost": ("price",),
    "grocery": _FOOD_PRICES,
    "epicerie": _FOOD_PRICES,
    "food price": _FOOD_PRICES,
    "egg": _FOOD_PRICES,
    "milk": _FOOD_PRICES,
    "bread": _FOOD_PRICES,
    "butter": _FOOD_PRICES,
    "oeuf": _FOOD_PRICES,
    "lait": _FOOD_PRICES,
    "pain": _FOOD_PRICES,
    "gas price": ("gasoline",),
    "house price": _HOUSE_PRICES,
    "home price": _HOUSE_PRICES,
    "prix des maison": _HOUSE_PRICES,
    "poverty": _LOW_INCOME,
    "pauvrete": _LOW_INCOME,
    "food bank": _FOOD_INSECURITY,
    "banque alimentaire": _FOOD_INSECURITY,
    "work from home": _TELEWORK,
    "working from home": _TELEWORK,
    "remote work": _TELEWORK,
    "teletravail": _TELEWORK,
    "daycare": _CHILD_CARE,
    "garderie": _CHILD_CARE,
    "kid": ("children",),
    "car": ("motor vehicle",),
    "voiture": ("motor vehicle",),
    "suicide": _CAUSES,
    "flu": ("influenza",),
    "grippe": ("influenza",),
    "obesity": _BODY_MASS,
    "obesite": _BODY_MASS,
    "city": _METRO,
    "ville": _METRO,
}
# Words of a question that no title answers.
_QUESTION = frozenset(
    ["how", "many", "much", "what", "which", "is", "are", "do", "does", "there", "people"]
    + ["combien", "quel", "quelle", "quels", "quelles", "est", "sont", "ya"]
)
# A place is usually a member of a table's geography, not a word of its title: it orders
# tables that match equally well, and never keeps one out.
_PLACES = frozenset(
    ["canada", "canadian", "canadien", "canadienne", "national", "province", "provincial"]
    + ["territory", "territoire", "bc", "pei", "nwt"]
)
_LONGEST_PHRASE = max(len(phrase.split()) for phrase in EVERYDAY)
# With no title holding every word, titles this close to the best one are kept.
_CLOSE = 0.75

CURRENT, ENDED, ARCHIVED = range(3)

# A title whose word only starts like the question's counts less: "rent" is not "rentabilité".
_PART = 0.6

_SEPARATORS = re.compile(r"[\W_]+")


def _plain(folded: str) -> str:
    # NFKD keeps the ligature whole, so "œufs" would never meet "oeufs".
    return _SEPARATORS.sub(" ", folded.replace("œ", "oe").replace("æ", "ae")).strip()


def haystack(folded_en: str, folded_fr: str) -> str:
    """The two titles as space-separated words; "|" marks where each title begins."""
    return f" | {_plain(folded_en)} | {_plain(folded_fr)} "


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("xes", "ches", "shes", "sses")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _needles(word: str) -> tuple[str, ...]:
    """What to look for in a haystack: the start of a word, or all of a short one."""
    word = _singular(word)
    if len(word) <= 3:
        return (f" {word} ", f" {word}s ", f" {word}es ")
    if word.endswith("y"):
        return (f" {word}", f" {word[:-1]}ies")
    return (f" {word}",)


def _plural(word: str) -> str:
    # Not "es" for every word: French "rentes" is not the plural of "rent".
    return "es" if word.endswith(("x", "ch", "sh", "z")) else "s"


def _whole(needles: Sequence[str]) -> tuple[str, ...]:
    """The same words with nothing after them but a plural ending."""
    return tuple(
        dict.fromkeys(
            f"{needle.rstrip()}{ending} "
            for needle in needles
            for ending in (("",) if needle.endswith((" ", "s")) else ("", _plural(needle)))
        )
    )


def _question_terms(tokens: Sequence[str], skip: frozenset[str]) -> list[tuple[str, ...]]:
    """What to look for, one entry per word or known phrase of the question."""
    terms: list[tuple[str, ...]] = []
    i = 0
    while i < len(tokens):
        for size in range(min(_LONGEST_PHRASE, len(tokens) - i), 0, -1):
            phrase = " ".join([*tokens[i : i + size - 1], _singular(tokens[i + size - 1])])
            if phrase in EVERYDAY:
                own = _needles(phrase) if size == 1 else (f" {phrase}",)
                terms.append((*own, *(f" {text}" for text in EVERYDAY[phrase])))
                i += size
                break
        else:
            if tokens[i] not in skip:
                terms.append(_needles(tokens[i]))
            i += 1
    return terms


def _titles_with(needles: Sequence[str], haystacks: Sequence[str]) -> set[int]:
    return {i for needle in needles for i, title in enumerate(haystacks) if needle in title}


@dataclass(frozen=True)
class TitleMatches:
    """Title positions, best first; `words` asked for and `matched` by the best title."""

    order: list[int]
    words: int
    matched: int
    places: tuple[str, ...] = ()  # places in the question, which the titles need not name


def match_titles(
    folded_query: str,
    haystacks: Sequence[str],
    tiers: Sequence[int],
    *,
    stopwords: frozenset[str],
    place_names: Sequence[str] = (),
) -> TitleMatches:
    """Rank titles for a question. `tiers` says which tables are CURRENT, ENDED or ARCHIVED;
    `place_names` are the folded places the question names."""
    tokens = _plain(folded_query).split()
    named = {word for name in place_names for word in _plain(name).split()}
    places = [t for t in tokens if t in named or _singular(t) in _PLACES]
    terms = _question_terms(tokens, stopwords | _QUESTION | set(places))
    if not terms:
        # Only a place, or only small words: they are the question then.
        terms, places = [_needles(token) for token in places or tokens], []
    found = [_titles_with(needles, haystacks) for needles in terms]
    counts: dict[int, int] = {}
    scores: dict[int, float] = {}
    for needles, titles in zip(terms, found, strict=True):
        whole = _titles_with(_whole(needles), haystacks)
        # BM25's rarity weight: "homicide" says more about a title than "rate" does.
        weight = math.log((len(haystacks) - len(titles) + 0.5) / (len(titles) + 0.5) + 1.0)
        for i in titles:
            counts[i] = counts.get(i, 0) + 1
            scores[i] = scores.get(i, 0.0) + (weight if i in whole else _PART * weight)
    if not counts:
        return TitleMatches([], len(terms), 0)
    floor = _CLOSE * max(scores.values())
    kept = [i for i, count in counts.items() if count == len(terms)] or [
        i for i, score in scores.items() if score >= floor
    ]
    opening = [f"|{needle}" for needles in terms for needle in needles]
    local = [_needles(place) for place in places]

    def rank(i: int) -> tuple[bool, float, int, int, bool, int]:
        title = haystacks[i]
        opens = any(start in title for start in opening)  # the table is about the topic
        near = sum(any(needle in title for needle in needles) for needles in local)
        archived = tiers[i] == ARCHIVED
        return (archived, -round(scores[i], 6), tiers[i], -near, not opens, i)

    kept.sort(key=rank)
    return TitleMatches(kept, len(terms), counts[kept[0]], tuple(places))
