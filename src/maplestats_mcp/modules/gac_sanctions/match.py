"""How a query compares with the names and aliases of the list.

Names are compared as words: lower case, accents and punctuation dropped, any script kept.
The kinds of match, from closest to loosest, are RANKS; a looser one is never reported as a
closer one, and `similar_spelling` is the only one that accepts a different spelling.

The file writes a record's aliases in one text with no fixed separator (';', ',', '/', line
breaks, 'or', and labels such as 'Russian:'), so that text is cut at all of them, and also
kept whole. A cut can fall inside an alias ('LEVY, Yinon'), so a person's alias of a single
word is never an exact match, and the published text is always returned beside the match.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from functools import lru_cache
from typing import NamedTuple

RANKS = ("exact", "same_words", "all_words", "name_within_query", "similar_spelling")

_WORD = re.compile(r"[^\W_]+")
# Letters NFKD does not take apart, and marks that join a word (O'Neil, Yur'evich).
_LETTERS = str.maketrans(
    {"ł": "l", "ø": "o", "đ": "d", "ı": "i", "æ": "ae", "œ": "oe", "ə": "a"}
    | dict.fromkeys("'’‘ʼʹ`ـ", "")
    | {"ي": "ی", "ى": "ی", "ك": "ک"}
)
# The file mixes Latin look-alikes into Cyrillic words ('Гарa', 'Васiльеўна').
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
_LOOKALIKES = str.maketrans("aceiopxy", "асеіорху")
_LABEL = re.compile(r"\b(?:Belaruss?ian|Russian|Ukrainian|Cyrillic|Arabic|Persian)\s*:\s*")
_CUTS = re.compile(r"[;,/]|\b(?:or|aka|AKA)\b")
# Words that say what a company is, not which one: a cut made only of these is no name.
_GENERIC = frozenset(
    [
        "and",
        "co",
        "company",
        "corp",
        "corporation",
        "de",
        "et",
        "for",
        "group",
        "inc",
        "joint",
        "jsc",
        "la",
        "le",
        "limited",
        "liability",
        "llc",
        "ltd",
        "oao",
        "of",
        "ojsc",
        "ooo",
        "open",
        "pao",
        "pjsc",
        "plc",
        "private",
        "pte",
        "public",
        "stock",
        "the",
        "zao",
        "ао",
        "оао",
        "общество",
        "ограниченнои",
        "ответственностью",
        "ооо",
        "пао",
        "с",
    ]
)
_REPEATED = re.compile(r"(.)\1+")
# Shorter words must be the same: one letter makes another name of them (Kim, Kin).
_SIMILAR_MIN_CHARS = 4


class Variant(NamedTuple):
    """One way a record's name can be written."""

    on: str  # "name" or "alias"
    text: str
    words: tuple[str, ...]
    whole: bool  # False: part of a name, which can hold the query but not equal it


class Match(NamedTuple):
    rank: int  # index in RANKS
    on: str
    text: str


def words(text: str) -> tuple[str, ...]:
    # Letters are translated before NFKD too: it would take an Arabic yeh with hamza apart.
    folded = unicodedata.normalize("NFKD", text.casefold().translate(_LETTERS))
    plain = "".join(c for c in folded if not unicodedata.combining(c)).translate(_LETTERS)
    return tuple(
        word.translate(_LOOKALIKES) if _CYRILLIC.search(word) else word
        for word in _WORD.findall(plain)
    )


def person_variants(last: str, given: str) -> tuple[Variant, ...]:
    """'Given Last' and 'Last, Given': both orders are the published name."""
    if not (last and given):
        text = last or given
        return (Variant("name", text, words(text), True),)
    text = f"{last}, {given}"
    return (
        Variant("name", text, words(f"{given} {last}"), True),
        Variant("name", text, words(text), True),
    )


