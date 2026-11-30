"""Folding and whole-word matching, and the small parsers the layouts share."""

from __future__ import annotations

import math
import re
import unicodedata
from functools import lru_cache

from maplestats_mcp.modules.research_awards import constants

_NOT_WORD = re.compile(r"[^0-9a-z]+")
# Cells that mean "nothing published" in the councils' files.
_EMPTY = frozenset(
    {
        "",
        "na",
        "n/a",
        "nan",
        "null",
        "none",
        "not available",
        "non disponible",
        "no title - aucun titre",
        "no summary - aucun sommaire",
        "no keywords - aucun mot-clé",
        "no keyword - aucun mot-clé",
    }
)


def fold(text: str) -> str:
    """Lower case, accents removed, every run of other characters one space."""
    plain = unicodedata.normalize("NFKD", text.replace("œ", "oe").replace("Œ", "OE"))
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch)).casefold()
    return _NOT_WORD.sub(" ", plain).strip()


@lru_cache(maxsize=65536)
def fold_name(text: str) -> str:
    """fold() for values that repeat on thousands of rows (institutions, programs, provinces)."""
    return fold(text)


def header_key(name: str) -> str:
    """A column name with case, accents, spaces and punctuation removed."""
    return fold(name).replace(" ", "")


def has_phrase(haystack: str, phrase: str) -> bool:
    """`phrase` as whole words, in order, in an already folded haystack."""
    return f" {phrase} " in f" {haystack} "


def has_words(haystack: str, words: list[str]) -> bool:
    """Every word present as a whole word, in any order."""
    padded = f" {haystack} "
    return all(f" {word} " in padded for word in words)


def clean(value: object) -> str:
    """A cell with its whitespace collapsed; the files' "no value" markers become ''."""
    text = " ".join(str(value if value is not None else "").split())
    return "" if text.casefold() in _EMPTY else text


def amount(value: object) -> float | None:
    """A dollar cell as a number: " $302,000.00 ", "24000.0", "(1,250)"; None when absent."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = str(value).replace("$", "").replace(",", "").replace(" ", "").strip()
        negative = text.startswith("(") and text.endswith(")")
        text = text.strip("()").replace(" ", "")
        if text.casefold() in _EMPTY or text == "-":
            return None
        try:
            number = -float(text) if negative else float(text)
        except ValueError:
            return None
    return number if math.isfinite(number) else None


def year(value: object) -> int | None:
    """A fiscal-year cell as its starting year: "2025", "2025.0", "202526" (CIHR)."""
    text = str(value if value is not None else "").strip().split(".")[0]
    if not text.isdigit():
        return None
    if len(text) == 6:
        text = text[:4]
    number = int(text)
    return number if 1900 <= number <= 2200 else None


def fiscal_label(start_year: int) -> str:
    return f"{start_year}-{(start_year + 1) % 100:02d}"


def _province_index() -> dict[str, str]:
    index: dict[str, str] = {}
    for code, en, fr, others in constants.PROVINCES:
        for name in (code, en, fr, *others):
            index[fold(name)] = code
    return index


_PROVINCE_BY_FOLD = _province_index()
PROVINCE_NAMES = {code: (en, fr) for code, en, fr, _ in constants.PROVINCES}


def province_code(*names: str) -> str | None:
    """The two-letter code when a published code or name is one of the 13; else None."""
    for name in names:
        code = _PROVINCE_BY_FOLD.get(fold(name))
        if code:
            return code
    return None
