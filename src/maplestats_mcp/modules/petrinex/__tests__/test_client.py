"""The Petrinex client against a fake server shaped like the live API (checked 2026-11-29).

Every body is built from fixture rows cut from the real files and packed the way the live
API packs them (a zip holding a .csv.zip holding a .CSV). The fake server answers GET only,
always HTTP 200 for a file that exists and a small JSON 404 for one that does not, as the
live host does; HEAD is refused (405) and Range ignored, as there.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import httpx
import pytest

from maplestats_mcp.modules.petrinex import client, constants
from maplestats_mcp.modules.petrinex.__tests__.helpers import (
    build_download,
    fixture,
    months,
    registers,
    volume_download,
)
from maplestats_mcp.shared.errors import InvalidInput, NotFound, TooLarge, UpstreamError
from maplestats_mcp.shared.licences import LICENCES_FR, SOURCE_LICENCES

# --- the file list ---------------------------------------------------------------------------


async def test_list_files_finds_the_first_and_latest_month_with_status_probes(serve):
    blobs = {**months("AB", "2026-10", "2022-01"), **months("SK", "2026-10", "2022-01")}
    server = serve(blobs)
    result = await client.list_files()
    coverage = {c.jurisdiction: c for c in result.volumetrics}
    assert (coverage["AB"].first_month, coverage["AB"].latest_month) == ("2022-01", "2026-10")
    assert coverage["AB"].months == 58
    assert coverage["SK"].url_pattern.endswith("/SK/Vol/YYYY-MM/CSV")
    # Last month is tried first (2026-11 is not published until it ends), then January four years back.
    assert server.requests == [
        "AB/Vol/2026-10/CSV",
        "AB/Vol/2022-01/CSV",
        "SK/Vol/2026-10/CSV",
        "SK/Vol/2022-01/CSV",
    ]
    assert len(result.infrastructure) == 14
    by_name = {(e.jurisdiction, e.name): e for e in result.infrastructure}
    assert by_name[("AB", "Facility Infrastructure")].read_by == "petrinex_search_facilities"
    assert by_name[("SK", "Well to Facility Link")].read_by == "petrinex_search_wells"
    big = by_name[("AB", "Well Infrastructure")]
    assert big.read_by is None
    assert "66.8 MB" in big.notes and "40 MB file cap" in big.notes
    assert by_name[("AB", "Well Infrastructure")].url.endswith(
        "/AB/Infra/Well%20Infrastructure/CSV"
    )
    assert result.checked_on == "2026-11-29"


async def test_the_latest_month_steps_back_when_the_newest_is_not_published(serve):
    server = serve(months("AB", "2026-09", "2022-01"))
    result = await client.list_files(jurisdiction="AB")
    assert result.volumetrics[0].latest_month == "2026-09"
    assert server.requests[:2] == ["AB/Vol/2026-10/CSV", "AB/Vol/2026-09/CSV"]


async def test_the_first_month_is_the_next_january_when_the_oldest_one_has_gone(serve):
    serve(months("SK", "2026-10", "2023-01"))
    result = await client.list_files(jurisdiction="SK")
    assert result.volumetrics[0].first_month == "2023-01"
    assert result.volumetrics[0].months == 46


async def test_a_web_page_served_with_200_for_a_probe_is_an_upstream_error(serve):
    server = serve({})
    server.answers["AB/Vol/2026-10/CSV"] = httpx.Response(200, html="<html>Server Error</html>")
    with pytest.raises(UpstreamError, match="not a zip file"):
        await client.list_files(jurisdiction="AB")


async def test_no_month_in_the_last_five_is_a_not_found(serve):
    serve({})
    with pytest.raises(NotFound, match="no volumetric file found for AB"):
        await client.list_files(jurisdiction="AB")


async def test_the_terms_text_is_the_one_in_shared_licences_not_a_copy(serve):
    serve(months("AB", "2026-10", "2022-01"))
    english = await client.list_files(jurisdiction="AB")
    french = await client.list_files(jurisdiction="AB", lang="fr")
    assert english.provenance.licence == SOURCE_LICENCES["petrinex"] == english.terms
    assert french.terms == LICENCES_FR[SOURCE_LICENCES["petrinex"]]
    # make_provenance spaces French punctuation (no-break spaces before ":"), as it does for
    # every source; the words are the shared text's.
    spaced = (french.provenance.licence or "").replace("\u00a0", " ").replace("\u202f", " ")
    assert spaced == french.terms


async def test_the_file_list_states_the_terms_in_provenance_in_both_languages(serve):
    serve({**months("AB", "2026-10", "2022-01")})
    english = await client.list_files(jurisdiction="AB")
    assert english.provenance.source == "petrinex"
    assert english.provenance.commercial_use == "not_allowed"
    assert "non-commercial purposes" in (english.provenance.licence or "")
    assert "Crown copyright" in english.provenance.caveats[0]
    french = await client.list_files(jurisdiction="AB", lang="fr")
    assert "à des fins non commerciales" in (french.provenance.licence or "")
    assert french.provenance.lang == "fr"
    assert french.volumetrics[0].latest_month == "2026-10"
    assert "Installations" in french.infrastructure[0].title


# --- get_volumes -----------------------------------------------------------------------------


async def test_volumes_of_one_facility_in_one_month(serve):
    server = serve(months("AB", "2026-09"))
    result = await client.get_volumes(from_month="2026-09", facility_id="ABBT0051211")
    assert server.requests == ["AB/Vol/2026-09/CSV"]
    assert (result.rows_matched, result.rows_returned, result.complete) == (9, 9, True)
    # File order: two shut-in wells (no product, no volume), then production.
    shut_in, produced = result.rows[0], result.rows[2]
    assert (shut_in.activity, shut_in.product, shut_in.unit, shut_in.volume) == (
        "SHUTIN",
        None,
        None,
        None,
    )
    assert shut_in.from_to_id == "ABWI100020606503W400" and shut_in.from_to_type == "WI"
    assert (produced.activity, produced.product, produced.unit) == ("PROD", "OIL", "m3")
    assert (produced.volume, produced.hours) == (19.5, 416)
    # A string with its zero kept; CCICode (a single space in the file) is stripped away.
    assert produced.operator_id == "0007" and produced.injection_indicator is None
    assert produced.facility_subtype == "IN-SITU OIL SANDS"
    assert produced.facility_location == "10-12-065-04W4"
    assert produced.submission_date == date(2026, 10, 21)
    gas = next(r for r in result.rows if r.product == "GAS")
    assert (gas.unit, gas.volume) == ("e3m3", 1.0)
    totals = {(t.activity, t.product): (t.unit, t.rows, t.volume) for t in result.totals}
    assert totals == {
        ("PROD", "OIL"): ("m3", 3, 361.3),
        ("PROD", "GAS"): ("e3m3", 2, 3.0),
        ("PROD", "WATER"): ("m3", 2, 1289.8),
    }
    assert all(t.month is None for t in result.totals)


async def test_what_was_read_and_whether_the_month_is_open_to_amendment_is_said_plainly(serve):
    serve(months("AB", "2026-09"))
    result = await client.get_volumes(from_month="2026-09", facility_id="ABBT0051211")
    month = result.months[0]
    assert (month.rows_in_file, month.rows_matched, month.rows_updated_later) == (25, 9, 2)
    assert month.last_submission_date == date(2026, 11, 20)
    assert month.first_reporting_month_open is False
    assert result.provenance.as_of == datetime(2026, 11, 20, tzinfo=UTC)
    joined = " ".join(result.notes)
    assert "No month is final" in joined
    assert "2 of 25 rows (8.0%)" in joined
    assert "January 2022 still had rows last updated in October 2026" in joined
    assert "Read in full: 2026-09" in joined
    assert "not Alberta's total production" in joined
    assert "2 matched rows have no product" in joined
    assert "include_proration=true" in joined
    assert result.provenance.coverage == "AB conventional volumetrics for 2026-09."


async def test_the_newest_month_is_still_open_to_first_reports(serve):
    serve(months("AB", "2026-10"))
    result = await client.get_volumes(operator="0he9")
    # No month asked for: the latest published one is found by a status probe, then read.
    assert [m.month for m in result.months] == ["2026-10"]
    assert result.months[0].first_reporting_month_open is True
    assert "2026-10: a recent month" in " ".join(result.notes)
    assert "amendments are expected" in " ".join(result.notes)
    assert "still filing" not in " ".join(result.notes)


async def test_the_default_month_costs_one_probe_and_one_download(serve):
    server = serve(months("AB", "2026-10"))
    await client.get_volumes(operator="0he9")
    assert server.requests == ["AB/Vol/2026-10/CSV", "AB/Vol/2026-10/CSV"]


async def test_proration_factors_come_back_only_when_asked_for(serve):
    serve(months("AB", "2026-09"))
    plain = await client.get_volumes(from_month="2026-09", facility_id="0051211")
    assert all(row.row_kind == "volume" for row in plain.rows)
    asked = await client.get_volumes(
        from_month="2026-09", facility_id="0051211", include_proration=True
    )
    first = asked.rows[0]
    assert (first.row_kind, first.proration_product, first.proration_factor) == (
        "proration",
        "GAS",
        0.8126,
    )
    assert (first.activity, first.product, first.volume) == (None, None, None)
    assert asked.filters["include_proration"] == "true"
    assert asked.rows_matched == plain.rows_matched + 3


async def test_masked_volumes_and_masked_hours_are_flagged_not_turned_into_numbers(serve):
    serve(months("AB", "2026-09"))
    masked = await client.get_volumes(from_month="2026-09", activity="disp", product="water")
    assert [r.volume_masked for r in masked.rows] == [True, True]
    assert all(r.volume is None and r.from_to_id == "***" for r in masked.rows)
    assert "2 have a masked volume" in " ".join(masked.notes)
    hours = await client.get_volumes(from_month="2026-09", activity="PROD", product="condensate")
    assert [(r.hours_masked, r.hours) for r in hours.rows] == [
        (True, None),
        (True, None),
        (False, 720),
    ]
    assert [r.volume for r in hours.rows] == [37.6, 11.7, 3.8]


async def test_a_well_is_found_by_its_uwi_with_or_without_punctuation(serve):
    serve(months("AB", "2026-09"))
    for uwi in ("100/01-02-065-04W4/00", "100010206504W400", "ABWI100010206504W400"):
        result = await client.get_volumes(from_month="2026-09", well=uwi)
        assert sorted(r.product for r in result.rows if r.product) == ["GAS", "OIL", "WATER"], uwi


async def test_filters_by_operator_type_and_location(serve):
    serve(months("AB", "2026-09"))
    imperial = await client.get_volumes(from_month="2026-09", operator="Imperial Oil")
    assert imperial.rows_matched == 14
    wells_at_if = await client.get_volumes(from_month="2026-09", facility_type="if")
    assert wells_at_if.rows_matched == 5
    here = await client.get_volumes(from_month="2026-09", location="065-04w4")
    assert here.rows_matched == 10


async def test_a_product_can_be_named_in_english_or_french(serve):
    serve(months("AB", "2026-09"))
    for word in ("oil", "OIL", "crude bitumen", "pétrole"):
        result = await client.get_volumes(from_month="2026-09", product=word, activity="PROD")
        assert result.rows_matched == 5, word


async def test_a_limit_is_said_in_provenance_and_the_totals_still_cover_every_row(serve):
    serve(months("AB", "2026-09"))
    result = await client.get_volumes(from_month="2026-09", facility_id="0051211", limit=3)
    assert (result.rows_matched, result.rows_returned) == (9, 3)
    assert "Returned the first 3 of 9 rows" in (result.provenance.limits or "")
    assert {(t.activity, t.product): t.volume for t in result.totals}[("PROD", "WATER")] == 1289.8


async def test_several_months_share_the_limit_and_are_each_named(serve):
    server = serve(months("AB", "2026-09", "2026-10"))
    result = await client.get_volumes(
        from_month="2026/9", to_month="202610", facility_id="0051211", limit=10
    )
    assert [m.month for m in result.months] == ["2026-09", "2026-10"]
    assert server.requests == ["AB/Vol/2026-09/CSV", "AB/Vol/2026-10/CSV"]
    assert result.rows_matched == 18
    # Five rows from each month, so the second month is not hidden behind the first.
    assert [r.month for r in result.rows] == ["2026-09"] * 5 + ["2026-10"] * 5


async def test_a_month_that_is_not_published_is_named_and_the_result_says_it_is_incomplete(serve):
    serve(months("AB", "2026-09", "2026-10"))
    result = await client.get_volumes(
        from_month="2026-10", to_month="2026-11", facility_id="0051211"
    )
    assert result.complete is False
    assert [m.month for m in result.months] == ["2026-10"]
    assert "Not published (HTTP 404), so not read and not in any total: 2026-11" in " ".join(
        result.notes
    )


async def test_a_month_outside_the_window_is_a_not_found_that_says_what_exists(serve):
    serve(months("AB", "2026-09"))
    with pytest.raises(NotFound, match="no volumetric file for AB 2021-12"):
        await client.get_volumes(from_month="2021-12")
    with pytest.raises(NotFound, match="Aucun fichier|n'a aucun fichier"):
        await client.get_volumes(from_month="2021-12", lang="fr")


@pytest.fixture
def slow_reads(monkeypatch):
    """Every month's parse takes 40 s of a clock the test controls (the ceiling is 60 s)."""
    clock = {"now": 1000.0}
    monkeypatch.setattr(client, "_clock", lambda: clock["now"])
    real = client.run_parse

    async def slow(func, *args, **kwargs):
        clock["now"] += 40.0
        return await real(func, *args, **kwargs)

    monkeypatch.setattr(client, "run_parse", slow)
    return clock


