"""Tests for the Open Alberta table reader on layouts seen in the live files.

The layouts mirror files read on 2026-10-02: a title row above a 5-column
header (AISH caseload), a header split over two rows with years above
labels (highway traffic volumes), a one-column index sheet, a report
parameters sheet with two columns, and an .xlsx resource that is really an
.xls file.
"""

from __future__ import annotations

import io
from typing import Any

import pytest

from maplestats_mcp.shared import file_tables as tables
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError


def _xlsx(sheets: dict[str, list[list[Any]]]) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    book.remove(book.worksheets[0])
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _scan(rows, **kwargs):
    options = {"csv_like": False, **kwargs}
    return tables.scan_rows(rows, **options)


CASELOAD = [
    ["AISH caseload"],
    ["Ref_Date", "Geography", "Measure", "Value"],
    ["2008/04", "Alberta", "Single Total", "32948"],
    ["2008/04", "Calgary", "Single Total", "10000"],
    ["2008/05", "Alberta", "Single Total", "33000"],
]


def test_title_row_is_skipped_and_header_guessed():
    result = _scan(CASELOAD, limit=10)
    assert result.header_row == 2
    assert result.all_columns == ["Ref_Date", "Geography", "Measure", "Value"]
    assert result.total_rows == 3


def test_filters_are_exact_and_case_insensitive_and_columns_selectable():
    result = _scan(CASELOAD, filters={"geography": " alberta "}, columns=["Ref_Date", "Value"])
    assert result.total_rows == 2
    assert result.rows == [
        {"Ref_Date": "2008/04", "Value": "32948"},
        {"Ref_Date": "2008/05", "Value": "33000"},
    ]
    assert _scan(CASELOAD, filters={"Geography": "Alb"}).total_rows == 0


def test_contains_offset_and_limit_count_all_matches():
    result = _scan(CASELOAD, contains="single", offset=1, limit=1)
    assert result.total_rows == 3
    assert [r["Geography"] for r in result.rows] == ["Calgary"]


def test_unknown_column_lists_the_real_ones():
    with pytest.raises(InvalidInput, match="Geography"):
        _scan(CASELOAD, filters={"Region": "x"})
    with pytest.raises(InvalidInput, match="Value"):
        _scan(CASELOAD, columns=["Nope"])


def test_header_row_override_and_too_large_row():
    result = _scan(CASELOAD, header_row=1, limit=1)
    assert result.all_columns[0] == "AISH caseload"
    with pytest.raises(InvalidInput, match="only 5 rows"):
        _scan(CASELOAD, header_row=9)


def test_two_row_header_is_joined_per_column():
    rows = [
        ["", "ALBERTA HIGHWAYS"],
        [],
        ["", "", "", "2016", "2017"],
        ["", "Hwy", "Muni", "AADT", "AADT"],
        ["", "1", "BNP", "7330", "7580"],
        ["", "1", "CAL", "9000", "9100"],
    ]
    result = _scan(rows, header_row=3, header_rows=2)
    assert result.all_columns == ["column_1", "Hwy", "Muni", "2016 AADT", "2017 AADT"]
    assert result.rows[0] == {
        "column_1": "",
        "Hwy": "1",
        "Muni": "BNP",
        "2016 AADT": "7330",
        "2017 AADT": "7580",
    }


def test_duplicate_and_blank_headers_get_unique_names():
    rows = [["Total", "Total", "", "Year"], ["1", "2", "3", "2020"]]
    result = _scan(rows, csv_like=True)
    assert result.all_columns == ["Total", "Total_2", "column_3", "Year"]


def test_ragged_rows_are_padded_and_empty_rows_dropped():
    rows = [["a", "b", "c"], ["1"], [], ["", ""], ["2", "x", "y"]]
    result = _scan(rows, csv_like=True)
    assert result.total_rows == 2
    assert result.rows[0] == {"a": "1", "b": "", "c": ""}


