"""Tests for modules/tc_recalls/client.py, shaped on live 2026-09-23 responses."""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from maplestats_mcp.modules.tc_recalls import client
from maplestats_mcp.modules.tc_recalls.schemas import RecallSearchResult
from maplestats_mcp.shared import cache as cache_module
from maplestats_mcp.shared.errors import InvalidInput, NotFound


@pytest.fixture(autouse=True)
def _clear_cache():
    cache_module._caches.clear()
    yield


def _field(name: str, value: object) -> dict[str, object]:
    return {"Name": name, "Value": {"Type": "System.String", "Literal": value}}


_SEARCH_ROW = [
    _field("Numéro de rappel", "2020236"),
    _field("Nom du manufacturier", "HONDA"),
    _field("Nom de modèle", "CIVIC"),
    _field("Nom de marque", "HONDA"),
    _field("Année", "2019"),
    _field("Date du rappel", "5/28/2020 12:00:00 AM"),
]


def _summary(model: str) -> list[dict[str, object]]:
    return [
        _field("RECALL_NUMBER_NUM", "2020041"),
        _field("CATEGORY_ETXT", "SUV"),
        _field("CATEGORY_FTXT", "Véhicule utilitaire-sport"),
        _field("MAKE_NAME_NM", "HONDA"),
        _field("MODEL_NAME_NM", model),
        _field("DATE_YEAR_CD", "2020"),
        _field("UNIT_AFFECTED_NBR", "596"),
        _field("COMMENT_ETXT", "Issue: label ink."),
        _field("COMMENT_FTXT", "Problème : encre."),
        _field("RECALL_DATE_DTE", "2/6/2020 12:00:00 AM"),
    ]


def _row(number: str, day: str) -> list[dict[str, object]]:
    return [
        _field("Recall number", number),
        _field("Manufacturer Name", "FORD"),
        _field("Model name", "F-150"),
        _field("Make name", "FORD"),
        _field("Year", "2020"),
        _field("Recall date", day),
    ]


async def test_search_builds_path_and_reads_positional_columns(httpx_mock):
    httpx_mock.add_response(url=re.compile(r".*2019-2020\?.*"), json={"ResultSet": [_SEARCH_ROW]})
    result = await client.search(
        make="Land Rover", model="Civic", year_from=2019, year_to=2020, limit=5, lang="fr"
    )
    row = result.recalls[0]
    assert (row.recall_number, row.model, row.model_year) == ("2020236", "CIVIC", 2019)
    assert row.recall_date == date(2020, 5, 28)
    assert (result.total_matched, result.has_more) == (1, False)
    url = urlparse(str(httpx_mock.get_requests()[-1].url))
    assert url.path.endswith(
        "/fra/vehicle-recall-database/recall/make-name/land%20rover/model-name/civic/year-range/2019-2020"
    )
    # Every matching row is read (pages of 5000) so the result can be sorted.
    assert parse_qs(url.query) == {"limit": ["5000"], "page": ["1"]}


@pytest.fixture
def newest_year(monkeypatch):
    """Pins the newest model year, so the tests do not depend on today's date."""
    monkeypatch.setattr(client, "_newest_model_year", lambda: 2027)
    return 2027


async def test_a_lone_year_from_runs_to_the_newest_model_year(httpx_mock, newest_year):
    # year_from=2019 alone used to search /year-range/2019-2019, so "2019 and later"
    # silently returned 2019 only.
    httpx_mock.add_response(
        url=re.compile(r".*/year-range/2019-2027\?.*"), json={"ResultSet": [_SEARCH_ROW]}
    )
    result = await client.search(make="Honda", year_from=2019)
    url = urlparse(str(httpx_mock.get_requests()[-1].url))
    assert url.path.endswith("/make-name/honda/year-range/2019-2027")
    # The effective range is said where a reader looks first and in provenance.
    assert result.note is not None and "model years 2019 to 2027" in result.note
    assert "model years 2019 to 2027" in (result.provenance.limits or "")


async def test_a_lone_year_to_starts_at_the_oldest_model_year(httpx_mock, newest_year):
    httpx_mock.add_response(
        url=re.compile(r".*/year-range/1900-2019\?.*"), json={"ResultSet": [_SEARCH_ROW]}
    )
    result = await client.search(make="Honda", year_to=2019)
    url = urlparse(str(httpx_mock.get_requests()[-1].url))
    assert url.path.endswith("/year-range/1900-2019")
    assert result.note is not None and "model years 1900 to 2019" in result.note


async def test_a_lone_year_from_after_the_newest_year_is_not_inverted(httpx_mock, newest_year):
    # A year past the newest one is a range of its own, not "year_from after year_to".
    httpx_mock.add_response(url=re.compile(r".*/year-range/2030-2030\?.*"), json={"ResultSet": []})
    result = await client.search(year_from=2030)
    assert result.total_matched == 0 and result.note is not None