async def test_a_request_that_cannot_finish_in_time_is_refused_not_returned_in_part(
    serve, slow_reads
):
    server = serve(months("AB", "2026-09", "2026-10", "2026-08"))
    with pytest.raises(
        InvalidInput, match=r"cannot be read within this server's 60-second limit"
    ) as info:
        await client.get_volumes(from_month="2026-08", to_month="2026-10", facility_id="0051211")
    message = str(info.value)
    # 40 s for the first month projects 40 + 50 = 90 s for the next: refused.
    assert "1 month(s) took 40 s and 2026-09, 2026-10 were not read" in message
    assert "nothing is returned rather than totals over part of the period" in message
    assert "Ask for at most 1 month(s) per call" in message
    assert "Filters do not shorten the read" in message
    # The first month was read; no other was asked for.
    assert server.requests == ["AB/Vol/2026-08/CSV"]
    # A summary is refused the same way.
    with pytest.raises(InvalidInput, match="cannot be read within"):
        await client.summarize_production(from_month="2026-09", to_month="2026-10")


async def test_one_month_is_never_refused_however_long_it_takes(serve, slow_reads):
    server = serve(months("AB", "2026-09"))
    one = await client.get_volumes(from_month="2026-09", facility_id="0051211")
    assert one.complete and [m.month for m in one.months] == ["2026-09"]
    # The file stays cached, so asking again does not download it again.
    again = await client.get_volumes(from_month="2026-09", operator="0he9")
    assert again.months[0].cached is True and server.count("AB/Vol/2026-09/CSV") == 1


