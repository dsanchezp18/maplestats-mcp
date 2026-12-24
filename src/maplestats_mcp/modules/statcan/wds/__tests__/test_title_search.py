"""Plain questions against real StatCan titles (inventory of 2026-12-23)."""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.statcan.wds.client import _STOPWORDS, _fold
from maplestats_mcp.modules.statcan.wds.title_search import (
    ARCHIVED,
    CURRENT,
    ENDED,
    TitleMatches,
    haystack,
    match_titles,
)

# (product id, title, tier)
TABLES = [
    (10100006, "Funds advanced, outstanding balances, and interest rates", CURRENT),
    (10100173, "Municipal operating costs: Water, waste, recreation and culture", CURRENT),
    (11100024, "Low income entry and exit rates of tax filers in Canada", CURRENT),
    (11100036, "Low income rate (1995 income) as a proportion, by household status", ARCHIVED),
    (13100093, "Population who needed immediate care for a minor health problem", ENDED),
    (13100394, "Leading causes of death, total population, by age group", CURRENT),
    (13100834, "Food insecurity by economic family type", CURRENT),
    (16100012, "Manufacturing capacity utilization rates, by industry", CURRENT),
    (17100005, "Population estimates on July 1, by age and gender", CURRENT),
    (18100001, "Monthly average retail prices for gasoline and fuel oil, by geography", CURRENT),
    (18100205, "New housing price index, monthly", CURRENT),
    (18100245, "Monthly average retail prices for selected products", CURRENT),
    (22100127, "Enterprises that offer employees the option to telework by industry", CURRENT),
    (33100490, "Percentage of women and men in management positions", CURRENT),
    (33100491, "Supplementary mental health funding, by province", CURRENT),
    (35100068, "Number, rate and percentage changes in rates of homicide victims", CURRENT),
]


def _search(question: str, places: tuple[str, ...] = ()) -> tuple[list[int], TitleMatches]:
    found = match_titles(
        _fold(question),
        [haystack(_fold(title), "") for _, title, _ in TABLES],
        [tier for *_, tier in TABLES],
        stopwords=_STOPWORDS,
        place_names=places,
    )
    return [TABLES[i][0] for i in found.order], found


@pytest.mark.parametrize(
    ("question", "first"),
    [
        ("cost of eggs", 18100245),
        ("grocery prices", 18100245),
        ("prix des œufs", 18100245),
        ("poverty rate", 11100024),
        ("food bank use", 13100834),
        ("how many people work from home", 22100127),
        ("suicide rate youth", 13100394),
        ("house prices", 18100205),
        ("homicides", 35100068),
        ("population", 17100005),
    ],
)
def test_everyday_questions_find_statcans_wording(question: str, first: int) -> None:
    assert _search(question)[0][0] == first


def test_a_word_matches_only_where_a_title_word_starts() -> None:
    assert 10100173 not in _search("rate")[0]  # "operating"
    assert _search("men")[0] == [33100490]  # not "supplementary mental"


def test_a_whole_word_comes_before_a_longer_one() -> None:
    titles = ["Pension plans | Régimes de rentes", "Average rents for areas"]
    found = match_titles(
        "rent", [haystack(_fold(t), "") for t in titles], [CURRENT] * 2, stopwords=_STOPWORDS
    )
    assert found.order == [1, 0]


def test_a_place_is_reported_and_never_keeps_a_table_out() -> None:
    order, found = _search("homicide rate Winnipeg", ("winnipeg", "manitoba"))
    assert order == [35100068]
    assert (found.words, found.matched, found.places) == (2, 2, ("winnipeg",))


def test_archived_tables_come_last_and_nothing_matches_nothing() -> None:
    assert _search("low income rate")[0][-1] == 11100036
    assert _search("zebras")[0] == []
