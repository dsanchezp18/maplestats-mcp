"""Tests for who/client.py, with rows cut from the live GHO OData API (2026-11-29).

The quirks covered are the ones read live: an unknown indicator is HTTP 404 with an empty
body, a cut-off body answers HTTP 200 (`/api/Region`), text answers ("Yes", a dash, a
number held as text) have no NumericValue, bounds are fields of a row and one is written
">98", a span of years has TimeDim at its end, projections are marked only in a comment,
two data sources can report one year, SEX can be any of three slots or absent, and a
request with an explicit $top above 1000 is refused while one with none is not paged.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import httpx
import pytest

from maplestats_mcp.modules.who import client, constants
from maplestats_mcp.modules.who.__tests__.fake_gho import FIXTURE, FakeGho, make_row
from maplestats_mcp.shared.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)

# How WHO marks a projection: only in the row's Comments (checked live 2026-11-29).
PROJECTION = "This is a projection."


@pytest.fixture
def fake(httpx_mock) -> FakeGho:
    server = FakeGho()
    httpx_mock.add_callback(server, is_reusable=True, is_optional=True)
    return server


@pytest.fixture(autouse=True)
def fixed_year(monkeypatch):
    # The rows are WHO's of 2026-11-29: "this year" must not move with the clock.
    monkeypatch.setattr(client, "_this_year", lambda: 2026)


def _breakdown_filter(*codes: str) -> str:
    """The peer filter's breakdown part for these codes: each in any of the three Dim slots
    (SEX is Dim2, not Dim1, in a few live rows)."""
    clauses = [
        "(" + " or ".join(f"Dim{slot} eq '{code}'" for slot in (1, 2, 3)) + ")" for code in codes
    ]
    return "(" + " and ".join(clauses) + ")"


_UNSPLIT = "(Dim1 eq null and Dim2 eq null and Dim3 eq null)"


def _json_answer(body: bytes, status: int = 200):
    return lambda request: httpx.Response(
        status, content=body, headers={"content-type": "application/json"}
    )


# ----------------------------------------------------------------------------- search


async def test_search_requires_every_word_and_hides_archived_indicators(fake):
    result = await client.search_indicators("total alcohol consumption litres")
    assert [i.code for i in result.indicators] == ["SA_0000001760"]
    assert result.total_matches == 1
    # The archived twin shares the name but is left out (and counted in coverage).
    assert "1 archived" in (result.provenance.coverage or "")
    twin = await client.search_indicators("SA_0000001760_ARCHIVED")
    assert [i.code for i in twin.indicators] == ["SA_0000001760"]
    assert twin.ignored_words == ["archived"]


async def test_search_ranks_name_hits_and_puts_an_exact_code_first(fake):
    by_words = await client.search_indicators("life expectancy")
    assert {i.code for i in by_words.indicators} == {
        "WHOSIS_000001",
        "WHOSIS_000015",
        "WHOSIS_000002",
    }
    # The shortest name first among equal matches.
    assert by_words.indicators[0].code == "WHOSIS_000001"
    exact = await client.search_indicators("whosis_000002")
    assert [i.code for i in exact.indicators] == ["WHOSIS_000002"]


async def test_search_reads_entities_and_collapses_double_spaces(fake):
    mean_bmi = await client.search_indicators("mean BMI crude")
    assert mean_bmi.indicators[0].name == "Mean BMI (kg/m²) (crude estimate)"
    poverty = await client.search_indicators("poverty line household expenditures")
    assert poverty.indicators
    assert all("  " not in i.name for i in poverty.indicators)


async def test_search_ignores_words_in_no_name_and_says_so(fake):
    result = await client.search_indicators("Canada suicide rate")
    assert result.ignored_words == ["canada"]
    assert {i.code for i in result.indicators} == {"MH_12", "SDGSUICIDE"}
    assert "canada" in result.notes[0]
    empty = await client.search_indicators("zzzzqq")
    assert empty.indicators == [] and empty.total_matches == 0
    assert any("English" in note for note in empty.notes)


async def test_search_truncation_is_stated(fake):
    result = await client.search_indicators("life expectancy", limit=1)
    assert len(result.indicators) == 1 and result.total_matches == 3
    assert "Returned the first 1 of 3" in (result.provenance.limits or "")


async def test_search_rejects_empty_queries_and_a_zero_limit(fake):
    with pytest.raises(InvalidInput, match="Give words"):
        await client.search_indicators("   ")
    with pytest.raises(InvalidInput, match="Give words"):
        await client.search_indicators("of the")
    with pytest.raises(InvalidInput, match="limit"):
        await client.search_indicators("life", limit=0)


async def test_search_in_french_has_french_notes_and_terms(fake):
    result = await client.search_indicators("espérance de vie", lang="fr")
    assert result.total_matches == 0
    assert any("anglais" in note for note in result.notes)
    assert "Conditions d'utilisation de l'OMS" in (result.provenance.licence or "")
    assert " " in (result.provenance.licence or "")
    assert result.provenance.lang == "fr"


async def test_the_indicator_list_is_cached(fake):
    first = await client.search_indicators("life")
    second = await client.search_indicators("suicide")
    assert first.provenance.cached is False and second.provenance.cached is True
    assert fake.paths().count("Indicator") == 1


# --------------------------------------------------------- bodies that are not answers


async def test_a_web_page_with_http_200_is_an_upstream_error_and_is_not_cached(fake):
    page = b"<html><head><title>Service unavailable</title></head><body>Maintenance</body></html>"
    fake.overrides["indicator"] = lambda request: httpx.Response(
        200, content=page, headers={"content-type": "text/html"}
    )
    with pytest.raises(UpstreamError, match="did not return JSON"):
        await client.search_indicators("life")
    with pytest.raises(UpstreamError):
        await client.search_indicators("life")
    assert fake.paths().count("Indicator") == 2


async def test_a_body_cut_off_after_value_is_an_upstream_error(fake):
    # /api/Region answered exactly this with HTTP 200 on 2026-11-29.
    cut = b'{"@odata.context":"https://ghoapi.azureedge.net/api/$metadata#Region","value":['
    fake.overrides["dimension"] = _json_answer(cut)
    with pytest.raises(UpstreamError, match="did not return JSON"):
        await client.list_dimensions()


@pytest.mark.parametrize(
    "body",
    [b"", b"null", b"[]", b"{}", b'{"value": "x"}', b'{"value": [1, 2]}'],
    ids=["empty", "null", "list", "no-value", "value-not-a-list", "rows-not-objects"],
)
async def test_answers_of_the_wrong_shape_are_upstream_errors(fake, body):
    fake.overrides["indicator"] = _json_answer(body)
    with pytest.raises(UpstreamError):
        await client.search_indicators("life")


async def test_an_error_object_in_a_200_answer_is_an_upstream_error(fake):
    fake.overrides["indicator"] = _json_answer(b'{"error": {"message": "Backend is down"}}')
    with pytest.raises(UpstreamError, match="Backend is down"):
        await client.search_indicators("life")


async def test_an_empty_indicator_list_is_an_upstream_error(fake):
    fake.overrides["indicator"] = _json_answer(b'{"value": []}')
    with pytest.raises(UpstreamError, match="came back empty"):
        await client.search_indicators("life")


async def test_a_server_error_is_unavailable(httpx_mock):
    httpx_mock.add_response(status_code=503, text="down", is_reusable=True)
    with pytest.raises(UpstreamUnavailable, match="HTTP 503"):
        await client.get_indicator("WHOSIS_000001")


async def test_an_odata_error_shows_its_message_and_never_its_stack_trace(fake):
    # WHO's real 400 for "$top above 1000" (its innererror carries a stack trace).
    fake.overrides["whosis_000001"] = lambda request: httpx.Response(400, json=FIXTURE["error_400"])
    with pytest.raises(UpstreamError) as raised:
        await client.get_indicator("WHOSIS_000001")
    assert "limit of '1000'" in str(raised.value)
    assert "Microsoft" not in str(raised.value) and "stacktrace" not in str(raised.value)


async def test_a_data_page_without_a_row_count_is_an_upstream_error(fake):
    fake.overrides["whosis_000001"] = _json_answer(b'{"value": []}')
    with pytest.raises(UpstreamError, match="no row count"):
        await client.get_indicator("WHOSIS_000001")


async def test_a_series_short_of_its_count_is_an_upstream_error(fake):
    rows = FIXTURE["rows"]["WHOSIS_000001"][:2]
    fake.overrides["whosis_000001"] = lambda request: httpx.Response(
        200, json={"@odata.count": 5, "value": rows}
    )
    with pytest.raises(UpstreamError, match="read 2 of 5 rows"):
        await client.get_indicator("WHOSIS_000001")


async def test_the_licence_texts_state_who_terms_and_its_right_to_withdraw(fake):
    # WHO's data terms (clause 10): WHO may modify or discontinue the data, with or without
    # notice. The CC BY-NC-SA 3.0 IGO of WHO's publications is not these terms' licence.
    assert "withdraw access" in constants.LICENCE
    assert "retirer l'accès" in constants.LICENCE_FR
    for text in (constants.LICENCE, constants.LICENCE_FR):
        assert "CC BY" not in text and "IGO" not in text
    english = await client.get_indicator("WHOSIS_000001", most_recent=1)
    french = await client.get_indicator("WHOSIS_000001", most_recent=1, lang="fr")
    assert "withdraw access" in (english.provenance.licence or "")
    assert "retirer l'accès" in (french.provenance.licence or "")


# ------------------------------------------------------------------------ get_indicator


async def test_canada_series_has_sex_labels_bounds_and_provenance(fake):
    result = await client.get_indicator("WHOSIS_000001")
    assert result.indicator_name == "Life expectancy at birth (years)"
    assert (result.place.code, result.place.name, result.place.kind) == (
        "CAN",
        "Canada",
        "country",
    )
    assert result.place.who_region == "Americas"
    # Three years x three sexes; the bounds are fields of a row, never rows of their own.
    assert result.returned_count == 9 and result.latest_year == 2023
    latest = [o for o in result.observations if o.year == 2023]
    assert {(o.sex, o.value, o.low, o.high) for o in latest} == {
        ("Both sexes", 81.4, 80.6, 82.2),
        ("Female", 83.4, 82.7, 84.2),
        ("Male", 79.3, 78.5, 80.2),
    }
    assert {o.value_text for o in latest} >= {"81.4 [80.6-82.2]"}
    assert [o.year for o in result.observations] == sorted(o.year for o in result.observations)
    assert [(d.code, [v.label for v in d.values]) for d in result.dimensions] == [
        ("SEX", ["Both sexes", "Female", "Male"])
    ]
    assert result.provenance.as_of is not None and result.provenance.as_of.year == 2026
    assert result.provenance.url == (
        "https://ghoapi.azureedge.net/api/WHOSIS_000001?$filter=SpatialDim%20eq%20'CAN'"
    )
    assert "WHO, Life expectancy at birth (years) [WHOSIS_000001]" in result.citation
    assert "accessed" in result.citation


async def test_the_provenance_carries_who_terms_and_is_not_commercial(fake):
    result = await client.get_indicator("WHOSIS_000001", most_recent=1)
    licence = result.provenance.licence or ""
    assert "public health purposes" in licence
    assert constants.TERMS_URL in licence
    assert "WHO, [title of dataset], [year], [date of access]" in licence
    assert result.provenance.commercial_use == "not_allowed"
    assert result.provenance.source == "who-gho"
    assert "English" in (result.provenance.coverage or "")


async def test_the_licence_is_in_french_for_a_french_call(fake):
    result = await client.get_indicator("WHOSIS_000001", most_recent=1, lang="fr")
    assert (result.provenance.licence or "").startswith("Conditions d'utilisation de l'OMS")
    assert result.citation.startswith("OMS, Life expectancy at birth")
    assert "consulté le" in result.citation
    assert result.provenance.lang == "fr"
    assert result.provenance.commercial_use == "not_allowed"


async def test_years_and_sex_filters(fake):
    result = await client.get_indicator(
        "WHOSIS_000001", start_year=2022, end_year=2023, sex="female"
    )
    assert [(o.year, o.sex) for o in result.observations] == [(2022, "Female"), (2023, "Female")]
    sent = fake.data_requests("WHOSIS_000001")[-1].url.params["$filter"]
    assert sent == "SpatialDim eq 'CAN' and TimeDim ge 2022 and TimeDim le 2023"
    last = await client.get_indicator("WHOSIS_000001", most_recent=2, sex="both")
    assert [o.year for o in last.observations] == [2022, 2023]


async def test_the_code_is_case_insensitive_and_a_name_picks_the_country(fake):
    result = await client.get_indicator(
        "whosis_000001", country="United States", most_recent=1, sex="both"
    )
    assert result.indicator_code == "WHOSIS_000001"
    assert (result.place.code, result.place.name) == ("USA", "United States of America")
    assert result.observations[0].value == 78.5


@pytest.mark.parametrize(
    ("text", "code", "kind"),
    [
        ("AMR", "AMR", "region"),
        ("europe", "EUR", "region"),
        ("world", "GLOBAL", "global"),
        ("GLOBAL", "GLOBAL", "global"),
        ("WB_HI", "WB_HI", "income_group"),
        ("high income", "WB_HI", "income_group"),
        ("UK", "GBR", "country"),
        ("United Kingdom", "GBR", "country"),
        ("South Korea", "KOR", "country"),
        ("Russia", "RUS", "country"),
        ("Turkey", "TUR", "country"),
        ("Vietnam", "VNM", "country"),
        ("Iran", "IRN", "country"),
        ("Netherlands", "NLD", "country"),
        ("canada", "CAN", "country"),
        ("Guinea", "GIN", "country"),
        ("Guinea-Bissau", "GNB", "country"),
    ],
)
async def test_places_resolve_by_code_name_alias_and_group(fake, text, code, kind):
    place = await client._resolve_place(text, "en")
    assert (place.code, place.kind) == (code, kind)


async def test_an_unknown_or_ambiguous_place_is_invalid_input(fake):
    with pytest.raises(InvalidInput, match="not a WHO country, region or income group"):
        await client._resolve_place("Atlantis", "en")
    with pytest.raises(InvalidInput, match="matches several WHO places"):
        await client._resolve_place("Republic", "en")
    with pytest.raises(InvalidInput, match="must not be empty"):
        await client._resolve_place("  ", "en")


async def test_regions_and_the_world_are_read_by_their_codes(fake):
    america = await client.get_indicator("WHOSIS_000001", country="Americas", sex="both")
    assert america.place.kind == "region"
    assert [(o.year, o.value) for o in america.observations][-1] == (2023, 77.0)
    world = await client.get_indicator("WHOSIS_000001", country="world", most_recent=1, sex="both")
    assert world.place.code == "GLOBAL" and world.observations[0].value == 73.3
    assert fake.data_requests("WHOSIS_000001")[-1].url.params["$filter"] == (
        "SpatialDim eq 'GLOBAL'"
    )


async def test_text_answers_have_no_number_and_say_so(fake):
    result = await client.get_indicator("NCD_CCS_AlcPlan")
    assert {o.value_text for o in result.observations} <= {"Yes", "No", "Partially"}
    assert all(o.value is None for o in result.observations)
    assert any("value_text" in note for note in result.notes)


async def test_rows_with_neither_number_nor_text_are_left_out_and_counted(fake):
    # SA_0000001551 for Canada: one row with no value at all, "Yes", and "No data".
    result = await client.get_indicator("SA_0000001551")
    assert sorted(o.value_text or "" for o in result.observations) == ["No data", "Yes"]
    assert any("1 more row(s)" in note for note in result.notes)


async def test_a_non_finite_or_non_numeric_number_is_no_value(fake):
    body = (
        b'{"@odata.count": 3, "value": ['
        b'{"Id": 1, "SpatialDimType": "COUNTRY", "SpatialDim": "CAN", "TimeDim": 2020,'
        b' "Value": "12.5", "NumericValue": NaN, "Low": Infinity, "High": 14.0},'
        b'{"Id": 2, "SpatialDimType": "COUNTRY", "SpatialDim": "CAN", "TimeDim": 2021,'
        b' "Value": "n/a", "NumericValue": "n/a", "Low": null, "High": null},'
        b'{"Id": 3, "SpatialDimType": "COUNTRY", "SpatialDim": "CAN", "TimeDim": 2022,'
        b' "Value": "7", "NumericValue": "7.5", "Low": null, "High": null}]}'
    )
    fake.overrides["whosis_000015"] = _json_answer(body)
    result = await client.get_indicator("WHOSIS_000015")
    by_year = {o.year: o for o in result.observations}
    assert by_year[2020].value is None and by_year[2020].value_text == "12.5"
    # A bound is kept only as one of a pair of finite numbers.
    assert by_year[2020].low is None and by_year[2020].high is None
    assert by_year[2021].value is None and by_year[2021].value_text == "n/a"
    assert by_year[2022].value == 7.5


def test_finite_reads_only_finite_numbers():
    assert client._finite(7) == 7.0
    assert client._finite("7.25") == 7.25
    for bad in (None, True, "NaN", "inf", "-Infinity", float("nan"), float("inf"), "Yes", "", "—"):
        assert client._finite(bad) is None


async def test_a_greater_than_bound_keeps_its_sign_in_the_text(fake):
    result = await client.get_indicator("HIV_STATUSKNOWNART")
    capped = next(o for o in result.observations if o.value_text and ">" in o.value_text)
    assert capped.value_text == "86 [72 - >98]"
    assert (capped.value, capped.low, capped.high) == (86.0, 72.0, 98.0)


async def test_a_span_of_years_is_kept_as_a_period(fake):
    result = await client.get_indicator("Yth_daily_smokeless", sex="both")
    spans = [o for o in result.observations if o.period]
    assert spans and all(o.year == 2019 and o.period == "2018-2019" for o in spans)
    assert all(o.period is None for o in result.observations if o.year != 2019)


async def test_projections_are_flagged_by_their_comment(fake):
    result = await client.get_indicator("M_Est_tob_curr", sex="both")
    projected = [o for o in result.observations if o.comment and "projection" in o.comment]
    assert {o.year for o in projected} == {2024, 2025, 2030}
    assert all(o.projection for o in projected)
    assert not any(o.projection for o in result.observations if o.year in (2022, 2023))
    assert any("projections" in note for note in result.notes)


async def test_two_data_sources_for_one_year_are_both_shown_with_labels(fake):
    result = await client.get_indicator("CaseCS", start_year=2022, end_year=2022)
    assert sorted((o.value, o.data_source) for o in result.observations) == [
        (117.0, "Canada.ca"),
        (121.0, "CANNDO2025"),
    ]


async def test_breakdowns_are_labelled_and_can_be_chosen(fake):
    result = await client.get_indicator(
        "WSH_SANITATION_BASIC", most_recent=1, breakdown={"Residence Area Type": "Urban"}
    )
    assert [o.breakdown for o in result.observations] == ["Residence Area Type: Urban"]
    by_code = await client.get_indicator(
        "WSH_SANITATION_BASIC",
        most_recent=1,
        breakdown={"residenceareatype": "RESIDENCEAREATYPE_RUR"},
    )
    assert [o.breakdown for o in by_code.observations] == ["Residence Area Type: Rural"]
    everything = await client.get_indicator("WSH_SANITATION_BASIC", most_recent=1)
    assert len(everything.observations) == 3
    assert [d.code for d in everything.dimensions] == ["RESIDENCEAREATYPE"]


async def test_sex_in_any_slot_and_rows_with_no_split_beside_split_rows(fake):
    # SA_0000001443 has a 2002 row with no breakdown beside 2004 rows split by sex.
    split = await client.get_indicator("SA_0000001443", sex="female")
    assert [(o.year, o.value) for o in split.observations] == [(2004, 0.4)]
    everything = await client.get_indicator("SA_0000001443")
    assert next((o.year, o.sex) for o in everything.observations) == (2002, None)
    assert len(everything.observations) == 4


async def test_bad_breakdown_requests_list_the_choices(fake):
    with pytest.raises(InvalidInput, match="no breakdown by sex"):
        await client.get_indicator("WSH_SANITATION_BASIC", sex="male")
    with pytest.raises(InvalidInput, match="Breakdowns: Residence Area Type"):
        await client.get_indicator("WSH_SANITATION_BASIC", breakdown={"Nope": "x"})
    with pytest.raises(InvalidInput, match="Values: .*Urban"):
        await client.get_indicator("WSH_SANITATION_BASIC", breakdown={"RESIDENCEAREATYPE": "zzz"})
    with pytest.raises(InvalidInput, match="no 'male' row"):
        await client.get_indicator("MH_12", sex="male")


async def test_an_unknown_indicator_is_not_found_and_names_the_code(fake):
    with pytest.raises(NotFound, match="NOT_AN_INDICATOR.*who_search_indicators"):
        await client.get_indicator("NOT_AN_INDICATOR")
    with pytest.raises(NotFound, match="Aucune correspondance"):
        await client.get_indicator("NOT_AN_INDICATOR", lang="fr")


async def test_a_code_with_odd_characters_is_refused_before_any_request(fake):
    with pytest.raises(InvalidInput, match="not a WHO indicator code"):
        await client.get_indicator("a b'c")
    assert fake.requests == []


async def test_an_indicator_with_no_row_for_the_place_is_not_found_naming_both(fake):
    with pytest.raises(NotFound) as raised:
        await client.get_indicator("HRH_26")
    assert "HRH_26" in str(raised.value) and "Physicians density" in str(raised.value)
    assert "Canada" in str(raised.value)
    with pytest.raises(NotFound, match="United States of America between 2090 and 2095"):
        await client.get_indicator("WHOSIS_000001", country="USA", start_year=2090, end_year=2095)


async def test_year_arguments_are_validated_before_any_request(fake):
    with pytest.raises(InvalidInput, match="start_year.*after end_year"):
        await client.get_indicator("WHOSIS_000001", start_year=2020, end_year=2010)
    with pytest.raises(InvalidInput, match="not both"):
        await client.get_indicator("WHOSIS_000001", start_year=2010, most_recent=3)
    with pytest.raises(InvalidInput, match="four-digit year"):
        await client.get_indicator("WHOSIS_000001", end_year=20)
    with pytest.raises(InvalidInput, match="between 1 and 200"):
        await client.get_indicator("WHOSIS_000001", most_recent=0)
    assert fake.requests == []


async def test_series_are_read_in_pages_of_the_api_ceiling(fake, monkeypatch):
    monkeypatch.setattr(constants, "PAGE_ROWS", 4)
    result = await client.get_indicator("MH_12", country="USA")
    assert result.returned_count == 2
    page_requests = fake.data_requests("MH_12")
    assert [r.url.params.get("$skip") for r in page_requests] == ["0"]
    result = await client.get_indicator("WHOSIS_000001", country="USA")
    assert result.returned_count == 9
    skips = [r.url.params["$skip"] for r in fake.data_requests("WHOSIS_000001")]
    assert skips == ["0", "4", "8"]
    first = fake.data_requests("WHOSIS_000001")[0].url.params
    assert first["$top"] == "4" and first["$count"] == "true" and first["$orderby"] == "Id"
    assert "$count" not in fake.data_requests("WHOSIS_000001")[1].url.params


async def test_a_request_matching_too_many_rows_is_refused_not_cut(fake, monkeypatch):
    monkeypatch.setattr(constants, "MAX_ROWS", 5)
    with pytest.raises(InvalidInput, match="Narrow it"):
        await client.get_indicator("WHOSIS_000001", country="USA")


async def test_a_long_series_keeps_its_newest_rows_within_the_budget(fake, monkeypatch):
    monkeypatch.setattr(client, "response_max_bytes", lambda: 28_000)
    result = await client.get_indicator("CaseCS")
    assert 0 < result.returned_count < 21
    assert result.latest_year == 2023
    assert result.observations[-1].year == 2023
    assert "most recent" in (result.provenance.limits or "")


async def test_a_second_call_is_served_from_the_cache(fake):
    first = await client.get_indicator("WHOSIS_000001")
    count = len(fake.requests)
    second = await client.get_indicator("WHOSIS_000001")
    assert first.provenance.cached is False and second.provenance.cached is True
    assert len(fake.requests) == count


async def test_most_recent_counts_observed_years_not_projections(fake):
    # M_Est_tob_curr for Canada: observed 2022 and 2023, projections 2024, 2025 and 2030.
    # most_recent=1 used to answer with 2030 alone, "This is a projection", latest_year 2030.
    latest = await client.get_indicator("M_Est_tob_curr", sex="both", most_recent=1)
    assert [(o.year, o.value, o.projection) for o in latest.observations] == [(2023, 11.0, False)]
    assert latest.latest_year == 2023 and latest.projected_years == [2024, 2025, 2030]
    assert any(
        "projected rows for 2024, 2025, 2030" in note and "include_projections" in note
        for note in latest.notes
    )
    two = await client.get_indicator("M_Est_tob_curr", sex="both", most_recent=2)
    assert [o.year for o in two.observations] == [2022, 2023]


async def test_include_projections_lets_most_recent_count_them(fake):
    result = await client.get_indicator(
        "M_Est_tob_curr", sex="both", most_recent=1, include_projections=True
    )
    assert [(o.year, o.projection) for o in result.observations] == [(2030, True)]
    # The latest year stays the latest observed one; the projections are named apart.
    assert result.latest_year == 2023 and result.projected_years == [2024, 2025, 2030]
    assert any("2030 are projections" in note for note in result.notes)
    assert not any("not counted by most_recent" in note for note in result.notes)


async def test_the_latest_year_is_the_latest_observed_when_every_row_is_listed(fake):
    result = await client.get_indicator("M_Est_tob_curr", sex="both")
    assert result.latest_year == 2023 and result.projected_years == [2024, 2025, 2030]
    assert [o.year for o in result.observations] == [2022, 2023, 2024, 2025, 2030]
    assert any("2024, 2025, 2030 are projections" in note for note in result.notes)
    plain = await client.get_indicator("WHOSIS_000001", sex="both")
    assert plain.latest_year == 2023 and plain.projected_years == []


async def test_a_year_after_this_one_is_a_projection_without_a_comment(fake, monkeypatch):
    # No comment on WHOSIS_000001's 2023 row, but 2023 is later than the (fixed) year 2022.
    monkeypatch.setattr(client, "_this_year", lambda: 2022)
    result = await client.get_indicator("WHOSIS_000001", sex="both", most_recent=1)
    assert [(o.year, o.projection) for o in result.observations] == [(2022, False)]
    assert result.latest_year == 2022 and result.projected_years == [2023]


async def test_a_series_of_only_projections_says_so_instead_of_returning_them(fake):
    rows = [
        make_row("TEST_PROJ_ONLY", "CAN", 2030, 5.0, comment=PROJECTION),
        make_row("TEST_PROJ_ONLY", "CAN", 2035, 4.0, comment=PROJECTION),
    ]
    fake.add_indicator("TEST_PROJ_ONLY", "Projection-only test indicator (%)", rows)
    with pytest.raises(NotFound, match=r"only projections .*\(2030, 2035\).*include_projections"):
        await client.get_indicator("TEST_PROJ_ONLY", most_recent=1)
    listed = await client.get_indicator("TEST_PROJ_ONLY", most_recent=1, include_projections=True)
    assert [o.year for o in listed.observations] == [2035]
    assert listed.latest_year is None and listed.projected_years == [2030, 2035]


@pytest.mark.parametrize(
    ("comment", "projection"),
    [
        ("This is a projection.", True),
        ("The most recent national survey was conducted in 2023. This is a projection.", True),
        ("THIS IS A PROJECTION", True),
        ("This is not a projection.", False),
        ("Not a projection: the estimate is observed.", False),
        ("Projections are available on request.", False),
        ("Survey-based, not projected.", False),
        (None, False),
    ],
)
def test_a_projection_is_whos_sentence_not_a_substring(comment, projection):
    # "projection" anywhere in the comment used to be enough, so "This is not a projection"
    # was one. WHO's own marker is the sentence "This is a projection." (checked live).
    row = client._parse(make_row("X", "CAN", 2022, 1.0, comment=comment))
    assert row is not None and client._is_projection(row) is projection


async def test_projected_rows_in_a_year_that_also_has_an_observation_are_reported(fake):
    # Two rows for 2023 (two data sources): an observation and a projection. most_recent
    # leaves the projected one out, and that has to be said, not only for projected-only years.
    rows = [
        make_row("TEST_TWO_SOURCES", "CAN", 2022, 5.0),
        make_row("TEST_TWO_SOURCES", "CAN", 2023, 6.0),
        make_row("TEST_TWO_SOURCES", "CAN", 2023, 7.0, comment=PROJECTION),
    ]
    fake.add_indicator("TEST_TWO_SOURCES", "Two-source test indicator (%)", rows)
    result = await client.get_indicator("TEST_TWO_SOURCES", most_recent=1)
    assert [(o.year, o.value, o.projection) for o in result.observations] == [(2023, 6.0, False)]
    assert result.latest_year == 2023 and result.projected_years == [2023]
    assert any("projected rows for 2023 were not counted by most_recent" in n for n in result.notes)
    kept = await client.get_indicator("TEST_TWO_SOURCES", most_recent=1, include_projections=True)
    assert sorted(o.value or 0 for o in kept.observations) == [6.0, 7.0]


def test_the_period_in_a_not_found_message_reads_as_asked():
    said = client._period_text
    assert said(2015, 2020, "en") == " between 2015 and 2020"
    assert said(2015, None, "en") == " from 2015 on"
    assert said(None, 2020, "en") == " up to 2020"
    assert said(2015, 2015, "en") == " in 2015"
    assert said(2015, None, "fr") == " à partir de 2015"
    assert said(2015, 2020, "fr") == " entre 2015 et 2020"
    assert said(None, None, "en") == ""


async def test_a_start_year_alone_has_no_dangling_dash_in_the_message(fake):
    with pytest.raises(NotFound, match=r"United States of America from 2090 on\."):
        await client.get_indicator("WHOSIS_000001", country="USA", start_year=2090)


# ---------------------------------------------------------------------- compare_countries


async def test_default_peers_are_ranked_in_one_reference_year(fake):
    result = await client.compare_countries("WHOSIS_000001")
    assert result.reference_year == 2023 and result.breakdown == "Sex: Both sexes"
    assert result.ranked_countries == 13
    assert [(v.rank, v.place.code, v.year, v.value) for v in result.ranked] == [
        (1, "JPN", 2023, 83.9),
        (2, "CHE", 2023, 83.8),
        (3, "AUS", 2023, 83.0),
        (4, "ITA", 2023, 82.9),
        (4, "SWE", 2023, 82.9),
        (6, "NOR", 2023, 82.7),
        (7, "FRA", 2023, 82.5),
        (8, "NLD", 2023, 81.6),
        (9, "CAN", 2023, 81.4),
        (10, "DEU", 2023, 81.0),
        (11, "NZL", 2023, 80.7),
        (11, "GBR", 2023, 80.7),
        (13, "USA", 2023, 78.5),
    ]
    assert result.canada_rank == 9 and result.not_ranked == []
    assert any("Reference year 2023" in note for note in result.notes)
    assert any("not necessarily the best" in note for note in result.notes)
    assert any("bounds" in note for note in result.notes)
    assert result.ranked[0].low is not None and result.ranked[0].high is not None
    assert "WHO, Life expectancy at birth" in result.citation


async def test_the_peer_request_keeps_one_breakdown_server_side(fake):
    await client.compare_countries("WHOSIS_000001", ["USA", "GBR"])
    # Both sexes, in whichever slot SEX sits, or a row with no sex split (a peer's total).
    sent = fake.data_requests("WHOSIS_000001")[-1].url.params["$filter"]
    both = _breakdown_filter("SEX_BTSX")
    assert sent == f"SpatialDim in ('USA','GBR') and ({both} or {_UNSPLIT})"
    assert len(fake.data_requests("WHOSIS_000001")) == 2  # Canada's rows, then the peers'
    # One sex has no stand-in: an unsplit total is not a sex's row.
    await client.compare_countries("WHOSIS_000001", ["USA", "GBR"], sex="male")
    sent = fake.data_requests("WHOSIS_000001")[-1].url.params["$filter"]
    assert sent == f"SpatialDim in ('USA','GBR') and {_breakdown_filter('SEX_MLE')}"


async def test_a_chosen_year_and_sex(fake):
    result = await client.compare_countries("WHOSIS_000001", ["G7"], year=2019, sex="female")
    assert result.reference_year == 2019 and result.breakdown == "Sex: Female"
    assert [(v.rank, v.place.code, v.value) for v in result.ranked] == [
        (1, "JPN", 86.9),
        (2, "FRA", 85.1),
        (3, "ITA", 84.9),
        (4, "CAN", 83.9),
        (5, "DEU", 83.2),
        (6, "GBR", 82.9),
        (7, "USA", 80.9),
    ]
    assert not any("Reference year" in note for note in result.notes)


async def test_regions_names_and_places_without_data_are_not_ranked(fake):
    result = await client.compare_countries(
        "WHOSIS_000001",
        ["United States", "UK", "Europe", "GLOBAL", "WB_HI", "South Korea"],
        year=2023,
    )
    assert {v.place.code for v in result.ranked} == {"CAN", "USA", "GBR"}
    assert {v.place.code: v.value for v in result.reference_values}["GLOBAL"] == 73.3
    assert {v.place.code for v in result.reference_values} == {"EUR", "GLOBAL", "WB_HI"}
    assert all(v.rank is None for v in result.reference_values)
    korea = next(v for v in result.not_ranked if v.place.code == "KOR")
    assert korea.value is None and "no value" in (korea.note or "")


async def test_groups_expand_and_canada_is_always_first_and_once(fake):
    places = await client._expand_places(["G7", "CAN", "USA", "Japan"], "en")
    assert [p.code for p in places] == ["CAN", "USA", "GBR", "FRA", "DEU", "ITA", "JPN"]
    default = await client._expand_places(None, "en")
    assert [p.code for p in default] == [
        "CAN", "USA", "GBR", "FRA", "DEU", "ITA", "JPN", "AUS", "NLD", "NZL", "NOR", "SWE", "CHE",
    ]  # fmt: skip
    assert [p.code for p in await client._expand_places(["peers"], "en")] == [
        p.code for p in default
    ]


async def test_too_few_or_too_many_places_are_invalid_input(fake, monkeypatch):
    with pytest.raises(InvalidInput, match="at least one place besides Canada"):
        await client.compare_countries("WHOSIS_000001", ["Canada"])
    monkeypatch.setattr(constants, "MAX_PLACES", 3)
    with pytest.raises(InvalidInput, match="At most 3 places"):
        await client.compare_countries("WHOSIS_000001", ["G7"])


async def test_projections_are_never_ranked_without_a_year(fake):
    # Canada's 2023 is observed, Japan's 2023 is a projection (its comment says so): the
    # latest year in which every country has an observation is 2022, and no value ranked is
    # a projection. Before, Japan's 2023 projection was ranked beside observed values.
    result = await client.compare_countries("M_Est_tob_curr", ["USA", "JPN"])
    assert result.reference_year == 2022
    assert [(v.rank, v.place.code, v.value) for v in result.ranked] == [
        (1, "USA", 16.8),
        (2, "JPN", 16.3),
        (3, "CAN", 11.5),
    ]
    assert not any(v.projection for v in result.ranked)
    assert any("Canada's values for 2024, 2025, 2030" in note for note in result.notes)
    assert any("an observed value (3 of 3)" in note for note in result.notes)
    asked = await client.compare_countries("M_Est_tob_curr", ["USA", "JPN"], year=2025)
    assert asked.reference_year == 2025 and asked.canada_rank == 3
    assert all(v.projection for v in asked.ranked)
    assert any("Every value for 2025 is a WHO projection" in note for note in asked.notes)
    assert not any("were not used" in note for note in asked.notes)


async def test_several_age_groups_need_a_choice_which_is_listed(fake):
    with pytest.raises(InvalidInput) as raised:
        await client.compare_countries("NCD_BMI_MEANC", ["USA", "JPN"])
    text = str(raised.value)
    assert "Pass breakdown" in text and "18+ years of age (AGEGROUP_YEARS18-PLUS)" in text
    assert "5-9 years of age" in text
    result = await client.compare_countries(
        "NCD_BMI_MEANC", ["USA", "JPN"], breakdown={"AGEGROUP": "18+"}
    )
    assert result.reference_year == 2016
    assert result.breakdown == "Sex: Both sexes; Age Group: 18+ years of age"
    assert [(v.rank, v.place.code, v.value) for v in result.ranked] == [
        (1, "USA", 29.1),
        (2, "CAN", 27.3),
        (3, "JPN", 22.8),
    ]


async def test_a_total_is_chosen_when_the_dimension_has_one(fake):
    result = await client.compare_countries("WSH_SANITATION_BASIC", ["USA", "JPN"])
    assert result.breakdown == "Residence Area Type: Total"
    assert {v.place.code for v in result.ranked} == {"CAN", "USA", "JPN"}
    urban = await client.compare_countries(
        "WSH_SANITATION_BASIC", ["USA", "JPN"], breakdown={"Residence Area Type": "Urban"}
    )
    assert urban.breakdown == "Residence Area Type: Urban"
    # Japan has only a total, so it has no value for the urban breakdown.
    assert [v.place.code for v in urban.not_ranked] == ["JPN"]


async def test_a_sex_that_the_indicator_lacks_is_invalid_input(fake):
    with pytest.raises(InvalidInput, match="no breakdown by sex"):
        await client.compare_countries("WSH_SANITATION_BASIC", ["USA"], sex="female")


async def test_years_where_sources_disagree_are_counted_and_the_newest_row_wins(fake):
    result = await client.compare_countries("CaseCS", ["USA"])
    assert result.reference_year == 2023
    assert any("two WHO data sources gave different values" in note for note in result.notes)


def test_one_row_per_place_and_year_keeps_the_row_updated_last():
    from datetime import UTC, datetime

    def row(value: float, day: int) -> client._Row:
        return client._Row(
            "CAN", "COUNTRY", None, 2022, None, value, str(value), None, None, (), None, None,
            datetime(2025, 1, day, tzinfo=UTC),
        )  # fmt: skip

    best, disagreements = client._latest_per_key([row(117.0, 5), row(121.0, 9), row(100.0, 1)])
    assert best[("CAN", 2022)].value == 121.0 and disagreements == 1
    same, none = client._latest_per_key([row(4.0, 1), row(4.0, 2)])
    assert same[("CAN", 2022)].value == 4.0 and none == 0


async def test_text_only_indicators_cannot_be_ranked(fake):
    with pytest.raises(NotFound, match="only text, not a number"):
        await client.compare_countries("NCD_CCS_AlcPlan", ["USA"])


async def test_no_row_for_canada_means_nothing_to_compare(fake):
    with pytest.raises(NotFound) as raised:
        await client.compare_countries("HRH_26", ["USA"])
    assert "HRH_26" in str(raised.value) and "Canada" in str(raised.value)


async def test_a_year_canada_lacks_lists_the_years_it_has(fake):
    with pytest.raises(NotFound, match="for Canada in 1950. Years available: 2019, 2022, 2023"):
        await client.compare_countries("WHOSIS_000001", ["USA"], year=1950)


async def test_comparison_notes_and_terms_in_french(fake):
    result = await client.compare_countries("WHOSIS_000001", ["USA", "GBR"], lang="fr")
    assert any(note.startswith("Année de référence 2023") for note in result.notes)
    assert "Conditions d'utilisation de l'OMS" in (result.provenance.licence or "")
    assert result.provenance.lang == "fr"
    with pytest.raises(InvalidInput, match="^Entrée invalide"):
        await client.compare_countries("WHOSIS_000001", ["Canada"], lang="fr")


def _peer_indicator(fake: FakeGho, code: str, rows: list[tuple]) -> None:
    """An indicator of the test's own: (place, year, value[, kwargs]) tuples."""
    fake.add_indicator(
        code,
        f"{code} test indicator (%)",
        [
            make_row(code, place, year, value, **(rest[0] if rest else {}))
            for place, year, value, *rest in rows
        ],
    )


