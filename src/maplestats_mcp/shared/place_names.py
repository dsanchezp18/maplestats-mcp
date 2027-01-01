"""Compare names of ridings, people and places however their hyphens are written.

The House of Commons writes "Toronto—Danforth" with an em dash, Elections Canada's files
"Toronto--Danforth" or "Toronto–Danforth", and people "Toronto-Danforth": until 2026-12-25
the last found none of the others, and the empty answer read as a riding without results.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Iterable

from maplestats_mcp.shared.fr_typography import fr_or_en

# Hyphens and dashes of every length, the minus sign, and white space.
_JOINERS = re.compile(r"[\s\-\u2010-\u2015\u2212]+")
_APOSTROPHES = re.compile("['\u2019]")


def fold_name(text: str) -> str:
    """Lower case, no accents, and every run of hyphens, dashes and spaces as one space."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
    return _JOINERS.sub(" ", plain).strip()


def without_apostrophes(text: str) -> str:
    """Each apostrophe, straight or curly, dropped: "Quails' Gate" is "quails gate"."""
    return _APOSTROPHES.sub("", text)


def with_elisions(text: str) -> str:
    """without_apostrophes(text) and, after it, the text with a space for each apostrophe.

    A name kept this way is found by "ottawa" as well as "d'ottawa" in "Ville d'Ottawa".
    """
    joined = without_apostrophes(text)
    if joined == text:
        return text
    return f"{joined} {_APOSTROPHES.sub(' ', text)}"


def closest_note(wanted: str, names: Iterable[str], lang: str) -> str | None:
    """ "No name holds 'X'; the closest are ...", or None when nothing is close."""
    by_fold = {fold_name(n): n for n in names if n}
    close = difflib.get_close_matches(fold_name(wanted), list(by_fold), n=4, cutoff=0.6)
    if not close:
        return None
    listed = "; ".join(" ".join(by_fold[c].split()) for c in close)
    return fr_or_en(
        lang,
        f"No riding is named {wanted!r}; the closest names are {listed}",
        f"Aucune circonscription ne s'appelle {wanted!r} ; les noms les plus proches sont {listed}",
    )
