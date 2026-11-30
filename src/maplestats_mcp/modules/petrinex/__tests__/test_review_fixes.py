"""Regression tests for what the independent review of the module found (2026-11-29).

Each test names the fault it fixed. The live facts are in constants.py and client.py.
"""

from __future__ import annotations

import asyncio
import io
import zipfile

import pytest

from maplestats_mcp.modules.petrinex import client, constants, files
from maplestats_mcp.modules.petrinex.__tests__.helpers import (
    add_rows,
    build_download,
    fixture,
    for_month,
    months,
    registers,
)
from maplestats_mcp.modules.petrinex.tools import petrinex_get_volumes, petrinex_search_facilities
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError, UpstreamUnavailable

OTHER_FACILITY = {
    "ReportingFacilityID": "ABCS0051211",
    "ReportingFacilityType": "CS",
    "ActivityID": "PROD",
    "ProductID": "GAS",
    "Volume": "7.0",
}


def ab_month(month: str, *extra: dict[str, str]) -> bytes:
    text = add_rows(fixture("ab_vol_2026-09.csv"), *extra)
    return build_download(f"Vol_{month}-AB", for_month(text, month))


def stocks(opening: str, closing: str) -> tuple[dict[str, str], dict[str, str]]:
    """An opening and a closing inventory of oil at the fixture's battery ABBT0051211."""
    return (
        {"ActivityID": "INVOP", "ProductID": "OIL", "Volume": opening},
        {"ActivityID": "INVCL", "ProductID": "OIL", "Volume": closing},
    )


# --- 1. a facility ID that merges facilities -------------------------------------------------


async def test_a_facility_id_shorter_than_its_identifier_is_refused_before_any_request(serve):
    server = serve({**months("AB", "2026-09"), **registers()})
    calls = [
        client.get_volumes(from_month="2026-09", facility_id="51211"),
        client.summarize_production(from_month="2026-09", facility_id="0051"),
        client.search_facilities(facility_id="1211"),
        client.search_wells(facility_id="BT1"),
    ]
    for call in calls:
        with pytest.raises(InvalidInput, match="too short to name a facility"):
            await call
    with pytest.raises(InvalidInput, match="est trop court"):
        await client.get_volumes(from_month="2026-09", facility_id="51211", lang="fr")
    assert server.requests == []


async def test_a_facility_id_shared_by_two_facilities_is_refused_with_both_listed(serve):
    # Live 2026-11-29: 1,814 Alberta identifiers are shared by two IDs (0040001 is both
    # ABBT0040001 and ABCS0040001); a total over the identifier merged two facilities.
    serve({"AB/Vol/2026-09/CSV": ab_month("2026-09", OTHER_FACILITY)})
    with pytest.raises(
        InvalidInput, match=r"matches 2 different facilities \(ABBT0051211, ABCS0051211\)"
    ):
        await client.get_volumes(from_month="2026-09", facility_id="0051211")
    with pytest.raises(InvalidInput, match="matches 2 different facilities"):
        await client.summarize_production(from_month="2026-09", facility_id="0051211")
    with pytest.raises(InvalidInput, match="correspond à 2 installations différentes"):
        await client.get_volumes(from_month="2026-09", facility_id="0051211", lang="fr")
    # With the type (or the whole ID) the facility is named, and its rows are its own.
    typed = await client.get_volumes(from_month="2026-09", facility_id="BT0051211")
    assert (typed.rows_matched, {r.facility_id for r in typed.rows}) == (9, {"ABBT0051211"})
    other = await client.get_volumes(from_month="2026-09", facility_id="ABCS0051211")
    assert [r.facility_id for r in other.rows] == ["ABCS0051211"]


async def test_wells_of_a_facility_id_shared_by_two_facilities_are_refused(serve):
    text = add_rows(fixture("ab_well_link.csv"), {"LinkedFacilityID": "ABCS0051211"}, template=1)
    blobs = {
        **registers(),
        "AB/Infra/Well to Facility Link/CSV": build_download("Well to Facility Link-AB", text),
    }
    serve(blobs)
    with pytest.raises(
        InvalidInput, match=r"matches 2 different facilities \(ABBT0051211, ABCS0051211\)"
    ):
        await client.search_wells(jurisdiction="AB", facility_id="0051211")
    named = await client.search_wells(jurisdiction="AB", facility_id="ABBT0051211")
    assert {r.facility_id for r in named.rows} == {"ABBT0051211"}