async def test_a_fallback_reference_year_does_not_claim_80_percent(fake):
    # Five countries report; no year has four of them (Canada 2020 and 2021, USA and Britain
    # 2020, France 2021, Germany 2019). 2020 has the most (three), and the note must not say
    # "at least 80%" of it, as it did.
    _peer_indicator(
        fake,
        "TEST_COVERAGE",
        [
            ("CAN", 2020, 10.0),
            ("CAN", 2021, 11.0),
            ("USA", 2020, 20.0),
            ("GBR", 2020, 30.0),
            ("FRA", 2021, 40.0),
            ("DEU", 2019, 50.0),
        ],
    )
    result = await client.compare_countries("TEST_COVERAGE", ["USA", "GBR", "FRA", "DEU"])
    assert result.reference_year == 2020
    assert not any("at least 80%" in note for note in result.notes)
    note = next(n for n in result.notes if "No year reaches 80%" in n)
    assert "of the 5 countries" in note and "2020 has the most values (3 of 5)" in note
    assert "Canada's own latest year is 2021" in note
    # French: the same distinct wording.
    french = await client.compare_countries(
        "TEST_COVERAGE", ["USA", "GBR", "FRA", "DEU"], lang="fr"
    )
    assert any(n.startswith("Aucune année n'atteint 80") for n in french.notes)
    # A year that does reach the bar still gets the "at least 80%" note.
    enough = await client.compare_countries("WHOSIS_000001", ["USA"])
    assert any("at least 80%" in n for n in enough.notes)


