"""Tests for modules/tc_cadors' queries, on rows cut from the live files of 2026-11-28.

The fixtures hold 53 real occurrences with every aircraft, event and category row
of theirs, in the files' own (undated) order. The embedded CRLF of two owner fields
was written as LF, since the repository normalises line ends; one test puts a CRLF
record back. The files arrive through the store (test_store.py covers the download):
`host` is the stand-in for Transport Canada's server.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime

import pytest

from maplestats_mcp.modules.tc_cadors import client, constants
from maplestats_mcp.modules.tc_cadors.__tests__.host import occurrence_row
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError


async def test_newest_first_is_by_date_not_by_file_position(host):
    result = await client.search_occurrences(limit=4)
    # The file's last rows are from July and August 2026; the newest sit mid-file.
    assert [o.cadors_number for o in result.occurrences] == [
        "2026U0057",
        "2026U0056",
        "2026U0058",
        "2026U0053",
    ]
    assert result.occurrences[0].time_utc == "17:30"
    assert result.occurrences[1].fatalities == 1 and result.occurrences[1].injuries == 0
    assert result.total_matched == 53 and result.has_more
    assert result.coverage.occurrences_in_file == 53
    assert result.coverage.earliest_date == date(1964, 6, 9)
    assert result.coverage.latest_date == date(2026, 11, 12)
    assert result.provenance.as_of is not None and result.provenance.as_of.year == 2026
    assert "preliminary, unsubstantiated" in (result.provenance.coverage or "")
    assert "Open Government Licence - Canada" in (result.provenance.licence or "")
    oldest = await client.search_occurrences(limit=1, order="oldest")
    assert oldest.occurrences[0].cadors_number == "2003C1147"
    assert oldest.occurrences[0].time_utc is None and oldest.occurrences[0].fatalities == 3


async def test_pages_follow_one_order(host):
    first = await client.search_occurrences(date_from="2026", limit=5)
    second = await client.search_occurrences(date_from="2026", limit=5, page=2)
    numbers = [o.cadors_number for o in first.occurrences + second.occurrences]
    assert len(set(numbers)) == 10 and first.total_matched == 16
    dates = [o.occurrence_date or date.min for o in first.occurrences + second.occurrences]
    assert dates == sorted(dates, reverse=True)


async def test_aerodrome_code_is_exact_and_name_is_whole_words(host):
    yyz = await client.search_occurrences(aerodrome="yyz", limit=50)
    assert {o.aerodrome_id for o in yyz.occurrences} == {"CYYZ"}
    assert yyz.total_matched == 7 and "CYYZ" in (yyz.note or "")
    # CYTZ is another aerodrome; "CYY" and "toront" are not whole codes or words.
    assert (await client.search_occurrences(aerodrome="CYTZ")).total_matched == 2
    assert (await client.search_occurrences(aerodrome="CYY")).total_matched == 0
    assert (await client.search_occurrences(aerodrome="toront")).total_matched == 0
    toronto = await client.search_occurrences(aerodrome="Toronto")
    assert toronto.total_matched == 9
    assert toronto.matched[0].distinct_values == 2
    quebec = await client.search_occurrences(aerodrome="quebec jean lesage")
    assert [o.cadors_number for o in quebec.occurrences] == ["2026Q1176"]


async def test_province_is_a_whole_value_in_either_language(host):
    by_code = await client.search_occurrences(province="qc", limit=50)
    by_name = await client.search_occurrences(province="Québec", limit=50)
    assert by_code.total_matched == by_name.total_matched == 8
    # "New" is not New Brunswick, and New York is a state the file also names.
    assert (await client.search_occurrences(province="New")).total_matched == 0
    assert (await client.search_occurrences(province="new york")).total_matched == 1
    region = await client.search_occurrences(region="Quebec and Atlantic", limit=50)
    assert {o.province for o in region.occurrences} == {
        "New Brunswick",
        "Quebec",
        "Newfoundland and Labrador",
    }


async def test_operator_named_exactly_leaves_out_other_carriers(host):
    result = await client.search_occurrences(operator="air canada", limit=50)
    assert {o.cadors_number for o in result.occurrences} == {
        "2019P1064",
        "2019C3161",
        "2025O1639",
        "2026Q2443",
    }
    operator = result.matched[0]
    assert operator.values == ["AIR CANADA (5262)"]
    assert operator.not_included == ["AIR CANADA ROUGE (17978)"]
    rouge = await client.search_occurrences(operator="Air Canada Rouge")
    assert {o.cadors_number for o in rouge.occurrences} == {"2019A0902", "2019Q2536"}
    jazz = await client.search_occurrences(operator="jazz")
    assert jazz.total_matched == 3
    assert sorted(jazz.matched[0].values) == ["JAZZ (5002)", "Jazz (5002)"]
    assert jazz.matched[0].not_included[0].startswith("JAZZ AVIATION LP,")
    # No operator is named "airlines": whole words, and "air" alone is not "airlines".
    airlines = await client.search_occurrences(operator="airlines")
    assert "AIR CANADA (5262)" not in airlines.matched[0].values
    assert "NORTHWEST AIRLINES, INC. (298)" in airlines.matched[0].values


async def test_registration_is_exact_with_or_without_the_canadian_prefix(host):
    for mark in ("C-GJZT", "cgjzt", "GJZT"):
        found = await client.search_occurrences(registration=mark)
        assert [o.cadors_number for o in found.occurrences] == ["2011Q0288"], mark
    assert (await client.search_occurrences(registration="GJZ")).total_matched == 0
    foreign = await client.search_occurrences(registration="n26215")
    assert [o.cadors_number for o in foreign.occurrences] == ["2026P2710"]


async def test_make_and_model_must_hold_on_the_same_aircraft(host):
    # 2019C3161 involved an Air Canada A320 and a WestJet Encore DHC-8.
    both = await client.search_occurrences(operator="Air Canada", model="DHC-8")
    assert both.total_matched == 0
    dash8 = await client.search_occurrences(make="dehavilland", model="dhc 8", limit=50)
    assert dash8.total_matched == 8
    assert (await client.search_occurrences(model="73")).total_matched == 0
    assert (await client.search_occurrences(make="boeing", model="737")).total_matched == 6


async def test_event_filter_counts_an_occurrence_once(host):
    potential = await client.search_occurrences(event_type="conflict potential", limit=50)
    # 2026Q1176 and 2025O1618 carry the event on two aircraft each.
    assert potential.total_matched == 4
    wider = await client.search_occurrences(event_type="Conflict", limit=50)
    assert wider.total_matched == 6
    assert "Conflict - near collision  (VFR or IFR)" in wider.matched[0].values
    assert (await client.search_occurrences(event_type="conf")).total_matched == 0
    french = await client.search_occurrences(event_type="impact d'oiseau", lang="fr")
    assert {o.cadors_number for o in french.occurrences} == {"2019P1064", "2025O1633"}
    assert french.matched[0].values == ["Impact d'oiseau"]
    assert french.occurrences[0].region == "Région de l'Ontario"
    assert "non corroborées" in french.caveat
    medical = await client.search_occurrences(category="medical")
    assert "2019A0902" in {o.cadors_number for o in medical.occurrences}


async def test_no_match_says_which_filter_found_nothing(host):
    result = await client.search_occurrences(operator="zzz airways", date_from="2025")
    assert result.total_matched == 0 and result.occurrences == []
    assert "operator" in (result.note or "")


async def test_counts_are_distinct_cadors_numbers_and_add_up(host):
    years = await client.count_occurrences(group_by="year")
    assert years.total_occurrences == 53
    assert sum(g.occurrences for g in years.groups) == 53
    assert [g.key for g in years.groups][-2:] == ["2025", "2026"]
    assert years.groups[-1].occurrences == 16
    recent = await client.count_occurrences(group_by="year", limit=2)
    assert [g.key for g in recent.groups] == ["2025", "2026"]
    assert recent.occurrences_in_groups_not_shown == 53 - 9 - 16
    assert "2 of 15 groups" in (recent.note or "")
    provinces = await client.count_occurrences(group_by="province", lang="fr")
    by_key = {g.key: g for g in provinces.groups}
    assert by_key["Ontario"].occurrences == 13
    assert by_key["British Columbia"].label == "Colombie-Britannique"
    accidents = await client.count_occurrences(group_by="month", occurrence_type="accident")
    assert accidents.total_occurrences == 11
    dromes = await client.count_occurrences(group_by="aerodrome", date_from="2025-07")
    assert dromes.groups[0].key == "(not stated)" or dromes.groups[0].key == "CYYZ"
    assert {g.key: g.occurrences for g in dromes.groups}["CYYZ"] == 6


async def test_a_name_with_a_blank_french_label_on_some_rows_keeps_its_french_label(host):
    url = constants.OCCURRENCE.url
    host.bodies[url] += occurrence_row("2026Z0004", "2026-11-13", province="British Columbia")
    groups = await client.count_occurrences(group_by="province", lang="fr")
    by_key = {g.key: g for g in groups.groups}
    assert by_key["British Columbia"].label == "Colombie-Britannique"
    # Seven in the fixtures, and the one row added with no French name.
    assert by_key["British Columbia"].occurrences == 8
    # In English the label is the name itself.
    english = await client.count_occurrences(group_by="province")
    assert {g.key: g.label for g in english.groups}["British Columbia"] == "British Columbia"


async def test_event_groups_count_each_occurrence_once_per_event(host):
    events = await client.count_occurrences(group_by="event_type", limit=500)
    by_key = {g.key: g.occurrences for g in events.groups}
    # Two aircraft rows each for 2026Q1176 and 2025O1618: four occurrences, six rows.
    assert by_key["Conflict - potential"] == 4
    assert by_key["Diversion"] == 5
    assert events.occurrences_in_groups_not_shown is None
    assert events.total_occurrences == 53
    assert events.occurrences_without_group >= 0
    assert "more than total_occurrences" in (events.note or "")
    operated = await client.count_occurrences(group_by="category", operator="Air Canada")
    assert operated.total_occurrences == 4
    assert max(g.occurrences for g in operated.groups) <= 4


async def test_get_joins_aircraft_events_and_categories(host):
    detail = await client.get_occurrence("2026q1176", lang="fr")
    assert detail.occurrence.cadors_number == "2026Q1176"
    assert detail.occurrence.province == "Québec"
    assert [a.aircraft_number for a in detail.aircraft] == [835684, 835686]
    assert detail.aircraft[0].events == [
        "Erreur de communication",
        "Espace aérien contrôlé - entrée non autorisée",
        "Conflit - potentiel",
    ]
    assert detail.aircraft[1].events == ["Conflit - potentiel"]
    assert detail.aircraft[0].category == "Hélicoptère" and detail.aircraft[0].year_built == 2018
    assert detail.categories == ["Autre"]
    english = await client.get_occurrence("2026U0047")
    assert english.events == ["Aerodrome, runway or taxiway shutdown"]
    assert english.aircraft[0].registration == "FZKH" and english.aircraft[0].homebuilt is False
    assert "unsubstantiated" in english.caveat
    # The one number the file writes in lower case.
    assert (await client.get_occurrence("1999A0154")).occurrence.cadors_number == "1999a0154"


async def test_unknown_and_malformed_numbers(host):
    with pytest.raises(NotFound, match="2026Q9999"):
        await client.get_occurrence("2026Q9999")
    # 2026Q117 is the start of a real number, not a number.
    with pytest.raises(InvalidInput):
        await client.get_occurrence("2026Q117")
    with pytest.raises(InvalidInput):
        await client.search_occurrences(date_from="2025-13")
    with pytest.raises(InvalidInput):
        await client.search_occurrences(date_from="2026", date_to="2025")
    with pytest.raises(InvalidInput, match="page x limit"):
        await client.search_occurrences(limit=100, page=21)
    with pytest.raises(InvalidInput):
        await client.count_occurrences(group_by="operator")


async def test_quoted_field_with_a_line_break_stays_one_record(host):
    # Live, the owner of 2000C0539 runs over three lines with CRLF breaks.
    url = constants.AIRCRAFT.url
    host.bodies[url] = host.bodies[url].replace(
        b'"ALL POINTS HELICOPTERS LTD\nALL POINTS\n',
        b'"ALL POINTS HELICOPTERS LTD\r\nALL POINTS\r\n',
    )
    assert b"\r\n" in host.bodies[url]
    detail = await client.get_occurrence("2000C0539")
    assert len(detail.aircraft) == 1
    assert detail.aircraft[0].owner == (
        "ALL POINTS HELICOPTERS LTD\nALL POINTS\nALL POINTS HELICOPTERS LTD"
    )
    robinson = await client.search_occurrences(make="Robinson", limit=50)
    assert "2000C0539" in {o.cadors_number for o in robinson.occurrences}


async def test_an_error_page_is_refused_and_not_kept(host, tmp_path):
    page = b"<!DOCTYPE html><html><head><title>Service unavailable</title></head></html>\n"
    url = constants.OCCURRENCE.url
    good = host.bodies[url]
    host.bodies[url] = page
    with pytest.raises(UpstreamError, match="not the expected CSV"):
        await client.search_occurrences()
    # Neither the page nor a half-made Parquet file is kept.
    assert list((tmp_path / "tc_cadors").iterdir()) == []
    host.bodies[url] = good
    host.etags[url] = '"0x2"'
    assert (await client.search_occurrences()).total_matched == 53


async def test_order_puts_an_occurrence_with_no_date_last_either_way(host):
    url = constants.OCCURRENCE.url
    host.bodies[url] = host.bodies[url] + occurrence_row("2026Z9999")
    oldest = await client.search_occurrences(order="oldest", limit=100)
    newest = await client.search_occurrences(order="newest", limit=100)
    assert oldest.total_matched == newest.total_matched == 54
    assert oldest.occurrences[0].cadors_number == "2003C1147"
    assert [o.cadors_number for o in oldest.occurrences][-1] == "2026Z9999"
    assert [o.cadors_number for o in newest.occurrences][-1] == "2026Z9999"
    assert oldest.occurrences[-1].occurrence_date is None
    dated = [o.occurrence_date or date.min for o in oldest.occurrences[:-1]]
    assert dated == sorted(dated)
    # A bound on the date leaves an undated occurrence out; the file's totals keep it.
    since = await client.search_occurrences(date_from="1900")
    assert since.total_matched == 53 and since.coverage.occurrences_in_file == 54


async def test_an_occurrence_with_no_time_comes_after_those_with_one_on_its_day(host):
    url = constants.OCCURRENCE.url
    day = "2026-11-13"
    host.bodies[url] += (
        occurrence_row("2026Z0001", day, "0900 Z")
        + occurrence_row("2026Z0002", day)
        + occurrence_row("2026Z0003", day, "1500 Z")
    )
    newest = await client.search_occurrences(date_from=day, date_to=day)
    oldest = await client.search_occurrences(date_from=day, date_to=day, order="oldest")
    assert [o.cadors_number for o in newest.occurrences] == ["2026Z0003", "2026Z0001", "2026Z0002"]
    assert [o.cadors_number for o in oldest.occurrences] == ["2026Z0001", "2026Z0003", "2026Z0002"]


async def test_a_file_is_queried_from_disk_and_a_second_call_asks_for_nothing(host):
    first = await client.search_occurrences(limit=1)
    requests = len(host.log)
    second = await client.count_occurrences(group_by="region")
    assert len(host.log) == requests
    assert not first.provenance.cached and second.provenance.cached
    # Each file's Last-Modified is stated, and all are of one build.
    assert first.coverage.files_last_modified == {
        "occurrence": datetime(2026, 11, 28, 12, 54, 52, tzinfo=UTC)
    }
    assert "occurrence 2026-11-28 12:54:52" in (first.provenance.coverage or "")


def test_recent_months_far_below_last_year_are_flagged():
    # The live counts of 2026-11-28.
    months = Counter(
        {
            "2025-07": 2309,
            "2025-08": 2471,
            "2025-09": 2167,
            "2025-10": 1955,
            "2025-11": 1657,
            "2026-06": 2133,
            "2026-07": 2299,
            "2026-08": 1516,
            "2026-09": 3,
            "2026-10": 2,
            "2026-11": 2,
        }
    )
    assert client._incomplete_from(months) == "2026-08"
    months.update({"2026-08": 900, "2026-09": 2100, "2026-10": 1900, "2026-11": 1600})
    assert client._incomplete_from(months) is None
    assert client._incomplete_from(Counter()) is None


def test_a_mistyped_future_month_does_not_switch_the_flag_off():
    months = Counter(
        {
            "2025-07": 2309,
            "2025-08": 2471,
            "2025-09": 2167,
            "2025-10": 1955,
            "2025-11": 1657,
            "2026-07": 2299,
            "2026-08": 1516,
            "2026-09": 3,
            "2026-10": 2,
            "2026-11": 2,
            # One occurrence typed into 2027: it must not become the newest month.
            "2027-03": 1,
        }
    )
    modified = datetime(2026, 11, 28, 12, 54, 52, tzinfo=UTC)
    assert client._incomplete_from(months) is None
    assert client._incomplete_from(months, modified) == "2026-08"
    # A file whose newest month is the month it was modified in is unchanged.
    del months["2027-03"]
    assert client._incomplete_from(months, modified) == "2026-08"
