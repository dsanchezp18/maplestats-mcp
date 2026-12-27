"""A hyphen at the end of a PDF line: dropped for a split word, kept for a compound.

A line cannot say which it is, so the document does: its own spellings decide first, in
both directions, and a narrow rule covers the rest.
"""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.statcan.reference import pdf
from maplestats_mcp.modules.statcan.reference.__tests__.test_publications import PGDP_PDF, _pdf


def _paragraph(lines: list[str], *other_pages: list[str]) -> str:
    """The one paragraph `lines` make, read with the spellings of the whole document."""
    spellings = pdf._spellings([lines, *other_pages])
    (paragraph,) = pdf._paragraphs(lines, spellings)
    return paragraph


@pytest.mark.parametrize(
    ("lines", "word"),
    [
        (["La sous-", "cription au programme est ouverte."], "souscription"),
        (["Les chiffres sont quasi-", "ment identiques à ceux de l'an dernier."], "quasiment"),
        (["A self-", "ish answer was given."], "selfish"),
    ],
)
def test_a_word_a_typesetter_split_after_a_prefix_is_joined(lines: list[str], word: str) -> None:
    # Typesetters break plain words exactly where a compound would have its hyphen, and
    # nothing in these documents spells the compound.
    paragraph = _paragraph(lines)
    assert word in paragraph
    assert "-" not in paragraph


def test_a_word_split_by_the_typesetter_is_still_joined() -> None:
    lines = [
        "The publication presents statis-",
        "tics for each indus-",
        "try in the province.",
    ]
    paragraph = _paragraph(lines)
    assert "statistics for each industry" in paragraph
    assert "-" not in paragraph


def test_self_and_non_keep_the_hyphen_when_the_second_part_is_a_word_of_the_document() -> None:
    lines = [
        "Estimates of the number of self-",
        "employed workers and of non-",
        "farm payrolls are published monthly in the survey tables",
    ]
    elsewhere = ["An employed person works for pay.", "A farm is a unit of land."]
    paragraph = _paragraph(lines, elsewhere)
    assert "self-employed workers" in paragraph
    assert "non-farm payrolls" in paragraph
    # Nothing else in the document uses "employed" or "farm" on its own: the half of a
    # split word is not a word of the document, so the words are joined.
    alone = _paragraph(lines)
    assert "selfemployed workers" in alone
    assert "nonfarm payrolls" in alone


def test_the_second_part_must_be_a_word_of_four_letters_or_more() -> None:
    lines = ["A self-", "ish answer was given."]
    assert "selfish" in _paragraph(lines, ["An ish is a made-up word."])


def test_a_prefix_that_splits_ordinary_words_needs_the_document_to_hyphenate_it() -> None:
    # "high-" / "est" is the typesetter's split of "highest", so it joins. "well-" /
    # "known" is a compound only because the document writes "well-known" elsewhere.
    lines = ["The high-", "est rate is a well-", "known figure."]
    assert pdf._paragraphs(lines) == ["The highest rate is a wellknown figure."]
    elsewhere = pdf._spellings([["It is a well-known figure"]])
    assert pdf._paragraphs(lines, elsewhere) == ["The highest rate is a well-known figure."]


def test_extract_keeps_compounds_so_a_search_for_them_finds_the_page() -> None:
    page = [
        "Self-employment",
        "In 1999 the number of self-",
        "employed workers outside agriculture, and of non-",
        "farm payrolls, was published for the first time in the monthly tables.",
        "",
        "A part-time job is counted in the survey.",
    ]
    second = [
        "The share of part-",
        "time jobs was estimated from the same tables for the whole of the year.",
        "An employed person and a farm are defined in the glossary.",
    ]
    document = pdf.extract(
        _pdf([page, second]), PGDP_PDF, max_pages=5, max_chars=10**6, seconds=60.0
    )
    text = " ".join(b.text for b in document.page.blocks if b.kind == "text")
    # "employed" and "farm" are words of the second page, so the splits on the first are compounds.
    assert "self-employed workers" in text
    assert "non-farm payrolls" in text
    # "part-time" is written whole on the first page, so the split on the second is a compound.
    assert "share of part-time jobs" in text