async def test_a_projected_peer_value_is_listed_beside_the_ranking_not_in_it(fake):
    # Japan's 2022 value is a projection (its 2021 one is observed): 5 of the 6 reporting
    # countries have an observation in 2022, so 2022 is the reference year, and Japan is
    # shown flagged outside the ranking instead of ranked beside observations.
    _peer_indicator(
        fake,
        "TEST_PEER_PROJ",
        [
            ("CAN", 2022, 5.0),
            ("USA", 2022, 6.0),
            ("GBR", 2022, 7.0),
            ("FRA", 2022, 8.0),
            ("DEU", 2022, 9.0),
            ("JPN", 2021, 4.0),
            ("JPN", 2022, 3.0, {"comment": PROJECTION}),
        ],
    )
    peers = ["USA", "GBR", "FRA", "DEU", "JPN"]
    result = await client.compare_countries("TEST_PEER_PROJ", peers)
    assert result.reference_year == 2022
    assert [(v.rank, v.place.code) for v in result.ranked] == [
        (1, "DEU"),
        (2, "FRA"),
        (3, "GBR"),
        (4, "USA"),
        (5, "CAN"),
    ]
    assert not any(v.projection for v in result.ranked)
    japan = result.not_ranked[0]
    assert (japan.place.code, japan.value, japan.projection) == ("JPN", 3.0, True)
    assert "WHO projection, not an observation" in (japan.note or "")
    assert any("an observed value (5 of 6)" in note for note in result.notes)
    # With the year asked for, Japan's projection is ranked, flagged, and named in a note.
    asked = await client.compare_countries("TEST_PEER_PROJ", peers, year=2022)
    assert [(v.rank, v.place.code, v.projection) for v in asked.ranked][-1] == (6, "JPN", True)
    assert [v.place.code for v in asked.ranked if v.projection] == ["JPN"]
    assert any("ranked beside observed values for 2022: Japan" in note for note in asked.notes)
    assert asked.not_ranked == []