def test_two_column_csv_still_gets_a_header():
    rows = [["year", "value"], ["2020", "5"]]
    assert _scan(rows, csv_like=True).header_row == 1
    assert _scan(rows, csv_like=False).header_row == 1


def test_csv_with_bom_semicolons_and_cp1252():
    body = "﻿nom;année;valeur\nÉdith;2020;5\nLéa;2021;6\n".encode()
    rows = list(tables._csv_rows(body))
    assert rows[0] == ["nom", "année", "valeur"]
    legacy = "nom,ville\nJosé,Québec\n".encode("cp1252")
    assert list(tables._csv_rows(legacy))[1] == ["José", "Québec"]


def test_ottawa_311_csv_keeps_pipes_in_bilingual_column_names():
    body = (
        "﻿Service Request ID | Numéro de demande,Status | État,Type | Type\r\n"
        '001,Closed,"Snow, ice and snowbanks"\r\n'
        "002,Open,Road maintenance\r\n"
    ).encode()
    assert list(tables._csv_rows(body)) == [
        ["Service Request ID | Numéro de demande", "Status | État", "Type | Type"],
        ["001", "Closed", "Snow, ice and snowbanks"],
        ["002", "Open", "Road maintenance"],
    ]


def test_csv_chooses_legacy_encoding_when_invalid_utf8_is_late():
    body = b"name,city\n" + b"John,Ottawa\n" * 7000 + b"Jos\xe9,Qu\xe9bec\n"
    assert list(tables._csv_rows(body))[-1] == ["José", "Québec"]


def test_format_is_detected_from_bytes_not_from_the_portal_label():
    xlsx = _xlsx({"A": [["a", "b", "c"], [1, 2, 3]]})
    assert tables.detect_format(xlsx, "XLS") == "xlsx"
    assert tables.detect_format(b"\xd0\xcf\x11\xe0" + b"0" * 20, "XLSX") == "xls"
    assert tables.detect_format(b"a,b\n1,2\n", "CSV") == "csv"
    with pytest.raises(UpstreamError, match="web page"):
        tables.detect_format(b"<!DOCTYPE html><html>", "CSV")
    with pytest.raises(UpstreamError, match="not a readable"):
        tables.detect_format(b"%PDF-1.4", "PDF")


def test_xlsx_sheets_largest_sheet_is_default_and_dates_are_text():
    from datetime import datetime

    body = _xlsx(
        {
            "Report Parameters": [["@PeriodFrom", "2025"], ["@PeriodTo", "2025"]],
            "Data": [["Project", "Year", "Revenue"]]
            + [[f"P{i}", datetime(2025, 1, 1), i * 1.5] for i in range(30)],
        }
    )
    sizes = tables.sheet_sizes(body, "xlsx")
    assert [s[0] for s in sizes] == ["Report Parameters", "Data"]
    assert tables.largest_sheet(sizes) == "Data"
    result = tables.scan(
        body,
        "xlsx",
        "Data",
        header_row=None,
        header_rows=1,
        columns=None,
        filters={"project": "P3"},
        contains=None,
        offset=0,
        limit=5,
    )
    assert result.rows == [{"Project": "P3", "Year": "2025-01-01", "Revenue": "4.5"}]
    total, summaries = tables.describe(body, "xlsx", None)
    assert total == 2
    assert summaries[1].header_row == 1
    assert summaries[1].column_names == ["Project", "Year", "Revenue"]
    assert len(summaries[1].preview) == tables.PREVIEW_ROWS


