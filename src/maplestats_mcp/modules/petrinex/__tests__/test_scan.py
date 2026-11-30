"""The row scanners, on real rows (trimmed from the files read on 2026-11-29).

Expected values were summed from the fixture files by hand with plain `csv`, not taken from
the scanner's own output.
"""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.petrinex.__tests__.helpers import build_download, fixture
from maplestats_mcp.modules.petrinex.scan import (
    FacilityQuery,
    VolumeQuery,
    WellQuery,
    scan_facilities,
    scan_volumes,
    scan_wells,
)
from maplestats_mcp.shared.errors import UpstreamError

CONTEXT = "petrinex AB"


def ab(query: VolumeQuery | None = None, text: str | None = None):
    body = build_download("Vol_2026-09-AB", text or fixture("ab_vol_2026-09.csv"))
    return scan_volumes(body, CONTEXT, "2026-10", query or VolumeQuery())


def sk(query: VolumeQuery | None = None):
    body = build_download("Vol_2026-09-SK", fixture("sk_vol_2026-09.csv"))
    return scan_volumes(body, "petrinex SK", "2026-10", query or VolumeQuery())


def test_production_totals_by_product_match_a_hand_sum_of_the_fixture():
    scan = ab(VolumeQuery(activity="PROD"))
    assert scan.rows_in_file == 25
    assert scan.rows_matched == 12
    totals = {key: (t.rows, round(t.volume, 3)) for key, t in scan.totals.items()}
    assert totals == {
        ("PROD", "OIL"): (5, 384.4),
        ("PROD", "GAS"): (2, 3.0),
        ("PROD", "WATER"): (2, 1289.8),
        ("PROD", "COND"): (3, 53.1),
    }


def test_proration_factors_and_identification_rows_are_not_volumes():
    scan = ab()
    # Three battery proration factors (no activity, ProrationProduct set) and one row that only
    # identifies a facility (no activity, no proration, no submission date).
    assert (scan.proration_rows, scan.identification_rows) == (3, 1)
    assert scan.rows_matched == 21
    # Shut-in rows have an activity and a well but no product or volume: counted, never totalled.
    assert scan.rows_without_product == 2
    assert all(product for _, product in scan.totals)


def test_a_proration_row_is_returned_only_when_asked_for():
    asked = ab(VolumeQuery(facility_id="ABBT0051211", include_proration=True, row_limit=3))
    assert asked.rows_matched == 12
    assert [row[asked.columns["ProrationProduct"]] for row in asked.kept] == ["GAS", "OIL", "WATER"]
    # An activity filter excludes them: they have no activity.
    assert ab(VolumeQuery(include_proration=True, activity="PROD")).rows_matched == 12


def test_masked_volumes_are_counted_and_never_summed():
    scan = ab(VolumeQuery(activity="DISP", product="WATER"))
    water = scan.totals[("DISP", "WATER")]
    assert (water.rows, water.masked, water.volume) == (2, 2, 0.0)


def test_negative_differences_are_summed_as_published():
    scan = ab(VolumeQuery(activity="DIFF"))
    assert round(scan.totals[("DIFF", "WATER")].volume, 3) == -19281.6


@pytest.mark.parametrize("facility_id", ["ABBT0051211", "bt0051211", "0051211", " ABBT 0051211 "])
def test_a_facility_id_matches_by_its_ending(facility_id):
    from maplestats_mcp.modules.petrinex.client import _facility_id

    normalised = _facility_id(facility_id)
    assert normalised is not None
    assert ab(VolumeQuery(facility_id=normalised)).rows_matched == 9


def test_an_operator_matches_by_id_exactly_or_by_part_of_the_name():
    assert ab(VolumeQuery(operator="0he9")).rows_matched == 3
    assert ab(VolumeQuery(operator="imperial oil")).rows_matched == 14
    # An id is not a substring search: "0HE" is neither an id nor in any name.
    assert ab(VolumeQuery(operator="0he")).rows_matched == 0


def test_a_well_matches_by_the_start_of_its_identifier():
    assert ab(VolumeQuery(well="100010206504W4")).rows_matched == 3
    assert ab(VolumeQuery(well="100010206504W400")).rows_matched == 3
    assert ab(VolumeQuery(well="100010206504W401")).rows_matched == 0


def test_a_location_matches_part_of_the_facility_legal_location():
    # ABBT0051211 (9 volume rows) and ABIF0008797 (1) both sit at 10-12-065-04W4.
    assert ab(VolumeQuery(location="065-04W4")).rows_matched == 10


def test_amendments_are_counted_from_the_submission_dates():
    scan = ab()
    # Two rows were last updated in 2026-11, after the month that follows production (2026-10).
    assert scan.updated_later == 2
    assert (scan.first_submission, scan.last_submission) == ("2026-10-14", "2026-11-20")


def test_grouping_by_operator_splits_each_operator_by_product():
    scan = ab(VolumeQuery(activity="PROD", product="OIL", group_by="operator"))
    assert {key: round(t.volume, 3) for key, t in scan.groups.items()} == {
        ("0007", "OIL"): 361.3,
        ("0HE9", "OIL"): 23.1,
    }
    assert scan.group_names["0007"] == "IMPERIAL OIL RESOURCES LIMITED"