def _standin_indicator(fake: FakeGho) -> None:
    """Canada has an unsplit row (2020) and rows by sex (2022), so the both-sexes cell is
    compared. The United States has only an unsplit total, Britain both (the both-sexes row
    wins), France only women, Germany both sexes with SEX in Dim2 instead of Dim1."""
    _peer_indicator(
        fake,
        "TEST_STANDIN",
        [
            ("CAN", 2022, 5.0),
            ("CAN", 2022, 5.5, {"sex": "SEX_FMLE"}),
            ("CAN", 2020, 4.0, {"sex": None}),
            ("USA", 2022, 6.0, {"sex": None}),
            ("GBR", 2022, 7.0),
            ("GBR", 2022, 7.5, {"sex": None}),
            ("FRA", 2022, 8.5, {"sex": "SEX_FMLE"}),
            ("DEU", 2022, 9.0, {"slot": 2}),
        ],
    )


async def test_a_peer_with_only_an_unsplit_total_stands_in_for_both_sexes(fake):
    # The peer filter fixed Dim1 to both sexes and Dim2 and Dim3 null, so the United States
    # (a total only) and Germany (SEX in Dim2) were "no value".
    _standin_indicator(fake)
    peers = ["USA", "GBR", "FRA", "DEU"]
    result = await client.compare_countries("TEST_STANDIN", peers)
    assert result.breakdown == "Sex: Both sexes" and result.reference_year == 2022
    assert [(v.rank, v.place.code, v.value) for v in result.ranked] == [
        (1, "DEU", 9.0),
        (2, "GBR", 7.0),
        (3, "USA", 6.0),
        (4, "CAN", 5.0),
    ]
    assert [v.place.code for v in result.not_ranked] == ["FRA"]
    # Only the place whose total stands in is named; Britain's both-sexes row was used.
    note = next(n for n in result.notes if "No row for both sexes" in n)
    assert "United States of America" in note and "Germany" not in note
    assert "United Kingdom" not in note
    french = await client.compare_countries("TEST_STANDIN", peers, lang="fr")
    assert any("Aucune ligne pour les deux sexes pour" in n for n in french.notes)
    # A sex asked for has no stand-in: an unsplit total is not a sex's row.
    women = await client.compare_countries("TEST_STANDIN", ["USA", "FRA"], sex="female")
    assert [(v.place.code, v.value) for v in women.ranked] == [("FRA", 8.5), ("CAN", 5.5)]
    assert [v.place.code for v in women.not_ranked] == ["USA"]
    assert not any("No row for both sexes" in n for n in women.notes)
    sent = fake.data_requests("TEST_STANDIN")[-1].url.params["$filter"]
    assert _UNSPLIT not in sent