async def test_the_refusal_is_worded_in_french_for_a_french_call(serve, slow_reads):
    serve(months("AB", "2026-09", "2026-10"))
    with pytest.raises(InvalidInput, match="ne peuvent pas être lus") as info:
        await client.get_volumes(from_month="2026-09", to_month="2026-10", lang="fr")
    assert str(info.value).startswith("Entrée invalide")
    assert "rien n'est donc renvoyé" in str(info.value)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"from_month": "abc"}, "production month such as '2026-09'"),
        ({"from_month": "2026-13"}, "production month"),
        ({"from_month": "2026-05", "to_month": "2026-03"}, "is after to_month"),
        (
            {"from_month": "2026-01", "to_month": "2026-04"},
            "4 months asked; one call reads at most 3",
        ),
        ({"jurisdiction": "BC"}, "'AB' or 'SK'"),
        ({"limit": 0}, "between 1 and 500"),
        ({"limit": 501}, "between 1 and 500"),
    ],
)
async def test_bad_arguments_are_refused_before_any_request(serve, arguments, message):
    server = serve(months("AB", "2026-09"))
    with pytest.raises(InvalidInput, match=message):
        await client.get_volumes(**arguments)
    assert server.requests == []


async def test_a_second_identical_call_is_served_from_the_cache(serve):
    server = serve(months("AB", "2026-09"))
    first = await client.get_volumes(from_month="2026-09", facility_id="0051211")
    second = await client.get_volumes(from_month="2026-09", operator="0he9")
    assert first.months[0].cached is False and second.months[0].cached is True
    assert server.count("AB/Vol/2026-09/CSV") == 1