async def test_both_years_given_need_no_range_note(httpx_mock, newest_year):
    httpx_mock.add_response(
        url=re.compile(r".*/year-range/2019-2020\?.*"), json={"ResultSet": [_SEARCH_ROW]}
    )
    result = await client.search(make="Honda", year_from=2019, year_to=2020)
    assert "model years" not in (result.note or "")


async def test_a_lone_year_range_note_in_french(httpx_mock, newest_year):
    httpx_mock.add_response(
        url=re.compile(r".*/year-range/2019-2027\?.*"), json={"ResultSet": [_SEARCH_ROW]}
    )
    result = await client.search(make="Honda", year_from=2019, lang="fr")
    assert result.note is not None and "années-modèles 2019 à 2027" in result.note


@pytest.mark.parametrize(
    ("year_from", "year_to"), [(1800, None), (None, 1800), (2150, None), (None, 2150)]
)
async def test_a_lone_year_outside_the_accepted_range_is_invalid(newest_year, year_from, year_to):
    with pytest.raises(InvalidInput, match="Invalid model-year range"):
        await client.search(make="Honda", year_from=year_from, year_to=year_to)


async def test_search_is_newest_first_with_a_total(httpx_mock):
    # Live 2026-10-03: a make-only Ford search came back oldest first (1975)
    # with no total, so recent recalls were out of reach.
    rows = [_row("1975001", "1/2/1975 12:00:00 AM"), _row("2026100", "9/1/2026 12:00:00 AM")]
    rows.append(_row("2010050", "3/3/2010 12:00:00 AM"))
    httpx_mock.add_response(json={"ResultSet": rows})
    result = await client.search(make="Ford", limit=2)
    assert [r.recall_number for r in result.recalls] == ["2026100", "2010050"]
    assert (result.total_matched, result.has_more, result.order) == (3, True, "newest")
    assert "entries 1 to 2 of 3" in (result.provenance.limits or "")
    oldest = await client.search(make="Ford", limit=2, order="oldest", page=2)
    assert [r.recall_number for r in oldest.recalls] == ["2026100"]
    assert oldest.has_more is False


async def test_search_past_the_page_cap_says_so(httpx_mock, monkeypatch):
    monkeypatch.setattr(client.constants, "FETCH_PAGE_SIZE", 2)
    monkeypatch.setattr(client.constants, "FETCH_PAGES_MAX", 1)
    rows = [_row("1975001", "1/2/1975 12:00:00 AM"), _row("1976001", "1/2/1976 12:00:00 AM")]
    httpx_mock.add_response(json={"ResultSet": rows})
    result = await client.search(make="Ford", limit=5)
    assert result.all_rows_read is False and result.total_matched == 2
    assert (result.note or "").startswith("only the first 2 matching rows")
    assert (result.provenance.limits or "").count("only the first 2") == 1
    assert result.provenance.limits and "lower bound" in result.provenance.limits


async def test_unknown_make_is_invalid_input(httpx_mock):
    httpx_mock.add_response(json={"ResultSet": []})
    with pytest.raises(InvalidInput, match="check the spelling"):
        await client.search(make="Hondaa")


async def test_known_make_without_a_matching_model_gets_a_note(httpx_mock):
    httpx_mock.add_response(url=re.compile(r".*/model-name/.*"), json={"ResultSet": []})
    httpx_mock.add_response(
        url=re.compile(r".*/make-name/ford\?.*"), json={"ResultSet": [_row("1", "1/1/2020")]}
    )
    result = await client.search(make="Ford", model="NoSuchModel")
    assert result.total_matched == 0
    assert result.note is not None and "model spelling" in result.note


async def test_description_line_breaks_are_lf(httpx_mock):
    summary = _summary("PILOT")
    summary[7] = _field("COMMENT_ETXT", "Issue: label ink.\r\nRisk: none.\r\n")
    httpx_mock.add_response(json={"ResultSet": [summary]})
    detail = await client.get_recall("2020041")
    assert detail.description == "Issue: label ink.\nRisk: none."


async def test_get_recall_merges_vehicles_and_picks_language(httpx_mock):
    httpx_mock.add_response(json={"ResultSet": [_summary("PILOT"), _summary("PASSPORT")]})
    detail = await client.get_recall("2020041", lang="fr")
    assert detail.category == "Véhicule utilitaire-sport"
    assert detail.description == "Problème : encre."
    assert detail.units_affected == 596
    assert [v.model for v in detail.affected_vehicles] == ["PASSPORT", "PILOT"]