async def test_a_facility_search_lists_every_facility_with_an_identifier_it_does_not_refuse(serve):
    # Each row names its own ID, so nothing is merged: the search shows both.
    text = add_rows(
        fixture("ab_facility_infrastructure.csv"), {"FacilityID": "ABCS0051211"}, template=1
    )
    serve(
        {
            **registers(),
            "AB/Infra/Facility Infrastructure/CSV": build_download(
                "Facility Infrastructure-AB", text
            ),
        }
    )
    result = await client.search_facilities(jurisdiction="AB", facility_id="0051211")
    assert sorted(r.facility_id for r in result.rows) == ["ABBT0051211", "ABCS0051211"]


# --- 2. totals by activity, inventories never added across months -----------------------------


async def test_totals_are_listed_per_activity_and_product_never_across_activities(serve):
    # Live 2026-11-29, Alberta 2026-10: gas over every activity was 119 million e3m3 against
    # 12.3 million e3m3 of production, so no total may add one activity to another.
    serve({"AB/Vol/2026-09/CSV": ab_month("2026-09", {"ActivityID": "DISP", "Volume": "500.0"})})
    result = await client.get_volumes(from_month="2026-09", facility_id="ABBT0051211")
    totals = {(t.activity, t.product): t.volume for t in result.totals}
    assert totals[("PROD", "OIL")] == 361.3
    assert totals[("DISP", "OIL")] == 500.0
    assert all(t.activity for t in result.totals)
    assert not any("counts them more than once" in n for n in result.notes)


async def test_inventories_are_totalled_month_by_month_and_never_added_across_months(serve):
    # An opening stock is last month's closing stock: adding the months counts it twice.
    serve(
        {
            "AB/Vol/2026-09/CSV": ab_month("2026-09", *stocks("100.0", "120.0")),
            "AB/Vol/2026-10/CSV": ab_month("2026-10", *stocks("120.0", "150.0")),
        }
    )
    result = await client.get_volumes(
        from_month="2026-09", to_month="2026-10", facility_id="ABBT0051211"
    )
    totals = {(t.activity, t.product, t.month): t.volume for t in result.totals}
    assert totals[("PROD", "OIL", None)] == 722.6
    assert totals[("INVOP", "OIL", "2026-09")] == 100.0
    assert totals[("INVOP", "OIL", "2026-10")] == 120.0
    assert totals[("INVCL", "OIL", "2026-09")] == 120.0
    assert totals[("INVCL", "OIL", "2026-10")] == 150.0
    assert ("INVOP", "OIL", None) not in totals
    assert any("never added across months" in n for n in result.notes)
    french = await client.get_volumes(
        from_month="2026-09", to_month="2026-10", facility_id="ABBT0051211", lang="fr"
    )
    assert any("jamais additionnés d'un mois à l'autre" in n for n in french.notes)


async def test_summary_groups_leave_inventories_out_when_several_months_are_read(serve):
    serve(
        {
            "AB/Vol/2026-09/CSV": ab_month("2026-09", *stocks("100.0", "120.0")),
            "AB/Vol/2026-10/CSV": ab_month("2026-10", *stocks("120.0", "150.0")),
        }
    )
    several = await client.summarize_production(
        from_month="2026-09",
        to_month="2026-10",
        activity="ALL",
        product="OIL",
        facility_id="ABBT0051211",
    )
    assert [(g.group, g.volume) for g in several.groups] == [("OIL", 722.6)]
    assert any("4 matched inventory rows" in n for n in several.notes)
    one = await client.summarize_production(
        from_month="2026-09", activity="ALL", product="OIL", facility_id="ABBT0051211"
    )
    assert [(g.group, round(g.volume, 3)) for g in one.groups] == [("OIL", 581.3)]
    assert not any("inventory rows" in n for n in one.notes)