async def test_a_page_served_with_200_is_an_upstream_error_and_is_never_cached(serve):
    server = serve({})
    path = "AB/Vol/2026-09/CSV"
    server.answers[path] = httpx.Response(200, html="<html><body>Maintenance</body></html>")
    with pytest.raises(UpstreamError, match="complete Petrinex zip"):
        await client.get_volumes(from_month="2026-09")
    # The next call asks again (nothing was stored) and gets the real file.
    del server.answers[path]
    server.blobs[path] = volume_download("AB")
    result = await client.get_volumes(from_month="2026-09", facility_id="0051211")
    assert result.rows_matched == 9
    assert server.count(path) == 2


async def test_an_empty_answer_served_with_200_is_an_upstream_error(serve):
    server = serve({})
    server.answers["AB/Vol/2026-09/CSV"] = httpx.Response(200, content=b"")
    with pytest.raises(UpstreamError, match="empty file"):
        await client.get_volumes(from_month="2026-09")


async def test_a_file_whose_layout_changed_names_the_missing_column_and_is_not_cached(serve):
    server = serve({})
    path = "AB/Vol/2026-09/CSV"
    broken = fixture("ab_vol_2026-09.csv").replace("OperatorBAID,", "Operator,", 1)
    server.blobs[path] = build_download("Vol_2026-09-AB", broken)
    with pytest.raises(UpstreamError, match="OperatorBAID"):
        await client.get_volumes(from_month="2026-09")
    server.blobs[path] = volume_download("AB")
    assert (await client.get_volumes(from_month="2026-09")).rows_matched > 0