async def test_empty_result_set_and_validation(httpx_mock):
    httpx_mock.add_response(json={"ResultSet": []})
    with pytest.raises(NotFound):
        await client.get_recall("1")
    with pytest.raises(InvalidInput):
        await client.get_recall("abc")
    with pytest.raises(InvalidInput, match="at least"):
        await client.search()
    with pytest.raises(InvalidInput):
        await client.search(make="../etc")
    with pytest.raises(InvalidInput):
        await client.search(year_from=2020, year_to=2010)


async def test_dot_only_make_or_model_is_rejected_not_normalised_away():
    # httpx resolves "." and ".." out of the URL path, which would drop the filter.
    for dots in (".", "..", "..."):
        with pytest.raises(InvalidInput, match="unsupported characters"):
            await client.search(make=dots)
        with pytest.raises(InvalidInput, match="unsupported characters"):
            await client.search(make="Honda", model=dots)


async def test_provenance_reports_cache_hits(httpx_mock):
    httpx_mock.add_response(url=re.compile(r".*page=1.*"), json={"ResultSet": [_SEARCH_ROW]})
    first = await client.search(make="Honda", year_from=2019, year_to=2019)
    second = await client.search(make="Honda", year_from=2019, year_to=2019)
    assert (first.provenance.cached, second.provenance.cached) == (False, True)


async def test_french_note_errors_and_provenance(httpx_mock):
    httpx_mock.add_response(json={"ResultSet": [_SEARCH_ROW]})
    result = await client.search(make="Honda", lang="fr")
    assert result.recalls[0].make == "HONDA"
    assert result.note is not None and "sans traduction" in result.note
    assert "identiques en français et en anglais\xa0:" in result.note
    assert (result.provenance.limits or "").startswith("Requête\xa0: GET")
    assert "Licence du gouvernement ouvert – Canada" in (result.provenance.licence or "")
    with pytest.raises(InvalidInput, match=r"Entrée invalide\xa0: indiquez au moins"):
        await client.search(lang="fr")
    with pytest.raises(InvalidInput, match="inversez-les"):
        await client.search(year_from=2020, year_to=2010, lang="fr")
    with pytest.raises(InvalidInput, match="composé de chiffres"):
        await client.get_recall("abc", lang="fr")


async def test_french_not_found(httpx_mock):
    httpx_mock.add_response(json={"ResultSet": []})
    with pytest.raises(NotFound, match="aucun rappel 1 chez Transports Canada"):
        await client.get_recall("1", lang="fr")


async def test_english_messages_are_unchanged(httpx_mock):
    httpx_mock.add_response(json={"ResultSet": [_SEARCH_ROW]})
    result = await client.search(make="Honda")
    assert result.note is None
    assert (result.provenance.limits or "").startswith("Request: GET")
    assert (result.provenance.licence or "").startswith("Open Government Licence")
    with pytest.raises(InvalidInput) as info:
        await client.search(year_from=2020, year_to=2010)
    assert str(info.value) == (
        "year_from (2020) is after year_to (2010); swap them or widen the range."
    )
    with pytest.raises(InvalidInput) as info:
        await client.search()
    assert str(info.value) == "Give at least a make, a model, or a model-year range."


def _model_year_rows() -> list[list[dict[str, object]]]:
    """Live 2026-11-28: the search lists a recall once per affected model and model year,
    so one recall number repeats (make=Honda, year_to=2005, limit=50 came back as 50 rows
    holding 5 recall numbers, one of them 20 times). Three recalls here, six entries."""
    return [
        _row("2005003", "3/1/2005 12:00:00 AM"),
        _row("2005003", "3/1/2005 12:00:00 AM"),
        _row("2005003", "3/1/2005 12:00:00 AM"),
        _row("2005002", "2/1/2005 12:00:00 AM"),
        _row("2005002", "2/1/2005 12:00:00 AM"),
        _row("2005001", "1/1/2005 12:00:00 AM"),
    ]


async def test_search_counts_entries_not_recalls_and_names_the_distinct_recalls(httpx_mock):
    httpx_mock.add_response(json={"ResultSet": _model_year_rows()})
    result = await client.search(make="Ford", limit=4)
    # Rows are kept (one per model and model year); the words and numbers are honest.
    assert result.returned_count == 4 and result.total_matched == 6
    assert result.distinct_recalls == 2
    assert result.note is not None
    assert "entries 1 to 4 of 6" in result.note
    assert "one per model and model year" in result.note
    assert "2 distinct recalls on this page" in result.note
    assert "recalls 1 to" not in result.note
    assert "entries 1 to 4 of 6" in (result.provenance.limits or "")


async def test_a_page_of_one_recall_says_one_distinct_recall(httpx_mock):
    httpx_mock.add_response(json={"ResultSet": _model_year_rows()})
    result = await client.search(make="Ford", limit=3)
    assert result.distinct_recalls == 1
    assert result.note is not None and "1 distinct recall on this page" in result.note


