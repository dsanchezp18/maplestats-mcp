"""Tests on rows trimmed from the live report pages (2026-09-25)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from maplestats_mcp.modules.competition_bureau import client, constants
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError

_HERE = Path(__file__).parent
_CURRENT = (_HERE / "current.html").read_text(encoding="utf-8")
_ARCHIVE = (_HERE / "archive.html").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _clear_cache():
    cache_module._caches.clear()
    yield


@pytest.fixture
def pages(httpx_mock):
    httpx_mock.add_response(url=constants.CURRENT_URL, text=_CURRENT, is_reusable=True)
    httpx_mock.add_response(url=constants.ARCHIVE_URL, text=_ARCHIVE, is_reusable=True)


def test_current_report_reads_dates_and_ongoing():
    reviews, skipped = client.parse_current(_CURRENT)
    assert len(reviews) == 9  # header and footnote rows skipped
    assert skipped == 0
    ongoing = reviews[0]
    assert ongoing.outcome == "Ongoing" and ongoing.concluded is None
    assert ongoing.opened == date(2026, 8, 10)
    done = next(r for r in reviews if r.parties.startswith("Tamarack"))
    assert done.concluded == date(2026, 9, 21) and done.concluded_month == "2026-09"
    assert done.naics == "2111" and done.outcome == "ARC"


def test_archive_has_months_only():
    reviews = client.parse_archive(_ARCHIVE)
    assert len(reviews) == 5
    assert reviews[0].concluded_month == "2023-04" and reviews[0].opened is None
    assert all(r.report == "archive" for r in reviews)


async def test_search_combines_reports_newest_first(pages):
    result = await client.search_mergers(naics="2111")
    assert [r.parties.split(" /")[0] for r in result.reviews] == [
        "Tamarack Valley Energy Ltd",
        "Crescent Point Resources Partnership",
    ]
    assert result.outcome_counts == {"ARC": 2}


async def test_filters(pages):
    assert (await client.search_mergers("sony tcl")).total_matched == 1  # every word
    assert (await client.search_mergers(outcome="NAL")).total_matched == 2
    ranged = await client.search_mergers(concluded_from="2025-10", concluded_to="2025-10-31")
    assert ranged.total_matched == 3  # a day in a bound is ignored
    closed = await client.search_mergers(include_ongoing=False)
    assert "Ongoing" not in closed.outcome_counts


async def test_french_labels(pages):
    result = await client.search_mergers(outcome="NAL", lang="fr")
    assert result.reviews[0].outcome_label == "Lettre de non-intervention"
    assert result.outcome_legend["ARC"].startswith("Certificat")
    assert (result.provenance.freshness or "").startswith("rapport hebdomadaire")
    assert "mai à octobre 2023" in (result.provenance.limits or "")
    assert (result.provenance.licence or "").startswith("Avis du site Web du gouvernement")


async def test_french_errors(httpx_mock):
    with pytest.raises(InvalidInput, match="^Entrée invalide : competition_bureau : "):
        await client.search_mergers(outcome="merged", lang="fr")
    with pytest.raises(InvalidInput, match="date réelle AAAA-MM"):
        await client.search_mergers(concluded_from="2024-13", lang="fr")
    with pytest.raises(InvalidInput, match="est postérieur à concluded_to"):
        await client.search_mergers(concluded_from="2025-01", concluded_to="2024-01", lang="fr")
    assert httpx_mock.get_requests() == []


async def test_bad_input_and_missing_table(httpx_mock):
    with pytest.raises(InvalidInput):
        await client.search_mergers(outcome="merged")
    with pytest.raises(InvalidInput):
        await client.search_mergers(concluded_from="2020")
    httpx_mock.add_response(url=constants.CURRENT_URL, text="<html></html>")
    httpx_mock.add_response(url=constants.ARCHIVE_URL, text=_ARCHIVE)
    with pytest.raises(UpstreamError, match="no longer has its table"):
        await client.search_mergers()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        # "2024-13" passed the YYYY-MM shape and returned 409 reviews live.
        ("concluded_from", "2024-13"),
        ("concluded_to", "2024-00"),
        ("concluded_from", "2024-02-30"),
        ("concluded_to", "2023-04-31"),
    ],
)
async def test_impossible_months_and_days_raise_before_fetching(httpx_mock, name, value):
    with pytest.raises(InvalidInput, match="real YYYY-MM"):
        await client.search_mergers(**{name: value})
    assert httpx_mock.get_requests() == []


async def test_real_month_and_leap_day_are_accepted(pages):
    assert (await client.search_mergers(concluded_from="2024-02-29")).total_matched >= 0
    assert (await client.search_mergers(concluded_to="2024-12")).total_matched >= 0


# A weekly-report row with four cells used to fail the whole call with a bare
# ValueError ("not enough values to unpack"): `_rows` keeps rows of four or
# more cells for the archive. Which cell is missing cannot be told, so the row
# is left out and counted.


def _with_a_four_cell_row(page: str) -> str:
    row = (
        "<tr><td>Short Row Inc / Other Corp</td><td>2026-09-01</td><td>2026-09-08</td>"
        "<td>2111</td></tr>"
    )
    return (
        page.replace("</tbody>", row + "</tbody>")
        if "</tbody>" in page
        else page.replace("</table>", row + "</table>")
    )


def test_a_four_cell_weekly_row_is_left_out_and_counted():
    page = _with_a_four_cell_row(_CURRENT)
    assert "Short Row Inc" in page
    reviews, skipped = client.parse_current(page)
    assert skipped == 1 and len(reviews) == 9
    assert not any("Short Row" in r.parties for r in reviews)


async def test_search_reports_the_rows_it_left_out(httpx_mock):
    httpx_mock.add_response(
        url=constants.CURRENT_URL, text=_with_a_four_cell_row(_CURRENT), is_reusable=True
    )
    httpx_mock.add_response(url=constants.ARCHIVE_URL, text=_ARCHIVE, is_reusable=True)
    english = await client.search_mergers("tamarack")
    assert english.total_matched == 1
    assert "1 row(s) of the weekly report have fewer than 5 cells" in (
        english.provenance.limits or ""
    )
    french = await client.search_mergers("tamarack", lang="fr")
    assert "1 ligne(s) du rapport hebdomadaire" in (french.provenance.limits or "")


async def test_search_without_short_rows_has_no_such_note(pages):
    result = await client.search_mergers("tamarack")
    assert "left out" not in (result.provenance.limits or "")


# The party filter compared each word as a substring, so "TD" matched every review
# with a "Ltd." company (most rows of both reports) and inflated total_matched and
# outcome_counts. Words are now whole words, with accents and case folded.


async def test_party_word_matches_whole_words_not_substrings_of_ltd(pages):
    result = await client.search_mergers("TD")
    # Only "TD Asset Management"; Tamarack ... Ltd, BWXT Medical Ltd and
    # Wainwright Credit Union Ltd. all contain the letters "td".
    assert [r.parties.split(" /")[0] for r in result.reviews] == ["Pure Industrial"]
    assert result.total_matched == 1
    assert result.outcome_counts == {"ARC": 1}


async def test_party_word_handles_the_punctuation_around_it(pages):
    # "Ltd" finds "Ltd" and "Ltd." but not "Limited".
    assert (await client.search_mergers("ltd")).total_matched == 3
    assert (await client.search_mergers("Ltd.")).total_matched == 3
    # "&" separates words in the report ("Tate & Lyle plc", "KKR & Co. Inc").
    assert (await client.search_mergers("tate & lyle")).total_matched == 1
    assert (await client.search_mergers("kkr & co")).total_matched == 1
    # A part of a name is not a word of it.
    assert (await client.search_mergers("tamar")).total_matched == 0


async def test_party_words_fold_accents_and_case(httpx_mock):
    row = (
        "<tr><td>Société Générale / Banque Nationale du Canada</td><td>2026-09-01</td>"
        "<td>2026-09-08</td><td>5221</td><td>NAL</td></tr>"
    )
    httpx_mock.add_response(
        url=constants.CURRENT_URL,
        text=_CURRENT.replace("</table>", row + "</table>"),
        is_reusable=True,
    )
    httpx_mock.add_response(url=constants.ARCHIVE_URL, text=_ARCHIVE, is_reusable=True)
    for query in ("societe generale", "SOCIÉTÉ", "banque nationale"):
        assert (await client.search_mergers(query)).total_matched == 1, query
    # The accent is folded on the query side too.
    assert (await client.search_mergers("Générale")).total_matched == 1


async def test_party_of_punctuation_only_is_refused_before_fetching(httpx_mock):
    with pytest.raises(InvalidInput, match="no letters or digits"):
        await client.search_mergers("& .")
    with pytest.raises(InvalidInput, match="ne contient ni lettre ni chiffre"):
        await client.search_mergers("&", lang="fr")
    assert httpx_mock.get_requests() == []