async def test_a_server_error_is_retried_and_then_reported_as_an_upstream_error(serve):
    server = serve({})
    server.answers["AB/Vol/2026-09/CSV"] = httpx.Response(500, text="Server Error")
    with pytest.raises(UpstreamError, match="HTTP 500"):
        await client.get_volumes(from_month="2026-09")
    assert server.count("AB/Vol/2026-09/CSV") == 3


async def test_a_redirect_off_the_petrinex_host_is_not_followed(serve):
    server = serve({})
    server.answers["AB/Vol/2026-09/CSV"] = httpx.Response(
        302, headers={"location": "https://files.example.org/download.zip"}
    )
    with pytest.raises(UpstreamError, match="redirected to files.example.org"):
        await client.get_volumes(from_month="2026-09")


async def test_a_file_declared_over_the_shared_cap_is_refused_unread(serve):
    server = serve({})
    server.answers["AB/Vol/2026-09/CSV"] = httpx.Response(
        200, content=b"PK", headers={"content-length": str(constants.FILE_MAX_BYTES + 1)}
    )
    with pytest.raises(TooLarge):
        await client.get_volumes(from_month="2026-09")


async def test_no_match_says_which_products_and_activities_the_file_has(serve):
    serve(months("AB", "2026-09"))
    result = await client.get_volumes(from_month="2026-09", operator="nobody at all")
    assert result.rows_matched == 0 and result.rows == []
    note = " ".join(result.notes)
    assert "No row matched" in note and "STEAM" in note and "SHUTIN" in note
    french = await client.get_volumes(from_month="2026-09", operator="nobody", lang="fr")
    assert "Aucune ligne ne correspond" in " ".join(french.notes)


async def test_a_french_call_gets_french_notes_licence_and_caveat(serve):
    serve(months("AB", "2026-09"))
    result = await client.get_volumes(from_month="2026-09", facility_id="0051211", lang="fr")
    assert result.notes[0].startswith("Aucun mois n'est définitif")
    assert "15 500" not in result.notes[0] and "2 lignes sur 25" in result.notes[0]
    assert "Conditions d'utilisation de Petrinex" in (result.provenance.licence or "")
    assert "usage non commercial" in result.provenance.caveats[0]
    assert result.provenance.lang == "fr"


# --- Saskatchewan ----------------------------------------------------------------------------


async def test_saskatchewan_volumes_carry_heat_and_products_with_no_stated_unit(serve):
    server = serve(months("SK", "2026-09"))
    result = await client.get_volumes(
        jurisdiction="sk", from_month="2026-09", activity="PROD", product="gas"
    )
    assert server.requests == ["SK/Vol/2026-09/CSV"]
    assert [(r.heat_mj_per_m3, r.energy_gj, r.unit) for r in result.rows] == [
        (37.7, None, "e3m3")
    ] * 2
    polymer = await client.get_volumes(jurisdiction="SK", from_month="2026-09", product="polymer")
    assert (polymer.rows[0].product, polymer.rows[0].unit) == ("POLYMER", None)
    assert "Saskatchewan's public volumetric file" in " ".join(polymer.notes)


# --- summarize_production --------------------------------------------------------------------