async def test_totals_that_do_not_fit_their_share_of_the_response_say_so(serve, monkeypatch):
    serve(months("AB", "2026-09"))
    monkeypatch.setattr(constants, "TOTALS_RESPONSE_BYTES", 300)
    result = await client.get_volumes(from_month="2026-09", facility_id="ABBT0051211")
    assert len(result.totals) == 1
    assert "Totals: 1 of 3 (activity, product) totals fit the response" in (
        result.provenance.limits or ""
    )


# --- 3. a damaged file is refused, not read in part -------------------------------------------


async def test_a_file_with_a_short_row_is_refused_not_read_in_part(serve):
    text = fixture("ab_vol_2026-09.csv") + "2026-09,0007,IMPERIAL\n"
    server = serve({"AB/Vol/2026-09/CSV": build_download("Vol_2026-09-AB", text)})
    with pytest.raises(UpstreamError, match="1 rows have fewer columns than the header"):
        await client.get_volumes(from_month="2026-09")
    assert server.count("AB/Vol/2026-09/CSV") == 1


# --- 4. the wording of a recent month ----------------------------------------------------------


async def test_a_recent_month_says_amendments_are_expected_not_that_operators_are_filing(serve):
    serve(months("AB", "2026-10"))
    result = await client.get_volumes(from_month="2026-10", operator="0he9")
    note = next(n for n in result.notes if n.startswith("2026-10:"))
    assert "a recent month" in note and "amendments are expected" in note
    french = await client.get_volumes(from_month="2026-10", operator="0he9", lang="fr")
    assert any("des modifications sont attendues" in n for n in french.notes)


# --- 5. each download is bounded by the time left ---------------------------------------------


@pytest.fixture
def slow_download(monkeypatch):
    """The nth download (1-based) takes `delay` seconds first, on a call limited to 1 s."""
    monkeypatch.setattr(client, "_scan_seconds", lambda: 1.0)
    real = files.fetch_file
    state = {"calls": 0, "slow_call": 1, "delay": 30.0}

    async def wrapped(url, required, *, context, timeout=120.0):
        state["calls"] += 1
        if state["calls"] == state["slow_call"]:
            await asyncio.sleep(state["delay"])
        return await real(url, required, context=context, timeout=timeout)

    monkeypatch.setattr(files, "fetch_file", wrapped)
    return state


async def test_a_first_download_that_outlasts_the_call_is_cut_off(serve, slow_download):
    serve(months("AB", "2026-09"))
    with pytest.raises(UpstreamUnavailable, match="did not finish downloading within"):
        await client.get_volumes(from_month="2026-09")
    assert slow_download["calls"] == 1


async def test_a_later_download_that_outlasts_the_call_refuses_the_whole_request(
    serve, slow_download
):
    slow_download["slow_call"] = 2
    serve(months("AB", "2026-09", "2026-10"))
    with pytest.raises(
        InvalidInput, match="cannot be read within this server's 1-second limit"
    ) as info:
        await client.get_volumes(from_month="2026-09", to_month="2026-10")
    assert "nothing is returned rather than totals over part of the period" in str(info.value)
    assert slow_download["calls"] == 2


# --- 6. the size cut falls on every province and month alike ----------------------------------


async def test_the_size_cut_falls_on_each_province_alike_and_says_so(serve, monkeypatch):
    serve(registers())
    full = await client.search_facilities(limit=4)
    one_row = len(full.rows[0].model_dump_json())
    monkeypatch.setattr(constants, "ROWS_RESPONSE_BYTES", int(one_row * 3.5))
    result = await client.search_facilities(limit=10)
    assert [r.jurisdiction for r in result.rows] == ["AB", "AB", "SK"]
    assert "The response size limit cut the rows: kept AB 2 of 5, SK 1 of 5" in (
        result.provenance.limits or ""
    )
    wells = await client.search_wells(limit=10)
    assert {r.jurisdiction for r in wells.rows} == {"AB", "SK"}