def test_saskatchewan_rows_carry_heat_not_energy():
    scan = sk(VolumeQuery(activity="PROD", product="GAS", row_limit=2))
    ix = scan.columns
    assert [row[ix["Heat"]] for row in scan.kept] == ["37.7", "37.7"]
    assert [row[ix["Energy"]] for row in scan.kept] == ["", ""]
    assert round(scan.totals[("PROD", "GAS")].volume, 3) == 22.5


def test_withheld_saskatchewan_facilities_appear_as_identification_rows_not_zero_volumes():
    # A terminal and a custom treater: no activity, FromToID '***', Volume '0.0'.
    scan = sk()
    # 17 rows: 2 proration factors, 2 identification rows, 13 volume rows.
    assert (scan.proration_rows, scan.identification_rows) == (2, 2)
    assert scan.rows_matched == 13
    assert all(product for _, product in scan.totals)


def test_a_volume_that_is_neither_a_number_nor_the_mask_is_counted_not_summed():
    text = fixture("ab_vol_2026-09.csv").replace(",260.9,", ",two-sixty,", 1)
    scan = ab(VolumeQuery(activity="PROD", product="OIL"), text)
    assert scan.unparsed_volume_rows == 1
    assert round(scan.totals[("PROD", "OIL")].volume, 3) == 384.4 - 260.9


def test_a_short_row_refuses_the_whole_file_rather_than_skipping_it():
    text = fixture("ab_vol_2026-09.csv") + "2026-09,0007,IMPERIAL\n"
    with pytest.raises(UpstreamError, match="1 rows have fewer columns than the header"):
        ab(text=text)


def test_the_products_and_activities_in_the_file_are_listed_for_a_no_match_note():
    scan = ab(VolumeQuery(operator="nobody"))
    assert scan.rows_matched == 0
    assert {"OIL", "GAS", "WATER", "COND", "STEAM"} <= set(scan.products_seen)
    assert {"PROD", "DISP", "INJ", "SHUTIN", "DIFF"} <= set(scan.activities_seen)


def test_a_header_without_a_column_the_scanner_reads_names_it():
    text = fixture("ab_vol_2026-09.csv").replace("Volume,", "Vol,", 1)
    with pytest.raises(UpstreamError, match="Volume"):
        ab(text=text)


# --- infrastructure --------------------------------------------------------------------------


def facilities(name: str, query: FacilityQuery):
    body = build_download("Facility Infrastructure", fixture(name))
    return scan_facilities(body, CONTEXT, query)


def wells(name: str, query: WellQuery):
    body = build_download("Well to Facility Link", fixture(name))
    return scan_wells(body, CONTEXT, query)


def test_facilities_match_by_name_type_operator_status_and_location():
    file = "ab_facility_infrastructure.csv"
    assert facilities(file, FacilityQuery(name="maskwa")).rows_matched == 2
    assert facilities(file, FacilityQuery(facility_type="GP")).rows_matched == 2
    assert facilities(file, FacilityQuery(operator="0hE9")).rows_matched == 1
    assert facilities(file, FacilityQuery(operator="keyera")).rows_matched == 1
    assert facilities(file, FacilityQuery(status="ABANDONED")).rows_matched == 2
    assert facilities(file, FacilityQuery(location="10-12-065-04W4")).rows_matched == 2


def test_a_facility_search_keeps_the_first_rows_as_dicts_and_counts_the_rest():
    scan = facilities("ab_facility_infrastructure.csv", FacilityQuery(row_limit=3))
    assert (scan.rows_in_file, scan.rows_matched, len(scan.kept)) == (10, 10, 3)
    assert scan.kept[0]["FacilityID"] == "ABBT0051211"
    assert scan.seen["FacilityOperationalStatus"]["ACTIVE"] == 7


def test_wells_match_by_identifier_start_name_facility_operator_and_status():
    file = "ab_well_link.csv"
    assert wells(file, WellQuery(well="100010100816W4")).rows_matched == 1
    assert wells(file, WellQuery(well="1A0")).rows_matched == 2
    assert wells(file, WellQuery(name="arrow point")).rows_matched == 2
    assert wells(file, WellQuery(facility_id="ABBT0051211")).rows_matched == 3
    assert wells(file, WellQuery(operator="cenovus")).rows_matched == 2
    assert wells(file, WellQuery(fluid="WATER")).rows_matched == 2
    assert wells(file, WellQuery(mode="SUSP")).rows_matched == 4


def test_saskatchewan_well_names_are_blank_so_a_name_filter_finds_nothing():
    scan = wells("sk_well_link.csv", WellQuery(name="saturn"))
    assert scan.rows_matched == 0
    assert wells("sk_well_link.csv", WellQuery(operator="saturn")).rows_matched == 4
    assert wells("sk_well_link.csv", WellQuery(well="14A")).rows_matched == 1


def test_a_register_header_missing_a_column_names_it():
    text = fixture("ab_facility_infrastructure.csv").replace("OperatorBAID,", "Operator,", 1)
    body = build_download("Facility Infrastructure", text)
    with pytest.raises(UpstreamError, match="OperatorBAID"):
        scan_facilities(body, CONTEXT, FacilityQuery())