def test_wrong_dimension_in_a_sheet_does_not_hide_rows():
    # Some writers store <dimension ref="A1"/>; openpyxl read-only mode then
    # yields one row unless the dimensions are reset.
    import re
    import zipfile

    body = _xlsx({"S": [["a", "b", "c"], [1, 2, 3], [4, 5, 6]]})
    src = zipfile.ZipFile(io.BytesIO(body))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = re.sub(rb'<dimension ref="[^"]*"\s*/>', b'<dimension ref="A1"/>', data)
            dst.writestr(item, data)
    result = tables.scan(
        out.getvalue(),
        "xlsx",
        "S",
        header_row=None,
        header_rows=1,
        columns=None,
        filters=None,
        contains=None,
        offset=0,
        limit=10,
    )
    assert result.total_rows == 2


def test_broken_workbook_is_an_upstream_error():
    with pytest.raises(UpstreamError, match="could not"):
        tables.sheet_sizes(b"PK\x03\x04 not really a zip", "xlsx")


def test_inflated_dimensions_from_blank_formatting_do_not_make_a_pass_take_minutes():
    # NWT traffic workbooks declare 65,536 x 16,217 for ~9,800 x 109; openpyxl pads
    # every row to the declared width. The dimensions are reset when implausible.
    import re
    import zipfile

    body = _xlsx({"S": [["a", "b", "c"], [1, 2, 3], [4, 5, 6]]})
    src = zipfile.ZipFile(io.BytesIO(body))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = re.sub(
                    rb'<dimension ref="[^"]*"\s*/>', b'<dimension ref="A1:XFD1048576"/>', data
                )
            dst.writestr(item, data)
    result = tables.scan(
        out.getvalue(),
        "xlsx",
        "S",
        header_row=None,
        header_rows=1,
        columns=None,
        filters=None,
        contains=None,
        offset=0,
        limit=10,
    )
    assert result.total_rows == 2
    assert result.all_columns == ["a", "b", "c"]


def _with_part(body: bytes, part: str, change) -> bytes:
    """The workbook with `change(xml)` applied to one of its XML parts."""
    import zipfile

    src = zipfile.ZipFile(io.BytesIO(body))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == part:
                data = change(data)
            dst.writestr(item, data)
    return out.getvalue()


def _with_dimension(body: bytes, ref: bytes) -> bytes:
    import re

    return _with_part(
        body,
        "xl/worksheets/sheet1.xml",
        lambda xml: re.sub(
            rb'<dimension ref="[^"]*"\s*/>', b'<dimension ref="' + ref + b'"/>', xml
        ),
    )


def test_xlsx_sheets_read_sheet_survives_a_lone_a1_dimension():
    # shared/xlsx_sheets.read_sheet (bc_stats) used to open workbooks without the
    # dimension fix file_tables applies, so a lone A1 gave a one-row sheet.
    from maplestats_mcp.shared import xlsx_sheets

    body = _xlsx({"S": [["a", "b", "c"], [1, 2, 3], [4, 5, 6]]})
    rows, capped = xlsx_sheets.read_sheet(_with_dimension(body, b"A1"), "S", max_rows=100)
    assert rows == [["a", "b", "c"], ["1", "2", "3"], ["4", "5", "6"]]
    assert capped is False


def test_xlsx_sheets_read_sheet_survives_an_inflated_dimension():
    from maplestats_mcp.shared import xlsx_sheets

    body = _xlsx({"S": [["a", "b", "c"], [1, 2, 3]]})
    inflated = _with_dimension(body, b"A1:XFD1048576")
    rows, _ = xlsx_sheets.read_sheet(inflated, "S", max_rows=100)
    assert rows == [["a", "b", "c"], ["1", "2", "3"]]


def test_xlsx_sheets_opens_workbooks_without_the_print_area_warning():
    # Agency workbooks carry a print-area name openpyxl cannot set; it warns, and the
    # warning is noise for a reader (file_tables already silenced it).
    import warnings

    from maplestats_mcp.shared import xlsx_sheets

    body = _xlsx({"S": [["a", "b", "c"], [1, 2, 3]]})
    names = b'<definedNames><definedName name="_xlnm.Print_Area" localSheetId="0">foo'
    names += b"</definedName></definedNames>"
    odd = _with_part(body, "xl/workbook.xml", lambda xml: xml.replace(b"<definedNames />", names))
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        rows, _ = xlsx_sheets.read_sheet(odd, "S", max_rows=100)
        dimensions = xlsx_sheets.sheet_dimensions(odd)
    assert rows[0] == ["a", "b", "c"]
    assert dimensions[0][0] == "S"