async def test_production_by_product_is_summed_in_each_products_own_unit(serve):
    serve(months("AB", "2026-09"))
    result = await client.summarize_production(from_month="2026-09")
    assert (result.group_by, result.activity, result.groups_total) == ("product", "PROD", 4)
    # Largest volume first; a gas total is never added to a liquid one.
    assert [(g.group, g.unit, g.volume, g.rows) for g in result.groups] == [
        ("WATER", "m3", 1289.8, 2),
        ("OIL", "m3", 384.4, 5),
        ("COND", "m3", 53.1, 3),
        ("GAS", "e3m3", 3.0, 2),
    ]
    assert result.groups[1].group_name == "Crude oil, crude bitumen"
    assert "activity PROD is production reported by batteries" in " ".join(result.notes)
    assert result.complete


async def test_top_operators_by_oil_with_names(serve):
    serve(months("AB", "2026-09"))
    result = await client.summarize_production(
        from_month="2026-09", group_by="operator", product="oil", limit=1
    )
    assert [(g.group, g.group_name, g.volume) for g in result.groups] == [
        ("0007", "IMPERIAL OIL RESOURCES LIMITED", 361.3)
    ]
    assert result.groups_total == 2
    assert "Returned the top 1 of 2 groups" in (result.provenance.limits or "")
    assert [(t.activity, t.product, t.volume) for t in result.totals] == [("PROD", "OIL", 384.4)]


async def test_every_activity_can_be_summed_and_is_labelled(serve):
    serve(months("AB", "2026-09"))
    result = await client.summarize_production(
        from_month="2026-09", group_by="activity", activity="all", product="WATER"
    )
    assert result.activity is None
    assert [(g.group, g.group_name, g.volume, g.masked_rows) for g in result.groups] == [
        ("PROD", "Production", 1289.8, 0),
        ("INJ", "Well injection", 752.6, 0),
        ("DISP", "Disposition", 0.0, 2),
        ("DIFF", "Metering difference", -19281.6, 0),
    ]
    assert "PROD is production reported" not in " ".join(result.notes)


async def test_a_summary_over_every_activity_says_it_counts_volumes_again(serve):
    serve(months("AB", "2026-09"))
    every = await client.summarize_production(
        from_month="2026-09", group_by="product", activity="ALL"
    )
    produced = await client.summarize_production(from_month="2026-09", group_by="product")
    assert any("counts them more than once" in n for n in every.notes)
    assert not any("counts them more than once" in n for n in produced.notes)


async def test_groups_with_no_product_filter_are_ranked_across_units_and_say_so(serve):
    serve(months("AB", "2026-09"))
    mixed = await client.summarize_production(from_month="2026-09", group_by="operator")
    one_product = await client.summarize_production(
        from_month="2026-09", group_by="operator", product="oil"
    )
    by_product = await client.summarize_production(from_month="2026-09", group_by="product")
    assert any("a water row can outrank an oil row" in n for n in mixed.notes)
    assert not any("outrank" in n for n in one_product.notes)
    assert not any("outrank" in n for n in by_product.notes)
    french = await client.summarize_production(from_month="2026-09", group_by="facility", lang="fr")
    assert any("une ligne d'eau peut devancer" in n for n in french.notes)


async def test_saskatchewan_operators_by_oil(serve):
    serve(months("SK", "2026-09"))
    result = await client.summarize_production(
        jurisdiction="SK", from_month="2026-09", group_by="operator", product="OIL"
    )
    assert [(g.group, g.group_name, g.volume) for g in result.groups] == [
        ("12948", "CENOVUS ENERGY INC.", 85.7),
        ("00181", "CAPRICE RESOURCES LTD.", 33.0),
    ]


async def test_several_months_are_summed_together_and_each_is_listed(serve):
    serve(months("AB", "2026-09", "2026-10"))
    result = await client.summarize_production(
        from_month="2026-09", to_month="2026-10", product="OIL"
    )
    assert [m.month for m in result.months] == ["2026-09", "2026-10"]
    assert [(g.group, g.volume, g.rows) for g in result.groups] == [("OIL", 768.8, 10)]


async def test_summary_arguments_are_checked(serve):
    server = serve(months("AB", "2026-09"))
    with pytest.raises(InvalidInput, match="group_by must be one of"):
        await client.summarize_production(group_by="province")
    with pytest.raises(InvalidInput, match="between 1 and 200"):
        await client.summarize_production(limit=201)
    assert server.requests == []


# --- facilities ------------------------------------------------------------------------------