def entity_variants(name: str) -> tuple[Variant, ...]:
    """The name, and each side of an 'English name/French name'."""
    variants = [Variant("name", name, words(name), True)]
    sides = [side.strip() for side in name.split("/")]
    if len(sides) > 1 and all(len(words(side)) > 1 for side in sides):
        variants += [Variant("name", side, words(side), True) for side in sides]
    return tuple(variants)


def alias_variants(aliases: str, *, person: bool) -> tuple[Variant, ...]:
    """The aliases' text cut into names, and the whole text when it was cut."""
    if not aliases:
        return ()
    pieces = [piece.strip(" .()") for piece in _CUTS.split(_LABEL.sub(";", aliases))]
    variants = []
    for piece in dict.fromkeys(pieces):
        found = words(piece)
        if found and not _GENERIC.issuperset(found):
            whole = len(found) > 1 or not person
            variants.append(Variant("alias", piece, found, whole))
    if len(variants) != 1:
        variants.append(Variant("alias", aliases, words(aliases), False))
    return tuple(variants)


def _distance_within(a: str, b: str, limit: int) -> bool:
    """Whether at most `limit` letters are added, dropped or changed between two words."""
    if abs(len(a) - len(b)) > limit:
        return False
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[-1] + 1, previous[j - 1] + (left != right)))
        if min(current) > limit:
            return False
        previous = current
    return previous[-1] <= limit


@lru_cache(maxsize=50_000)
def _romanized(word: str) -> str:
    """One spelling for the usual romanizations of a sound: Arkady, Arkadiy and Arkadii;
    Yuri and Iurii; Aleksandr and Alexandr."""
    return _REPEATED.sub(r"\1", word.replace("ks", "x").replace("y", "i").replace("j", "i"))


def _similar(a: str, b: str) -> bool:
    """One letter apart once romanized alike, or two in words of eight letters or more."""
    if a == b:
        return True
    if min(len(a), len(b)) < _SIMILAR_MIN_CHARS or any(c.isdigit() for c in a + b):
        return False
    limit = 2 if min(len(a), len(b)) >= 8 else 1
    return _distance_within(_romanized(a), _romanized(b), limit)


class Query:
    """A folded query, with the list's words that are spelled nearly like each of its own."""

    def __init__(self, text: str, vocabulary: set[str]) -> None:
        self.words = words(text)
        self._sorted = sorted(self.words)
        self._counts = Counter(self.words)
        self._near = {
            word: {other for other in vocabulary if _similar(word, other)} for word in self._counts
        }

    def _all_similar(self, variant: Variant) -> bool:
        """Each word of the shorter name has its own word, the same or nearly so, in the
        other. The shorter one is the query, or a whole published name of several words."""
        found = variant.words
        if len(found) < len(self.words) and not (variant.whole and len(found) > 1):
            return False
        left = list(found)
        paired = 0
        # Identical words are paired first, so they are not used up by a similar one.
        for word in sorted(self.words, key=lambda word: word not in found):
            near = self._near[word]
            pick = word if word in left else next((o for o in left if o in near), None)
            if pick is not None:
                left.remove(pick)
                paired += 1
        return paired == min(len(found), len(self.words))

    def _rank(self, variant: Variant) -> int | None:
        found = variant.words
        if variant.whole:
            if found == self.words:
                return 0
            if len(found) == len(self.words) and sorted(found) == self._sorted:
                return 1
        counts = Counter(found)
        if self._counts <= counts:
            return 2
        if variant.whole and len(found) > 1 and counts <= self._counts:
            return 3
        return 4 if self._all_similar(variant) else None

    def best(self, variants: tuple[Variant, ...]) -> Match | None:
        """The closest match among a record's names, its name before its aliases."""
        best: Match | None = None
        for variant in variants:
            rank = self._rank(variant)
            if rank is not None and (best is None or rank < best.rank):
                best = Match(rank, variant.on, variant.text)
        return best


def in_other_script(text: str) -> bool:
    """Whether a query has a letter outside the Latin alphabet."""
    return any(c.isalpha() and "LATIN" not in unicodedata.name(c, "") for c in text)