async def test_the_stand_in_is_left_out_with_a_note_when_the_filter_would_not_fit(
    fake, monkeypatch
):
    # WHO refuses a filter of more than 100 nodes; with too little room (here 28 of a
    # 4-place filter's 30) the unsplit totals are not read, and the result says so.
    _standin_indicator(fake)
    monkeypatch.setattr(constants, "MAX_FILTER_NODES", 28)
    result = await client.compare_countries("TEST_STANDIN", ["USA", "GBR", "FRA", "DEU"])
    assert [v.place.code for v in result.ranked] == ["DEU", "GBR", "CAN"]
    assert [v.place.code for v in result.not_ranked] == ["USA", "FRA"]
    assert any("Too many places" in n and "unsplit totals" in n for n in result.notes)
    assert _UNSPLIT not in fake.data_requests("TEST_STANDIN")[-1].url.params["$filter"]
    french = await client.compare_countries("TEST_STANDIN", ["USA", "GBR", "FRA", "DEU"], lang="fr")
    assert any("Trop de lieux" in n for n in french.notes)


async def test_a_three_way_breakdown_is_compared_within_whos_filter_limit(fake):
    # Under-five mortality is split by sex, age and wealth: the cell has three values, each
    # of which may sit in any slot, and the filter must stay a size WHO accepts.
    result = await client.compare_countries("MDG_0000000007", ["USA", "JPN"])
    assert {v.place.code for v in result.ranked} == {"CAN", "USA", "JPN"}
    sent = fake.data_requests("MDG_0000000007")[-1].url.params["$filter"]
    assert _filter_nodes(sent) <= 100
    # The three values, then the stand-in's two (the same without sex), each in any slot.
    assert sent.count("Dim1 eq '") == 5