def test_detect_format_sees_html_behind_a_utf8_bom():
    bom = b"\xef\xbb\xbf"
    with pytest.raises(UpstreamError, match="web page"):
        tables.detect_format(bom + b"<!DOCTYPE html><html><body>Error</body></html>", "CSV")
    with pytest.raises(UpstreamError, match="web page"):
        tables.detect_format(bom + b" \r\n\t<html lang='en'>", "XLSX")
    with pytest.raises(UpstreamError, match="JSON"):
        tables.detect_format(bom + b'{"error": "x"}', "CSV")
    # A BOM on a real CSV is still just a CSV.
    assert tables.detect_format(bom + b"a,b\n1,2\n", "XLSX") == "csv"


def test_detect_format_does_not_copy_the_whole_body():
    class Body(bytes):
        def lstrip(self, *args):  # a copy of up to 40 MB, the thing being avoided
            raise AssertionError("detect_format stripped the whole body")

    assert tables.detect_format(Body(b"a,b\n1,2\n" * 1000), "CSV") == "csv"
    with pytest.raises(UpstreamError, match="web page"):
        tables.detect_format(Body(b"   <html>" + b"x" * 1000), "CSV")


def _with_shared_strings(body: bytes, strings_xml: bytes) -> bytes:
    """The workbook with its sharedStrings part replaced (or added) as given."""
    import zipfile

    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(body)) as source,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for item in source.infolist():
            if item.filename != "xl/sharedStrings.xml":
                target.writestr(item, source.read(item))
        target.writestr("xl/sharedStrings.xml", strings_xml)
    return out.getvalue()


def test_xlsx_whose_shared_strings_inflate_past_the_cap_is_refused_before_loading():
    # A reviewer's 88 KB workbook with a 34 MB sharedStrings part held a parse
    # worker for 36 s inside load_workbook, where no deadline check can fire.
    from maplestats_mcp.shared.file_download import TooLarge
    from maplestats_mcp.shared.xlsx_sheets import XLSX_MAX_PART_BYTES

    count = XLSX_MAX_PART_BYTES // 16 + 1000
    strings = (
        b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        + b"<si><t>a</t></si>" * count
        + b"</sst>"
    )
    body = _with_shared_strings(_xlsx({"Data": CASELOAD}), strings)
    assert len(body) < 1_000_000
    with pytest.raises(TooLarge, match="Download the file"):
        tables.sheet_sizes(body, "xlsx")
    with pytest.raises(TooLarge):
        tables.describe(body, "xlsx", None)


def _with_member(body: bytes, name: str, data: bytes) -> bytes:
    import io
    import zipfile

    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(body)) as source,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for item in source.infolist():
            if item.filename != name:
                target.writestr(item, source.read(item))
        target.writestr(name, data)
    return out.getvalue()


def test_large_media_member_does_not_trip_the_per_part_cap():
    # openpyxl never parses xl/media, so a 35 MB embedded image is not the
    # "unpacks to ... XML" case; only the total cap applies to it.
    from maplestats_mcp.shared.xlsx_sheets import XLSX_MAX_PART_BYTES

    image = b"\0" * (XLSX_MAX_PART_BYTES + 3 * 1024 * 1024)
    body = _with_member(_xlsx({"Data": CASELOAD}), "xl/media/image1.png", image)
    assert len(body) < 1_000_000
    assert tables.sheet_sizes(body, "xlsx") == [("Data", len(CASELOAD), 4)]