async def test_the_size_cut_falls_on_each_month_alike_and_says_so(serve, monkeypatch):
    serve(months("AB", "2026-09", "2026-10"))
    one = await client.get_volumes(from_month="2026-09", facility_id="ABBT0051211", limit=4)
    monkeypatch.setattr(
        constants, "ROWS_RESPONSE_BYTES", int(len(one.rows[0].model_dump_json()) * 3.5)
    )
    result = await client.get_volumes(
        from_month="2026-09", to_month="2026-10", facility_id="ABBT0051211", limit=8
    )
    assert [r.month for r in result.rows] == ["2026-09", "2026-09", "2026-10"]
    assert "The response size limit cut the rows: kept 2026-09 2 of 4, 2026-10 1 of 4" in (
        result.provenance.limits or ""
    )


# --- 7. a damaged file leaves the cache --------------------------------------------------------


def damaged_download(name: str, text: str, marker: bytes) -> bytes:
    """A download whose header reads fine and whose CSV fails its CRC at the end.

    The rows are repeated past 2 MB, because the reader fills a 1 MB buffer and checks the
    CRC only at the end of the member: a smaller file fails at download time, where the
    header check already refuses (and never caches) it. One letter near the end of a stored
    (uncompressed) member is then changed.
    """
    header, _, rows = text.partition("\n")
    big = header + "\n" + rows * (2_500_000 // len(rows) + 1)
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr(f"{name}.CSV", big.replace("\n", "\r\n").encode("utf-8"))
    data = bytearray(inner.getvalue())
    data[data.rindex(marker)] = ord("X")
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{name}.csv.zip", bytes(data))
    return outer.getvalue()


async def test_a_file_that_fails_while_it_is_scanned_is_dropped_from_the_cache(serve):
    # The header check at download time cannot see damage further in; the damaged copy used to
    # be served again for two hours.
    server = serve(
        {
            "AB/Vol/2026-09/CSV": damaged_download(
                "Vol_2026-09-AB", fixture("ab_vol_2026-09.csv"), b"IMPERIAL"
            ),
            "AB/Infra/Facility Infrastructure/CSV": damaged_download(
                "Facility Infrastructure-AB", fixture("ab_facility_infrastructure.csv"), b"MORGAN"
            ),
        }
    )
    for _ in range(2):
        with pytest.raises(files.CorruptDownload, match="not a complete Petrinex zip"):
            await client.get_volumes(from_month="2026-09")
    assert server.count("AB/Vol/2026-09/CSV") == 2
    for _ in range(2):
        with pytest.raises(files.CorruptDownload, match="not a complete Petrinex zip"):
            await client.search_facilities(jurisdiction="AB")
    assert server.count("AB/Infra/Facility Infrastructure/CSV") == 2


# --- 8. French ---------------------------------------------------------------------------------


async def test_the_french_scope_notes_use_the_terms_of_the_trade(serve):
    serve({**months("AB", "2026-09"), **months("SK", "2026-09")})
    ab = await client.get_volumes(from_month="2026-09", operator="0he9", lang="fr")
    sk = await client.get_volumes(jurisdiction="SK", from_month="2026-09", lang="fr")
    note = " ".join(ab.notes + sk.notes)
    assert "installations de traitement des déchets" in note
    assert "ne publie pas les volumes des installations que Petrinex protège" in note
    assert "usines de déchets" not in note
    assert "retient" not in note


def test_the_french_keywords_and_description_say_usine_de_traitement_du_gaz():
    from maplestats_mcp.modules import petrinex

    assert "usine à gaz" not in (petrinex_get_volumes.__doc__ or "")
    assert "usine à gaz" not in (petrinex_search_facilities.__doc__ or "")
    assert "usine de traitement du gaz" in (petrinex_search_facilities.__doc__ or "")
    assert "usine de traitement du gaz" in (petrinex_get_volumes.__doc__ or "")
    assert "usines de déchets" not in petrinex.MODULE_DESCRIPTION_FR
    assert "installations de traitement des déchets" in petrinex.MODULE_DESCRIPTION_FR