def _filter_nodes(expression: str) -> int:
    """WHO's node count of a $filter, as the live API counts it (checked 2026-11-29): a
    comparison is 3 nodes, `and` and `or` one each, `in (...)` 2 plus its items."""
    listed = [len(items.split(",")) for items in re.findall(r"\bin \(([^)]*)\)", expression)]
    comparisons = len(re.findall(r" (?:eq|ne|ge|le) ", expression))
    joins = len(re.findall(r" (?:and|or) ", expression))
    return 3 * comparisons + joins + sum(2 + items for items in listed)


@pytest.mark.parametrize("places", [1, 12, 39])
@pytest.mark.parametrize("year", [None, 2019])
@pytest.mark.parametrize("values", [0, 1, 2, 3])
def test_the_peer_filter_stays_under_whos_100_node_limit(places, year, values):
    # WHO answered HTTP 400 "node count limit of '100'" to 12 groups of three comparisons
    # over 12 places: a three-way breakdown has 6 placements, its stand-in 6 more.
    key = frozenset((f"KIND{n}", f"KIND{n}_CODE") for n in range(values))
    standin = frozenset(list(key)[:-1]) if values else None
    codes = [f"C{n:02d}" for n in range(places)]
    expression, _ = client._peer_filter(codes, key, standin, year)
    assert _filter_nodes(expression) <= 100, (places, year, values, expression)
    # With the room, the stand-in is in; a three-way breakdown over 39 places has none, so it
    # is left out (and the caller is told).
    _, fits = client._peer_filter(codes, key, standin, year)
    assert fits is (standin is not None and not (values == 3 and places == 39))


async def test_the_old_year_note_says_when_other_countries_report_late(fake):
    # Canada reports 2010 and 2012; four peers report 2010 only: 2010 is the latest year in
    # which enough countries report, so the cause is the peers, and the note says so.
    _peer_indicator(
        fake,
        "TEST_LAG",
        [
            ("CAN", 2010, 1.0),
            ("CAN", 2012, 2.0),
            ("USA", 2010, 3.0),
            ("GBR", 2010, 4.0),
            ("FRA", 2010, 5.0),
            ("DEU", 2010, 6.0),
        ],
    )
    result = await client.compare_countries("TEST_LAG", ["USA", "GBR", "FRA", "DEU"])
    assert result.reference_year == 2010
    note = next(n for n in result.notes if "years before 2026" in n)
    assert "enough of these countries report" in note and "Canada's own latest year," not in note
    french = await client.compare_countries("TEST_LAG", ["USA", "GBR", "FRA", "DEU"], lang="fr")
    assert any("où assez de ces pays déclarent" in n for n in french.notes)