async def test_search_facilities_returns_licence_operator_and_alberta_only_fields(serve):
    server = serve(registers())
    result = await client.search_facilities(jurisdiction="AB", query="maskwa")
    assert server.requests == ["AB/Infra/Facility Infrastructure/CSV"]
    assert result.rows_matched == 2
    battery = result.rows[0]
    assert (battery.facility_id, battery.facility_type_name) == ("ABBT0051211", "Battery")
    assert (battery.subtype, battery.subtype_description) == ("344", "IN-SITU OIL SANDS")
    assert (battery.operational_status, battery.licence_status) == ("ACTIVE", "AMENDED")
    assert battery.licence_issue_date == date(2025, 8, 1)
    assert battery.operator_start_date == date(2017, 1, 1)
    assert (battery.experimental_confidential, battery.orphan_well_flag) == (False, False)
    assert result.files[0].rows_in_file == 10
    assert "25 of the file's 43 columns" in " ".join(result.notes)


async def test_alberta_flags_gas_plant_rates_and_tier_ids_are_read(serve):
    serve(registers())
    plants = await client.search_facilities(jurisdiction="AB", facility_type="gp")
    assert [p.max_approved_raw_gas_rate for p in plants.rows] == [1419.0, 4250.0]
    orphan = await client.search_facilities(jurisdiction="AB", query="ferrybank")
    assert orphan.rows[0].orphan_well_flag is True
    experimental = await client.search_facilities(jurisdiction="AB", query="surmont")
    assert experimental.rows[0].experimental_confidential is True
    tier = await client.search_facilities(jurisdiction="AB", facility_id="BT0040222")
    assert tier.rows[0].tier_aggregate_id == "AG35"
    # A blank flag (a space in the file) is not False.
    meter = await client.search_facilities(jurisdiction="AB", facility_type="MS")
    assert meter.rows[0].orphan_well_flag is None


async def test_search_facilities_in_both_provinces_reads_both_files(serve):
    server = serve(registers())
    result = await client.search_facilities(operator="cenovus")
    assert server.requests == [
        "AB/Infra/Facility Infrastructure/CSV",
        "SK/Infra/Facility Infrastructure/CSV",
    ]
    assert [(r.jurisdiction, r.facility_id) for r in result.rows] == [
        ("SK", "SKBT0001288"),
        ("SK", "SKSA0000003"),
    ]
    assert [(f.jurisdiction, f.rows_in_file) for f in result.files] == [("AB", 10), ("SK", 5)]
    assert result.rows[0].experimental_confidential is None
    assert result.rows[1].facility_type_name == "Oil satellite"


async def test_both_provinces_share_the_limit_so_saskatchewan_is_not_crowded_out(serve):
    # Alberta's file comes first and has more rows than the limit: before, every row returned
    # was Alberta's (live, 25 facilities for "both"), with Saskatchewan's only in the count.
    serve(registers())
    result = await client.search_facilities(limit=4)
    assert [r.jurisdiction for r in result.rows] == ["AB", "AB", "SK", "SK"]
    assert result.rows_matched == 15
    assert any("limit is shared between them" in n for n in result.notes)
    odd = await client.search_facilities(limit=5)
    assert [r.jurisdiction for r in odd.rows] == ["AB"] * 3 + ["SK"] * 2


async def test_a_province_short_of_its_share_gives_the_rest_to_the_other(serve):
    serve(registers())
    result = await client.search_facilities(limit=12)
    assert [r.jurisdiction for r in result.rows] == ["AB"] * 7 + ["SK"] * 5
    one_province = await client.search_facilities(jurisdiction="AB", limit=4)
    assert [r.jurisdiction for r in one_province.rows] == ["AB"] * 4
    assert not any("shared" in n for n in one_province.notes)
    everything = await client.search_facilities(limit=200)
    assert not any("shared" in n for n in everything.notes)


async def test_wells_in_both_provinces_share_the_limit_and_say_so_in_french(serve):
    serve(registers())
    result = await client.search_wells(limit=4)
    assert [r.jurisdiction for r in result.rows] == ["AB", "AB", "SK", "SK"]
    assert any("limit is shared between them" in n for n in result.notes)
    french = await client.search_wells(limit=4, lang="fr")
    assert any("la limite est partagée entre elles" in n for n in french.notes)
    assert [r.jurisdiction for r in french.rows] == ["AB", "AB", "SK", "SK"]