def test_per_part_cap_covers_styles_workbook_and_theme():
    from maplestats_mcp.shared.file_download import TooLarge
    from maplestats_mcp.shared.xlsx_sheets import XLSX_MAX_PART_BYTES, check_inflated_size

    big = b" " * (XLSX_MAX_PART_BYTES + 1)
    for name in ("xl/styles.xml", "xl/workbook.xml", "xl/theme/theme1.xml"):
        with pytest.raises(TooLarge, match=name):
            check_inflated_size(_with_member(_xlsx({"Data": CASELOAD}), name, big))


def test_total_cap_still_covers_media():
    from maplestats_mcp.shared.file_download import TooLarge
    from maplestats_mcp.shared.xlsx_sheets import XLSX_MAX_INFLATED_BYTES, check_inflated_size

    image = b"\0" * (XLSX_MAX_INFLATED_BYTES + 1)
    with pytest.raises(TooLarge):
        check_inflated_size(_with_member(_xlsx({"Data": CASELOAD}), "xl/media/image1.png", image))


def test_ordinary_workbook_with_shared_strings_still_opens():
    body = _xlsx({"Data": CASELOAD * 2000})
    assert tables.sheet_sizes(body, "xlsx") == [("Data", 10000, 4)]


def test_percentages_read_as_shown_not_as_the_stored_fraction():
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(_xlsx({"Data": [["Year", "Rate", "Share", "Count"]]})))
    sheet = book["Data"]
    formats = ["0", "0.0%", '0.0"%"', "#,##0"]
    for row in ([2024, 0.147, 14.7, 0.5], [2025, 0.07, 7, 3], [2026, None, "n/a", 1]):
        sheet.append(row)
        for cell, number_format in zip(sheet[sheet.max_row], formats, strict=True):
            cell.number_format = number_format
    out = io.BytesIO()
    book.save(out)
    result = tables.scan(
        out.getvalue(),
        "xlsx",
        "Data",
        header_row=1,
        header_rows=1,
        columns=None,
        filters=None,
        contains=None,
        offset=0,
        limit=10,
    )
    # A quoted % is only printed beside the number; a bare one multiplies it by 100.
    assert [list(r.values()) for r in result.rows] == [
        ["2024", "14.7%", "14.7", "0.5"],
        ["2025", "7%", "7", "3"],
        ["2026", "", "n/a", "1"],
    ]


def test_a_cell_cut_at_the_limit_is_named():
    long = "x" * 900
    rows = [["Id", "Project", "Text"], ["1", "a", long], ["2", "b", "short"]]
    result = _scan(rows)
    assert len(result.rows[0]["Text"]) == tables.CELL_MAX_CHARS
    assert result.cut_columns == ["Text"]
    (note,) = tables.page_notes(result, "en")
    assert "cut at 500 characters" in note and "'Text'" in note
    assert "coupées à 500 caractères" in tables.page_notes(result, "fr")[0]
    # Nothing cut among the cells returned: no note.
    assert tables.page_notes(_scan(rows, columns=["Id"]), "en") == []
    assert tables.page_notes(_scan(rows, offset=1), "en") == []


def test_rows_wider_than_the_top_of_the_file_are_counted():
    rows = [["Year", "A", "B"], *([str(1980 + i), "1", "2"] for i in range(35))]
    rows += [["2016", "1", "2", "WIDE-VALUE"], ["2017", "1", "2", "", ""]]
    result = _scan(rows, contains="wide-value")
    assert result.rows == [{"Year": "2016", "A": "1", "B": "2"}]
    assert result.wide_rows == 1
    (note,) = tables.page_notes(result, "en")
    assert "1 matching rows have cells past column 3" in note
    # Trailing empty cells hide nothing, and chosen columns are all the caller asked for.
    assert _scan(rows).wide_rows == 1
    assert _scan(rows, columns=["Year"]).wide_rows == 0
    # The note's way out: the lower table's own header row.
    assert "WIDE-VALUE" in _scan(rows, header_row=37).all_columns