def test_a_projection_updated_later_does_not_replace_an_observation():
    def row(value: float, day: int, comment: str | None = None) -> client._Row:
        return client._Row(
            "CAN", "COUNTRY", None, 2022, None, value, str(value), None, None, (), None, comment,
            datetime(2025, 1, day, tzinfo=UTC),
        )  # fmt: skip

    # The projection was updated last, but the year was observed: the observation stands,
    # and the two are not "two sources that disagree".
    best, disagreements = client._latest_per_key([row(5.0, 1), row(9.0, 9, PROJECTION)])
    assert best[("CAN", 2022)].value == 5.0 and disagreements == 0
    # Order in the list does not matter, and two observations still disagree as before.
    best, _ = client._latest_per_key([row(9.0, 9, PROJECTION), row(5.0, 1)])
    assert best[("CAN", 2022)].value == 5.0
    _, disagreements = client._latest_per_key([row(5.0, 1), row(6.0, 2), row(9.0, 9, PROJECTION)])
    assert disagreements == 1
    # A row of the compared breakdown beats a stand-in for it, whichever was updated last.
    both = frozenset({("SEX", "SEX_BTSX")})
    split = client._Row(
        "USA", "COUNTRY", None, 2022, None, 7.0, "7", None, None, ((1, "SEX", "SEX_BTSX"),),
        None, None, datetime(2025, 1, 1, tzinfo=UTC),
    )  # fmt: skip
    total = client._Row(
        "USA", "COUNTRY", None, 2022, None, 8.0, "8", None, None, (), None, None,
        datetime(2025, 1, 9, tzinfo=UTC),
    )  # fmt: skip
    best, disagreements = client._latest_per_key([total, split], both)
    assert best[("USA", 2022)].value == 7.0 and disagreements == 0


async def test_korea_and_america_are_refused_with_the_candidates_listed(fake):
    # "korea" resolved to the Republic of Korea and "america" to the United States, silently.
    with pytest.raises(InvalidInput) as korea:
        await client._resolve_place("Korea", "en")
    assert "'Korea' matches several WHO places: Republic of Korea (KOR); " in str(korea.value)
    assert "Democratic People's Republic of Korea (PRK)" in str(korea.value)
    with pytest.raises(InvalidInput) as america:
        await client._resolve_place("america", "en")
    assert "United States of America (USA); Americas (AMR)" in str(america.value)
    with pytest.raises(InvalidInput, match="correspond à plusieurs lieux de l'OMS"):
        await client._resolve_place("America", "fr")
    with pytest.raises(InvalidInput, match="matches several"):
        await client.get_indicator("WHOSIS_000001", country="Korea")
    with pytest.raises(InvalidInput, match="matches several"):
        await client.compare_countries("WHOSIS_000001", ["America"])
    # The unambiguous names and codes still resolve.
    for text, code in (("South Korea", "KOR"), ("North Korea", "PRK"), ("USA", "USA")):
        assert (await client._resolve_place(text, "en")).code == code
    assert (await client._resolve_place("Americas", "en")).code == "AMR"


async def test_order_ranks_lowest_first_and_says_which_way(fake):
    # Rank 1 was always the highest value: Mexico first on infant mortality. order="asc"
    # puts the lowest value first, and the result states the direction.
    low = await client.compare_countries("WHOSIS_000001", order="asc")
    assert low.order == "asc"
    assert [(v.rank, v.place.code) for v in low.ranked] == [
        (1, "USA"),
        (2, "NZL"),
        (2, "GBR"),
        (4, "DEU"),
        (5, "CAN"),
        (6, "NLD"),
        (7, "FRA"),
        (8, "NOR"),
        (9, "ITA"),
        (9, "SWE"),
        (11, "AUS"),
        (12, "CHE"),
        (13, "JPN"),
    ]
    assert low.canada_rank == 5
    assert any("Rank 1 is the lowest value (order='asc')" in note for note in low.notes)
    assert any("order='desc'" in note for note in low.notes)
    high = await client.compare_countries("WHOSIS_000001")
    assert high.order == "desc" and high.canada_rank == 9
    assert any("Rank 1 is the highest value (order='desc')" in n for n in high.notes)
    french = await client.compare_countries("WHOSIS_000001", ["USA"], order="asc", lang="fr")
    assert any("la valeur la plus basse (order='asc')" in n for n in french.notes)
    with pytest.raises(InvalidInput, match="order must be 'desc' or 'asc'"):
        await client.compare_countries("WHOSIS_000001", ["USA"], order="up")  # type: ignore[arg-type]


async def test_a_row_with_no_sex_split_beside_sex_rows_is_set_aside_for_both_sexes(fake):
    # SA_0000001443 for Canada: 2002 has one row with no breakdown, 2004 has three by sex.
    # The comparison used to fail listing one lone choice ("Sex: Both sexes").
    result = await client.compare_countries("SA_0000001443", ["USA"])
    assert result.breakdown == "Sex: Both sexes" and result.reference_year == 2004
    assert [(v.rank, v.place.code, v.value) for v in result.ranked] == [(1, "CAN", 0.5)]
    assert any(
        "no sex split" in note and "both sexes were compared" in note for note in result.notes
    )
    # Asking for a sex still works as before, and an ordinary indicator gets no such note.
    female = await client.compare_countries("SA_0000001443", ["USA"], sex="female")
    assert female.breakdown == "Sex: Female" and not any("no sex split" in n for n in female.notes)
    plain = await client.compare_countries("WHOSIS_000001", ["USA"])
    assert not any("no sex split" in n for n in plain.notes)


async def test_the_row_cap_message_in_french_keeps_its_commas_and_groups_the_digits(fake):
    # A blanket .replace(",", NBSP) turned "requête, plus que" into "requête plus que".
    fake.overrides["whosis_000001"] = lambda request: httpx.Response(
        200, json={"@odata.count": 12345, "value": []}
    )
    with pytest.raises(InvalidInput) as raised:
        await client.get_indicator("WHOSIS_000001", lang="fr")
    text = str(raised.value)
    assert "12\u00a0345 lignes pour cette requête, plus que les 10\u00a0000" in text
    assert "start_year et end_year" in text and "12,345" not in text
    with pytest.raises(InvalidInput, match="12,345 rows for this request, more than the 10,000"):
        await client.get_indicator("WHOSIS_000001")


async def test_a_year_is_sent_with_the_peer_request_and_the_row_cap_message_fits(fake, monkeypatch):
    # Forty places over every year can pass the row cap that one year does not, and the
    # message must not offer start_year/end_year, which compare_countries lacks.
    monkeypatch.setattr(constants, "MAX_ROWS", 12)
    with pytest.raises(InvalidInput) as raised:
        await client.compare_countries("WHOSIS_000001", ["G7"])
    assert "Narrow it with year or a shorter countries list" in str(raised.value)
    assert "start_year" not in str(raised.value)
    with pytest.raises(InvalidInput, match="Restreignez avec year ou une liste countries"):
        await client.compare_countries("WHOSIS_000001", ["G7"], lang="fr")
    result = await client.compare_countries("WHOSIS_000001", ["G7"], year=2019)
    assert result.reference_year == 2019 and result.ranked_countries == 7
    sent = fake.data_requests("WHOSIS_000001")[-1].url.params["$filter"]
    both = _breakdown_filter("SEX_BTSX")
    assert sent == (
        "SpatialDim in ('USA','GBR','FRA','DEU','ITA','JPN') and "
        f"({both} or {_UNSPLIT}) and TimeDim eq 2019"
    )


async def test_text_only_places_are_said_to_have_only_text_not_no_value(fake):
    _peer_indicator(
        fake,
        "TEST_TEXT",
        [
            ("CAN", 2021, 10.0),
            ("CAN", 2022, 11.0),
            ("USA", 2020, 20.0),
            ("USA", 2022, None, {"text": "Yes"}),
            ("GBR", 2021, None, {"text": "No data"}),
        ],
    )
    result = await client.compare_countries("TEST_TEXT", ["USA", "GBR"])
    assert result.reference_year == 2022
    by_code = {v.place.code: v for v in result.not_ranked}
    assert by_code["USA"].value is None and by_code["USA"].value_text == "Yes"
    assert "only text for 2022 (Yes), not a number" in (by_code["USA"].note or "")
    assert by_code["GBR"].value_text == "No data" and by_code["GBR"].year == 2021
    assert "only text values for this breakdown (No data, 2021)" in (by_code["GBR"].note or "")
    assert not any("no value" in (v.note or "").lower() for v in result.not_ranked)
    french = await client.compare_countries("TEST_TEXT", ["USA", "GBR"], lang="fr")
    assert "ne publie que du texte pour 2022 (Yes)" in next(
        v.note or "" for v in french.not_ranked if v.place.code == "USA"
    )


async def test_with_a_year_a_place_not_read_for_other_years_is_not_said_to_have_none(fake):
    # With a year asked for, peers are read for that year alone: Britain's 2021 text row is
    # not read, so "no value for this breakdown" would say more than is known.
    _peer_indicator(
        fake,
        "TEST_TEXT_YEAR",
        [("CAN", 2022, 11.0), ("USA", 2022, None, {"text": "Yes"}), ("GBR", 2021, 7.0)],
    )
    result = await client.compare_countries("TEST_TEXT_YEAR", ["USA", "GBR"], year=2022)
    by_code = {v.place.code: v for v in result.not_ranked}
    assert "only text for 2022 (Yes)" in (by_code["USA"].note or "")
    assert by_code["GBR"].note == "WHO has no value for 2022 for this breakdown."
    assert [v.place.code for v in result.ranked] == ["CAN"]


