"""cmhc_dt_read_table: column names under CMHC's two-row header."""

from maplestats_mcp.modules.cmhc.data_tables import client


def test_values_keep_their_bedroom_type_and_month():
    rows = [
        ["1.1.1 Vacancy Rates (%) by Zone"],
        ["", "1 Bedroom", "", "", "Total"],
        ["Zone", "Oct-24", "", "Oct-25", "Oct-25", ""],
        ["Zone 1", "1.0", "a", "2.0", "3.0", "b"],
    ]
    title, columns, page, total = client._rows_page(rows, None, 0, 10)
    assert title.startswith("1.1.1") and total == 1
    assert page[0]["1 Bedroom Oct-25"] == "2.0" and page[0]["Total Oct-25"] == "3.0"
    assert columns[2] == "1 Bedroom Oct-24 flag"
