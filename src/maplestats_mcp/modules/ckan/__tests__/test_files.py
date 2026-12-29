"""Tests for the CKAN file reader (ckan_describe_resource / ckan_read_resource).

Payload shapes follow what the portals answered on 2026-10-02: federal
resources with a relative `/data/dataset/<id>/resource/<id>/download/<name>`
URL that redirects to a signed Azure blob, Ontario files on files.ontario.ca,
BC's numeric licence ids ("22" is Access Only), Toronto's `notspecified`
licence, a CSV whose portal format says XLS, a "CSV" that is an HTML error
page, and a DataStore-active resource whose table was dropped (404).
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest

from maplestats_mcp.modules.ckan import aggregate, constants, files, licences
from maplestats_mcp.modules.ckan.schemas import Condition
from maplestats_mcp.shared.errors import InvalidInput, UpstreamError

PKG = "11111111-2222-3333-4444-555555555555"
RES = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
XLS_FIXTURE = (
    Path(__file__).parents[2] / "nl_stats" / "__tests__" / "migration_quarterly.xls"
).read_bytes()


def _ok(result: object) -> dict[str, object]:
    return {"success": True, "result": result}


def _workbook(sheets: dict[str, list[list[Any]]]) -> bytes:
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


def _resource(url: str, fmt: str = "CSV", **extra: Any) -> dict[str, Any]:
    return {
        "id": RES,
        "package_id": PKG,
        "name": "Tax statistics by FSA",
        "format": fmt,
        "url": url,
        "size": None,
        "last_modified": "2026-08-01T10:00:00",
        "datastore_active": False,
        **extra,
    }


def _package(licence_id: str = "ca-ogl-lgo", licence: str = "Open Government Licence - Canada"):
    return {
        "id": PKG,
        "name": "tax-stats",
        "title": "Tax statistics",
        "organization": {"id": "o1", "name": "cra-arc", "title": "Canada Revenue Agency"},
        "license_id": licence_id,
        "license_title": licence,
        "license_url": "https://open.canada.ca/en/open-government-licence-canada",
        "resources": [],
    }


def _mock_api(httpx_mock, resource: dict[str, Any], package: dict[str, Any] | None = None) -> None:
    httpx_mock.add_response(
        url=re.compile(r".*/action/resource_show\?.*"), json=_ok(resource), is_reusable=True
    )
    httpx_mock.add_response(
        url=re.compile(r".*/action/package_show\?.*"),
        json=_ok(package or _package()),
        is_reusable=True,
    )


FED_FILE = f"https://open.canada.ca/data/dataset/{PKG}/resource/{RES}/download/fsa.csv"
BLOB = "https://opencanada.blob.core.windows.net/files/fsa.csv?sig=abc"


# --- host rules and licence rules -------------------------------------------------------


def test_host_matcher_exact_and_wildcard():
    allowed = files.host_matcher(constants.PORTALS["federal"])
    assert allowed("open.canada.ca") and allowed("opencanada.blob.core.windows.net")
    assert allowed("www150.statcan.gc.ca") and allowed("www.canada.ca")
    assert not allowed("evilgc.ca") and not allowed("gc.ca.evil.com") and not allowed("example.com")
    assert files.host_matcher(constants.PORTALS["ab"])("open.alberta.ca")


@pytest.mark.parametrize(
    ("licence_id", "title", "status"),
    [
        ("ca-ogl-lgo", "Open Government Licence - Canada", "open"),
        ("queens-printers-on", "King's Printer for Ontario", "restricted"),
        ("OGNL", "No licence", "restricted"),
    ],
)
def test_licence_classification(licence_id, title, status):
    assert licences.classify(licence_id, title) == status


def test_warning_text_only_for_non_open_licences():
    assert licences.warning("open", "OGL", "https://x") is None
    text = licences.warning("restricted", "Access Only", "https://x")
    assert text and "NOT an open licence" in text and "https://x" in text
    assert "PAS" in (licences.warning("restricted", "Access Only", "https://x", "fr") or "")


# --- reading -----------------------------------------------------------------------------


async def test_federal_relative_url_redirects_to_blob_and_reads_cp1252_csv(httpx_mock):
    _mock_api(httpx_mock, _resource(f"/data/dataset/{PKG}/resource/{RES}/download/fsa.csv"))
    httpx_mock.add_response(url=FED_FILE, status_code=302, headers={"Location": BLOB})
    body = "FSA;Province;Montant\nH2X;Québec;1 200\nM5V;Ontario;3 400\n".encode("cp1252")
    httpx_mock.add_response(url=BLOB, content=body, headers={"Content-Length": str(len(body))})
    result = await files.read_resource("federal", RES, filters={"province": "québec"}, lang="fr")
    assert result.read_via == "file" and result.format == "csv"
    assert result.rows == [{"FSA": "H2X", "Province": "Québec", "Montant": "1 200"}]
    assert result.source.source_url == FED_FILE
    # A CSV declares no row count; only its width is known.
    assert [(s.name, s.rows, s.columns) for s in result.sheets] == [("csv", None, 3)]
    assert result.source.licence_status == "open" and result.source.licence_warning is None
    assert result.source.organization == "Canada Revenue Agency"
    assert result.source.landing_page and "open.canada.ca" in result.source.landing_page
    assert "Canada Revenue Agency" in result.source.citation
    assert result.provenance.licence and "ca-ogl-lgo" in result.provenance.licence


async def test_a_cut_cell_is_disclosed(httpx_mock):
    _mock_api(httpx_mock, _resource(FED_FILE))
    body = f"id,decision,year\n1,{'word ' * 200},2024\n".encode()
    httpx_mock.add_response(url=FED_FILE, content=body)
    result = await files.read_resource("federal", RES)
    assert len(result.rows[0]["decision"]) == 500
    assert "cut at 500 characters" in (result.provenance.limits or "")
    assert "'decision'" in (result.provenance.limits or "")


async def test_redirect_to_a_host_off_the_list_is_refused_before_it_is_requested(httpx_mock):
    _mock_api(httpx_mock, _resource(FED_FILE))
    httpx_mock.add_response(
        url=FED_FILE, status_code=302, headers={"Location": "https://evil.example.com/x.csv"}
    )
    with pytest.raises(UpstreamError, match="evil.example.com"):
        await files.read_resource("federal", RES)
    requested = [str(r.url) for r in httpx_mock.get_requests()]
    assert not any("evil.example.com" in u for u in requested)


async def test_redirect_to_http_is_refused(httpx_mock):
    _mock_api(httpx_mock, _resource(FED_FILE))
    httpx_mock.add_response(
        url=FED_FILE, status_code=302, headers={"Location": "http://open.canada.ca/x.csv"}
    )
    with pytest.raises(UpstreamError, match="https"):
        await files.read_resource("federal", RES)


async def test_resource_url_on_an_unlisted_host_is_never_requested(httpx_mock):
    _mock_api(httpx_mock, _resource("https://files.example.org/data.csv"))
    with pytest.raises(InvalidInput, match="files.example.org"):
        await files.read_resource("federal", RES)
    assert all("example.org" not in str(r.url) for r in httpx_mock.get_requests())


async def test_resource_id_must_not_be_a_url(httpx_mock):
    with pytest.raises(InvalidInput, match="not a URL"):
        await files.read_resource("federal", "https://evil.example.com/x.csv")
    assert httpx_mock.get_requests() == []


async def test_declared_length_over_the_cap_is_refused_without_reading_the_body(
    httpx_mock, monkeypatch
):
    monkeypatch.setattr(constants, "FILE_MAX_BYTES", 1000)
    _mock_api(httpx_mock, _resource(FED_FILE))
    httpx_mock.add_response(
        url=FED_FILE, content=b"a,b,c\n" * 10, headers={"Content-Length": "5000"}
    )
    with pytest.raises(UpstreamError, match="stops at 1,000"):
        await files.read_resource("federal", RES)


async def test_size_the_portal_states_over_the_cap_skips_the_download(httpx_mock):
    _mock_api(httpx_mock, _resource(FED_FILE, size=3_500_000_000))
    with pytest.raises(UpstreamError, match="3,500,000,000"):
        await files.read_resource("federal", RES)
    assert not any(str(r.url) == FED_FILE for r in httpx_mock.get_requests())


async def test_multi_sheet_workbook_reads_the_largest_and_says_so(httpx_mock):
    body = _workbook(
        {
            "Notes": [["Read me"], ["Source: CRA"]],
            "Data": [["FSA", "Year", "Amount"]] + [[f"H{i}X", 2022, i * 10] for i in range(25)],
        }
    )
    url = "https://files.ontario.ca/tourism/regions.xlsx"
    _mock_api(httpx_mock, _resource(url, "XLSX"), _package("OGL-ON-1.0", "Open Government Licence"))
    httpx_mock.add_response(url=url, content=body)
    result = await files.read_resource("on", RES, limit=2)
    assert result.sheet == "Data" and result.sheet_chosen_by == "largest"
    assert [s.name for s in result.sheets] == ["Notes", "Data"]
    assert result.total_rows == 25 and result.truncated
    assert result.provenance.limits and "largest" in result.provenance.limits
    named = await files.read_resource("on", RES, sheet="notes", limit=5)
    assert named.sheet == "Notes" and named.sheet_chosen_by == "request"
    with pytest.raises(InvalidInput, match="no sheet"):
        await files.read_resource("on", RES, sheet="Nope")


async def test_legacy_xls_is_read(httpx_mock):
    url = "https://files.ontario.ca/moe/MISA_2004.xls"
    _mock_api(httpx_mock, _resource(url, "XLS"))
    httpx_mock.add_response(url=url, content=XLS_FIXTURE)
    result = await files.read_resource("on", RES, limit=3)
    assert result.format == "xls" and result.rows and result.all_columns


async def test_zipped_csv_is_read_and_totalled_from_the_file(httpx_mock):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(
            "sr.csv", "Date,Type\n2026-09-01,Trees\n2026-09-02,Trees\n2026-08-01,Bins\n"
        )
    url = "https://files.ontario.ca/x/requests.zip"
    _mock_api(httpx_mock, _resource(url, "ZIP"))
    httpx_mock.add_response(url=url, content=out.getvalue())
    result = await aggregate.datastore_aggregate(
        "on",
        RES,
        group_by=["Type"],
        where=[Condition(column="Date", op="starts_with", value="2026-09")],
    )
    assert result.groups == [{"Type": "Trees", "count": 2}] and result.rows_scanned == 3
    rows = await files.read_resource("on", RES)
    assert rows.members == ["sr.csv"] and rows.total_rows == 3


async def test_header_rows_and_columns_options_reach_the_scan(httpx_mock):
    body = _workbook(
        {
            "T": [
                ["", "Visits", "Visits"],
                ["Region", "2021", "2022"],
                ["Niagara", 100, 120],
                ["Ottawa", 80, 90],
            ]
        }
    )
    url = "https://files.ontario.ca/tourism/regions.xlsx"
    _mock_api(httpx_mock, _resource(url, "XLSX"))
    httpx_mock.add_response(url=url, content=body)
    result = await files.read_resource(
        "on", RES, header_row=1, header_rows=2, columns=["Visits 2022"]
    )
    assert result.all_columns == ["Region", "Visits 2021", "Visits 2022"]
    assert result.rows == [{"Visits 2022": "120"}, {"Visits 2022": "90"}]


# --- licences in responses ----------------------------------------------------------------


async def test_bc_access_only_licence_carries_a_warning(httpx_mock):
    url = "https://www2.gov.bc.ca/assets/gov/stats/table.csv"
    _mock_api(httpx_mock, _resource(url), _package("22", "Access Only"))
    httpx_mock.add_response(url=url, content=b"a,b,c\n1,2,3\n")
    result = await files.read_resource("bc", RES)
    assert result.source.licence_status == "restricted"
    assert result.source.licence_warning and "NOT an open licence" in result.source.licence_warning
    assert result.provenance.licence and "NOT an open licence" in result.provenance.licence
    assert result.provenance.coverage and "NOT an open licence" in result.provenance.coverage


# --- DataStore ---------------------------------------------------------------------------


def _datastore_body(records: list[dict[str, Any]], total: int) -> dict[str, Any]:
    return _ok(
        {
            "fields": [
                {"id": "_id", "type": "int"},
                {"id": "Year", "type": "text"},
                {"id": "n", "type": "int"},
            ],
            "records": records,
            "total": total,
        }
    )


async def test_active_datastore_serves_rows_without_the_file(httpx_mock):
    _mock_api(httpx_mock, _resource(FED_FILE, datastore_active=True))
    httpx_mock.add_response(
        url=re.compile(r".*/action/datastore_search\?.*"),
        json=_datastore_body([{"_id": 1, "Year": "2022", "n": 5}], 40),
    )
    result = await files.read_resource("federal", RES, filters={"Year": "2022"}, limit=1)
    assert result.read_via == "datastore" and result.sheet is None
    assert result.rows == [{"Year": "2022", "n": "5"}] and result.total_rows == 40
    assert result.truncated and result.all_columns == ["Year", "n"]
    assert not any(str(r.url) == FED_FILE for r in httpx_mock.get_requests())
    # read_resource already checked the resource: datastore_search does not look it up again.
    shown = [r for r in httpx_mock.get_requests() if "resource_show" in str(r.url)]
    assert len(shown) == 1


async def test_datastore_404_falls_back_to_the_file(httpx_mock):
    _mock_api(httpx_mock, _resource(FED_FILE, datastore_active=True))
    httpx_mock.add_response(
        url=re.compile(r".*/action/datastore_search\?.*"),
        status_code=404,
        json={"success": False, "error": {"__type": "Not Found Error", "message": "Not found"}},
    )
    httpx_mock.add_response(url=FED_FILE, content=b"a,b,c\n1,2,3\n")
    result = await files.read_resource("federal", RES)
    assert result.read_via == "file" and result.rows[0]["a"] == "1"
    assert result.provenance.limits and "answered 404" in result.provenance.limits


async def test_portal_without_datastore_reads_the_file_even_if_flagged_active(httpx_mock):
    url = "https://open.alberta.ca/dataset/x/resource/y/download/t.csv"
    _mock_api(httpx_mock, _resource(url, datastore_active=True))
    httpx_mock.add_response(url=url, content=b"a,b,c\n1,2,3\n")
    result = await files.read_resource("ab", RES)
    assert result.read_via == "file"


async def test_workbook_of_comparable_sheets_returns_the_sheet_list_not_rows(httpx_mock):
    sheets = {
        f"Table {n}": [["Item", "Amount", "Note"]] + [[f"x{i}", i, "n"] for i in range(10 + n)]
        for n in range(1, 5)
    }
    url = "https://donnees.montreal.ca/dataset/x/resource/y/download/budget.xlsx"
    _mock_api(httpx_mock, _resource(url, "XLSX"), _package("cc-by", "Creative Commons"))
    httpx_mock.add_response(url=url, content=_workbook(sheets))
    listing = await files.read_resource("montreal", RES)
    assert listing.sheet is None and listing.sheet_chosen_by == "none" and listing.rows == []
    assert [s.name for s in listing.sheets] == [f"Table {n}" for n in range(1, 5)]
    assert listing.sheets[0].rows == 12 and listing.sheets[0].columns == 3
    assert listing.provenance.limits and "pass it as `sheet`" in listing.provenance.limits
    chosen = await files.read_resource("montreal", RES, sheet="table 2", limit=1)
    assert chosen.sheet == "Table 2" and chosen.rows[0]["Item"] == "x0"


def test_sheet_sizes_that_are_formatting_never_pick_a_sheet():
    # Declared sizes of 65,536 x 16,217 (NWT traffic) say nothing about where the table is.
    sizes = [("Numbered Highways", 9833, 16248), ("Access", 65536, 16217), ("Summary", 5165, 36)]
    assert files._choose_sheet(sizes, None, "xlsx") == (None, "none")
    assert files._choose_sheet([("Notes", 10, 2), ("Data", 5000, 20)], None, "xlsx") == (
        "Data",
        "largest",
    )


# --- French output -----------------------------------------------------------------------


async def test_english_citation_is_unchanged(httpx_mock):
    _mock_api(httpx_mock, _resource(FED_FILE))
    httpx_mock.add_response(url=FED_FILE, content=b"FSA,Montant\nH2X,1200\n")
    result = await files.read_resource("federal", RES)
    assert result.source.citation == (
        "Source: Canada Revenue Agency, “Tax statistics”, "
        f"https://open.canada.ca/data/en/dataset/{PKG}. Licence: Open Government Licence - "
        "Canada (ca-ogl-lgo), modified 2026-08-01."
    )
    hours = constants.FILE_CACHE_TTL_SECONDS // 3600
    assert result.provenance.freshness == f"File modified 2026-08-01; cached up to {hours} hours."


async def test_aggregate_falls_back_when_active_datastore_was_removed(httpx_mock):
    _mock_api(httpx_mock, _resource(FED_FILE, datastore_active=True))
    httpx_mock.add_response(
        url=re.compile(r".*/action/datastore_search\?.*"),
        status_code=404,
        json={"success": False, "error": {"__type": "Not Found Error", "message": "Not found"}},
    )
    httpx_mock.add_response(
        url=FED_FILE, content=b"Region,Amount,Year\nNorth,10,2025\nNorth,20,2025\n"
    )
    result = await aggregate.datastore_aggregate(
        "federal", RES, group_by=["Region"], metrics=["sum:Amount"]
    )
    assert result.groups == [{"Region": "North", "sum:Amount": 30}]