async def test_an_old_default_reference_year_is_said_to_be_old(fake):
    # Mean BMI's latest comparable year is 2016: ten years before the (fixed) 2026.
    old = await client.compare_countries(
        "NCD_BMI_MEANC", ["USA", "JPN"], breakdown={"AGEGROUP": "18+"}
    )
    assert old.reference_year == 2016
    # Canada has no later year, so the note says Canada's series ends there, not that other
    # countries report late.
    assert any(
        "2016 is Canada's own latest year, 10 years before 2026" in note for note in old.notes
    )
    assert not any("enough of these countries" in note for note in old.notes)
    french = await client.compare_countries(
        "NCD_BMI_MEANC", ["USA", "JPN"], breakdown={"AGEGROUP": "18+"}, lang="fr"
    )
    assert any("est la dernière année du Canada, 10 ans avant 2026" in n for n in french.notes)
    # A year asked for is the caller's choice, and a recent default year has no such note.
    asked = await client.compare_countries(
        "NCD_BMI_MEANC", ["USA", "JPN"], year=2016, breakdown={"AGEGROUP": "18+"}
    )
    assert not any("years before" in note for note in asked.notes)
    recent = await client.compare_countries("WHOSIS_000001", ["USA"])
    assert not any("years before" in note for note in recent.notes)


# ---------------------------------------------------------------------- list_dimensions


async def test_all_dimensions_are_listed_and_narrowed_by_words(fake):
    everything = await client.list_dimensions(limit=200)
    assert everything.total == len(FIXTURE["dimensions"])
    assert "SEX" in {d.code for d in everything.dimensions}
    narrowed = await client.list_dimensions(query="age")
    assert [d.code for d in narrowed.dimensions] == ["AGEGROUP"]
    with pytest.raises(NotFound, match="No WHO dimension matches 'zzzz'"):
        await client.list_dimensions(query="zzzz")
    cut = await client.list_dimensions(limit=2)
    assert len(cut.dimensions) == 2 and "first 2 of" in (cut.provenance.limits or "")


async def test_a_dimensions_values_are_read_by_code_or_name_with_a_cut(fake):
    sex = await client.list_dimensions(dimension="Sex")
    assert sex.dimension == "SEX" and sex.total == 4
    assert [(v.code, v.label) for v in sex.values][:2] == [
        ("SEX_BTSX", "Both sexes"),
        ("SEX_FMLE", "Female"),
    ]
    ages = await client.list_dimensions(dimension="agegroup", query="60", limit=2)
    with_60 = [v for v in FIXTURE["dimension_values"]["AGEGROUP"] if "60" in v["Title"].casefold()]
    assert ages.total == len(with_60) > 2 and len(ages.values) == 2
    assert f"first 2 of {len(with_60)}" in (ages.provenance.limits or "")
    # WHO's contains() compares accents exactly, so a query is matched here, over the whole
    # dimension (no $filter, no $top); only a call with no query lets WHO page.
    sent = fake.data_requests("DIMENSION/AGEGROUP/DimensionValues")[-1].url.params
    assert "$filter" not in sent and "$top" not in sent
    country = await client.list_dimensions(dimension="COUNTRY", query="canada")
    assert [(v.code, v.parent) for v in country.values] == [("CAN", "Americas")]


async def test_dimension_errors(fake):
    with pytest.raises(InvalidInput, match="not a WHO dimension"):
        await client.list_dimensions(dimension="NOPE")
    with pytest.raises(NotFound, match="No value of dimension SEX"):
        await client.list_dimensions(dimension="SEX", query="zzzz")
    with pytest.raises(InvalidInput, match="between 1 and 200"):
        await client.list_dimensions(limit=0)
    with pytest.raises(NotFound, match="NOT_AN_INDICATOR"):
        await client.list_dimensions(indicator="NOT_AN_INDICATOR")


async def test_an_indicators_breakdowns_leave_out_place_and_year_dimensions(fake):
    result = await client.list_dimensions(indicator="NCD_BMI_MEANC")
    assert [(d.code, d.name) for d in result.dimensions] == [
        ("AGEGROUP", "Age Group"),
        ("SEX", "Sex"),
    ]
    assert result.indicator == "NCD_BMI_MEANC" and result.total == 2
    french = await client.list_dimensions(indicator="WHOSIS_000001", lang="fr")
    assert [d.code for d in french.dimensions] == ["SEX"]
    assert "ventilations listées" in french.notes[0]


async def test_a_dimension_query_matches_accents_the_way_the_label_is_written(fake):
    # WHO's contains(tolower(Title), 'turkiye') finds nothing in "Türkiye", and 'türkiye'
    # finds only the exact spelling; matching here is accent-, case- and punctuation-blind.
    for query in ("Türkiye", "turkiye", "TÜRKIYE", "rkiye", "Turk"):
        found = await client.list_dimensions(dimension="COUNTRY", query=query)
        assert [(v.code, v.label) for v in found.values] == [("TUR", "Türkiye")], query
        assert found.total == 1
    both = await client.list_dimensions(dimension="COUNTRY", query="guinea")
    assert {v.code for v in both.values} == {"GIN", "GNB", "GNQ"}
    hyphen = await client.list_dimensions(dimension="COUNTRY", query="guinea-bissau")
    assert [v.code for v in hyphen.values] == ["GNB"]


async def test_a_dimension_query_also_matches_a_values_code(fake):
    # A code was never matched: 'mle' found nothing in SEX_MLE, whose label is "Male"
    # (and, as a substring, SEX_FMLE); 'fmle' finds only the women's.
    male = await client.list_dimensions(dimension="SEX", query="mle")
    assert [v.code for v in male.values] == ["SEX_FMLE", "SEX_MLE"]
    female = await client.list_dimensions(dimension="SEX", query="fmle")
    assert [v.code for v in female.values] == ["SEX_FMLE"]
    pasted = await client.list_dimensions(dimension="SEX", query="SEX_FMLE")
    assert [v.code for v in pasted.values] == ["SEX_FMLE"]
    # The dimension's own name is not a match for every one of its values.
    named = await client.list_dimensions(dimension="SEX", query="sex")
    assert [v.code for v in named.values] == ["SEX_BTSX"]
    country = await client.list_dimensions(dimension="COUNTRY", query="TUR")
    assert [v.code for v in country.values] == ["TUR"]
    urban = await client.list_dimensions(
        dimension="RESIDENCEAREATYPE", query="residenceareatype_urb"
    )
    assert [v.code for v in urban.values] == ["RESIDENCEAREATYPE_URB"]


async def test_the_list_of_dimensions_says_whether_it_came_from_the_cache(fake):
    # The list of every dimension reported cached=True even when it had just been fetched.
    first = await client.list_dimensions(query="age")
    second = await client.list_dimensions(query="sex")
    assert first.provenance.cached is False and second.provenance.cached is True
    values = await client.list_dimensions(dimension="SEX")
    assert values.provenance.cached is False  # its own values were fetched just now
    again = await client.list_dimensions(dimension="SEX")
    assert again.provenance.cached is True


async def test_a_dimension_is_read_once_for_any_number_of_queries(fake):
    await client.list_dimensions(dimension="COUNTRY", query="Türkiye")
    other = await client.list_dimensions(dimension="COUNTRY", query="korea")
    assert {v.code for v in other.values} == {"KOR", "PRK"}
    assert other.provenance.cached is True
    assert len(fake.data_requests("DIMENSION/COUNTRY/DimensionValues")) == 1
    # No query: WHO pages the answer, so a long dimension is never read whole.
    await client.list_dimensions(dimension="COUNTRY", limit=3)
    paged = fake.data_requests("DIMENSION/COUNTRY/DimensionValues")[-1].url.params
    assert paged["$top"] == "3" and paged["$count"] == "true"


# -------------------------------------------------------------------------- small helpers


def test_odata_urls_are_written_as_the_api_accepted_them():
    url = client._url(
        "WHOSIS_000001", **{"$filter": "SpatialDim in ('CAN','USA') and Dim2 eq null"}
    )
    assert url == (
        "https://ghoapi.azureedge.net/api/WHOSIS_000001"
        "?$filter=SpatialDim%20in%20('CAN','USA')%20and%20Dim2%20eq%20null"
    )


def test_normalise_folds_accents_case_and_punctuation():
    assert client.normalise("Türkiye") == "turkiye"
    assert client.normalise("Guinea-Bissau") == "guinea bissau"
    assert client.normalise("U.S.A.") == "u s a"