async def test_a_facility_search_with_no_match_lists_the_types_and_statuses_in_the_files(serve):
    serve(registers())
    result = await client.search_facilities(query="nothing like this", lang="fr")
    assert result.rows == [] and result.rows_matched == 0
    note = result.notes[-1]
    assert note.startswith("Aucune installation ne correspond")
    assert "ACTIVE" in note and "SA" in note


async def test_a_register_that_is_over_the_cap_is_refused_unread(serve):
    server = serve(registers())
    server.answers["AB/Infra/Facility Infrastructure/CSV"] = httpx.Response(
        200, content=b"PK", headers={"content-length": "70000000"}
    )
    with pytest.raises(TooLarge, match="Download it from the portal instead"):
        await client.search_facilities(jurisdiction="AB")


async def test_a_register_that_answers_404_is_reported_as_a_changed_api(serve):
    serve({})
    with pytest.raises(UpstreamError, match="not where Petrinex's documentation puts it"):
        await client.search_facilities(jurisdiction="SK")


# --- wells -----------------------------------------------------------------------------------


async def test_a_well_is_found_by_uwi_and_carries_its_facility_and_operator(serve):
    server = serve(registers())
    result = await client.search_wells(jurisdiction="AB", well="100/01-01-008-16W4/00")
    assert server.requests == ["AB/Infra/Well to Facility Link/CSV"]
    well = result.rows[0]
    assert (result.rows_matched, result.wells_matched) == (1, 1)
    assert well.uwi == "100/01-01-008-16W4/00"
    assert well.well_name == "ARROW POINT TABERSE 1-1-8-16"
    assert (well.status_fluid, well.status_mode) == ("CR-OIL", "PUMP")
    assert (well.facility_id, well.facility_type) == ("ABBT8960001", "BT")
    assert (well.operator_id, well.township, well.range, well.meridian) == ("0YH8", "8", "16", "4")
    assert well.status_start_date == date(2002, 5, 17)


async def test_a_uwi_whose_location_exception_has_a_letter_is_formatted_too(serve):
    serve(registers())
    result = await client.search_wells(jurisdiction="AB", well="1A0/01-02-043-02W4/00")
    assert result.rows[0].uwi == "1A0/01-02-043-02W4/00"
    assert result.rows[0].well_id == "ABWI1A0010204302W400"
    sk = await client.search_wells(jurisdiction="SK", well="14A")
    assert sk.rows[0].uwi == "14A/08-12-051-24W3/00"


async def test_the_wells_of_a_battery_and_of_an_operator(serve):
    serve(registers())
    battery = await client.search_wells(jurisdiction="AB", facility_id="ABBT0051211")
    assert (battery.rows_matched, battery.wells_matched) == (3, 3)
    saturn = await client.search_wells(
        operator="saturn oil", status_fluid="oil", status_mode="active"
    )
    assert saturn.rows_matched == 4
    assert {r.jurisdiction for r in saturn.rows} == {"SK"}
    water = await client.search_wells(status_fluid="water")
    assert water.rows_matched == 4


async def test_saskatchewan_well_names_are_blank_and_the_result_says_so(serve):
    serve(registers())
    result = await client.search_wells(jurisdiction="SK", facility_id="SKBT0027466")
    assert all(r.well_name is None for r in result.rows)
    assert "Only Alberta's file gives a well name" in " ".join(result.notes)
    named = await client.search_wells(jurisdiction="SK", query="saturn")
    assert named.rows_matched == 0
    assert "No well matched" in named.notes[-1]


async def test_the_fuller_alberta_well_file_is_left_out_and_the_note_says_why(serve):
    serve(registers())
    result = await client.search_wells(jurisdiction="AB", well="100")
    note = " ".join(result.notes)
    assert "66.8 MB zipped, over this server's 40 MB file cap" in note
    assert "(spud and drilling dates, depths, field and pool, licensee)" in note
    french = await client.search_wells(jurisdiction="AB", well="100", lang="fr")
    assert "au-delà de la limite de 40 Mo" in " ".join(french.notes)


async def test_wells_in_both_provinces_are_counted_per_distinct_well(serve):
    serve(registers())
    result = await client.search_wells(query="arrow point", limit=1)
    assert (result.rows_matched, result.wells_matched, result.rows_returned) == (2, 2, 1)
    assert "Returned the first 1 of 2 rows" in (result.provenance.limits or "")
    assert [f.jurisdiction for f in result.files] == ["AB", "SK"]