async def test_the_last_page_with_repeated_recalls_still_says_so(httpx_mock):
    httpx_mock.add_response(json={"ResultSet": _model_year_rows()})
    result = await client.search(make="Ford", limit=50)
    assert result.has_more is False and result.distinct_recalls == 3
    assert result.note is not None
    assert "6 entries" in result.note and "3 distinct recalls" in result.note
    # Every row is still there: nothing is deduplicated away.
    assert [r.recall_number for r in result.recalls].count("2005003") == 3


async def test_distinct_recalls_in_french(httpx_mock):
    httpx_mock.add_response(json={"ResultSet": _model_year_rows()})
    page = await client.search(make="Ford", limit=3, lang="fr")
    assert page.note is not None
    assert "entrées 1 à 3 sur 6" in page.note
    assert "1 rappel distinct sur cette page" in page.note
    last = await client.search(make="Ford", limit=50, lang="fr")
    assert last.note is not None
    assert "6 entrées" in last.note and "3 rappels distincts" in last.note


def test_total_matched_is_described_as_entries_not_recalls():
    fields = RecallSearchResult.model_fields
    assert "model-year entries" in (fields["total_matched"].description or "").lower()
    assert "not recalls" in (fields["total_matched"].description or "")
    assert "distinct" in (fields["distinct_recalls"].description or "").lower()


async def test_distinct_recalls_total_counts_across_pages_where_page_counts_cannot(httpx_mock):
    # A recall can span two pages (here 2005002 does), so the page counts, 2 and 2, do not
    # sum to the 3 recalls that matched: the total over every row read is its own field.
    httpx_mock.add_response(json={"ResultSet": _model_year_rows()})
    first = await client.search(make="Ford", limit=4)
    second = await client.search(make="Ford", limit=4, page=2)
    assert (first.distinct_recalls, second.distinct_recalls) == (2, 2)
    assert first.distinct_recalls_total == second.distinct_recalls_total == 3
    assert first.note is not None
    assert "3 in all (distinct_recalls_total)" in first.note
    assert "at least" not in first.note


async def test_distinct_recalls_total_is_a_lower_bound_when_rows_were_not_all_read(
    httpx_mock, monkeypatch
):
    monkeypatch.setattr(client.constants, "FETCH_PAGE_SIZE", 3)
    monkeypatch.setattr(client.constants, "FETCH_PAGES_MAX", 1)
    httpx_mock.add_response(json={"ResultSet": _model_year_rows()[:3]})
    result = await client.search(make="Ford", limit=2)
    assert result.all_rows_read is False and result.distinct_recalls_total == 1
    assert result.note is not None
    assert "total_matched and distinct_recalls_total are lower bounds" in result.note
    assert "at least 1 in all (distinct_recalls_total)" in result.note
    fields = RecallSearchResult.model_fields
    assert "lower bound" in (fields["distinct_recalls_total"].description or "")


async def test_distinct_recalls_total_in_french(httpx_mock, monkeypatch):
    httpx_mock.add_response(json={"ResultSet": _model_year_rows()})
    page = await client.search(make="Ford", limit=4, lang="fr")
    assert page.note is not None
    assert "3 au total (distinct_recalls_total)" in page.note
    monkeypatch.setattr(client.constants, "FETCH_PAGE_SIZE", 3)
    monkeypatch.setattr(client.constants, "FETCH_PAGES_MAX", 1)
    cache_module._caches.clear()
    httpx_mock.add_response(json={"ResultSet": _model_year_rows()[:3]})
    partial = await client.search(make="Ford", limit=2, lang="fr")
    assert partial.note is not None
    assert "au moins 1 au total (distinct_recalls_total)" in partial.note
    assert "distinct_recalls_total sont donc des minimums" in partial.note


async def test_distinct_recalls_ignore_case_and_spaces_and_skip_a_missing_number(httpx_mock):
    # " 2005003" and "r-1"/"R-1" name one recall each; a null number is no recall, and is
    # not the text "None".
    rows = [
        _row(" 2005003", "3/1/2005 12:00:00 AM"),
        _row("2005003", "3/1/2005 12:00:00 AM"),
        _row("r-1", "2/1/2005 12:00:00 AM"),
        _row("R-1 ", "2/1/2005 12:00:00 AM"),
        _row("x", "1/1/2005 12:00:00 AM"),
    ]
    rows[4][0] = _field("Recall number", None)
    httpx_mock.add_response(json={"ResultSet": rows})
    result = await client.search(make="Ford", limit=50)
    assert result.distinct_recalls == 2 and result.distinct_recalls_total == 2
    assert [r.recall_number for r in result.recalls].count("None") == 0
    assert "" in [r.recall_number for r in result.recalls]
