"""Mocked tests for the OEB client, shaped on pages and files read live 2026-10-03."""

from __future__ import annotations

import io
import re
import zipfile
from urllib.parse import unquote

import pytest
from openpyxl import Workbook

from maplestats_mcp.modules.oeb import client, constants, pages, records, tools
from maplestats_mcp.modules.oeb.schemas import OebFile
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError

LISTING = re.compile(r"https://www\.oeb\.ca/ontarios-energy-sector/open-data\?page=\d")
LISTING_FR = re.compile(
    r"https://www\.oeb\.ca/fr/secteur-de-lenergie-de-lontario/donnees-ouvertes.*"
)
REL_SLUG = "electricity-reporting-record-keeping-requirements-rrr-section-2142-system-reliability"
REL_URL = "https://www.oeb.ca/documents/opendata/rrr/2024-2/ED%202.1.4.2%20System%20Reliability%20Indicators.xml"
OLD_URL = (
    "https://www.oeb.ca/documents/opendata/rrr/2023/2.1.4.2%20System%20Reliability%20Indicators.xml"
)


def _row(slug: str, title: str, body: str, freq: str, prefix: str = "/open-data/") -> str:
    return (
        '<div class="views-row"><div class="views-field views-field-title"><span class="field-content">'
        f'<a href="{prefix}{slug}" hreflang="en">{title}</a></span></div>'
        f'<div class="views-field views-field-body"><div class="field-content"><p>{body}</p></div></div>'
        '<div class="views-field views-field-field-update-frequency"><span class="views-label">'
        f'Update Frequency: </span><span class="field-content">{freq}</span></div></div>'
    )


def _listing(rows: str, *, next_page: bool = False, yearbook: bool = True) -> str:
    year = (
        '<a href="/sites/default/files/yearbook-System-Reliability-2021.xlsx">System Reliability '
        "(xlsx)</a>"
        if yearbook
        else ""
    )
    pager = (
        '<li class="pager__item pager__item--next"><a href="?page=1" rel="next">Next</a></li>'
        if next_page
        else ""
    )
    return f"<html><body><main>{year}<div class='view-content'>{rows}</div><ul>{pager}</ul></main></body></html>"


# The live reliability page: current file, "Archive:" then <details> releases;
# the 2.1.7 page splits one link in two anchors, kept here.
DATASET_PAGE = """
<html><head><link rel="alternate" hreflang="fr" href="https://www.oeb.ca/fr/donnees-ouvertes/fiabilite" /></head>
<body><main><h1 class="page-title"><span>Electricity RRR: Section 2.1.4.2 System Reliability Indicators</span></h1>
<div class="field field--name-body"><div class="field__label">Description</div><div class="field__item"><p>Provides data on reliability.</p><p>Blanks populated with zeros.</p></div></div>
<div class="field field--name-field-wysiwyg-url"><div class="field__label">URL</div><div class="field__item">
<p>Table 1: the reliability table.<br><a href="https://www.oeb.ca/documents/opendata/rrr/2024-2/ED 2.1.4.2 System Reliability Indicators.xml">https://www.oeb.ca/documents/opendata/rrr/2024-2/ED 2.1.4.2 System Reliability Indic</a><a href="https://www.oeb.ca/documents/opendata/rrr/2024-2/ED 2.1.4.2 System Reliability Indicators.xml">ators.xml</a></p>
<p><strong>Archive:</strong></p>
<details><summary>Data published August 27, 2024</summary><div class="details-wrapper"><p><a href="https://www.oeb.ca/documents/opendata/rrr/2023/2.1.4.2 System Reliability Indicators.xml">x</a></p></div></details>
<p>Date published October 6, 2023 <a href="https://www.oeb.ca/documents/opendata/rrr/2.1.4.2 Old.xml">y</a></p>
</div></div>
<div class="field field--name-field-file-types"><div class="field__label">File Types</div><div class="field__items"><div class="field__item">XML</div></div></div>
<div class="field field--name-field-update-frequency"><div class="field__label">Update Frequency</div><div class="field__item">Annually</div></div>
<div class="field field--name-field-update-frequency-note field__item">Last updated: April 30, 2026</div>
</main></body></html>
"""

# Access export, as served: escaped names, an empty value left out entirely.
ACCESS_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<dataroot xmlns:od="urn:schemas-microsoft-com:officedata">
<ED_x0020_2142_x0020_System_x0020_Reliability_x0020_Indicators>
<Current_Company_Name>Hydro Ottawa Limited</Current_Company_Name>
<Historical_Company_Name>Hydro Ottawa Limited</Historical_Company_Name>
<Year>2024</Year>
<Cause_of_Interruption>Tree Contacts - Fallen Tree on Right-of-Way</Cause_of_Interruption>
<Total_SAIDI>0.031</Total_SAIDI>
<Salaries_x002C__Wages>1.187263E+08</Salaries_x002C__Wages>
</ED_x0020_2142_x0020_System_x0020_Reliability_x0020_Indicators>
<ED_x0020_2142_x0020_System_x0020_Reliability_x0020_Indicators>
<Current_Company_Name>Alectra Utilities Corporation</Current_Company_Name>
<Historical_Company_Name>PowerStream Inc.</Historical_Company_Name>
<Year>2016</Year>
<Cause_of_Interruption>Tree Contacts</Cause_of_Interruption>
<Total_SAIDI>0.81</Total_SAIDI>
</ED_x0020_2142_x0020_System_x0020_Reliability_x0020_Indicators>
</dataroot>"""

# The licences report: Oracle-style nesting, no Access dataroot.
NESTED_XML = b"""<?xml version="1.0" encoding="UTF-8"?><ALL_LICENCES><LIST_G_LICENCE_NUMBER>
<G_LICENCE_NUMBER><LICENCE_NUMBER>ED-2016-0360</LICENCE_NUMBER><LICENCE_NAME>Alectra Utilities Corporation</LICENCE_NAME><LICENCE_TYPE>Electricity Distributor</LICENCE_TYPE></G_LICENCE_NUMBER>
<G_LICENCE_NUMBER><LICENCE_NUMBER>EB-1</LICENCE_NUMBER><LICENCE_NAME>Some Retailer</LICENCE_NAME><LICENCE_TYPE>Electricity Retailer</LICENCE_TYPE></G_LICENCE_NUMBER>
</LIST_G_LICENCE_NUMBER></ALL_LICENCES>"""


def _xlsx(rows: list[list[object]], title: str = "Sheet 1") -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = title
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()


def _mock_catalogue(httpx_mock) -> None:
    httpx_mock.add_response(
        url=LISTING,
        text=_listing(
            _row(
                REL_SLUG,
                "Electricity RRR: Section 2.1.4.2 System Reliability Indicators",
                "Reliability.",
                "Annually",
            )
        ),
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=constants.DATASET_URL.format(slug=REL_SLUG),
        text=DATASET_PAGE,
        is_reusable=True,
        is_optional=True,
    )


def test_label_decodes_access_escapes_and_namespaces():
    assert (
        records.label("Company_Name__x0028_Merged_or_Current_x0029_")
        == "Company Name (Merged or Current)"
    )
    assert records.label("{urn:schemas-microsoft-com:xml-analysis:rowset}Year") == "Year"
    assert records.label("ED_x0020_212_x0020_Customers_x0020__x0026__x0020_Connections") == (
        "ED 212 Customers & Connections"
    )


def test_to_cell_numbers_and_blanks():
    assert records.to_cell("1.187263E+08") == pytest.approx(118726300.0)
    assert records.to_cell("2024") == 2024
    assert records.to_cell("79.16%") == "79.16%"
    assert records.to_cell("  ") is None
    assert records.to_cell("EB-2015-0245\nDecember 17, 2019") == "EB-2015-0245 December 17, 2019"


def test_xml_records_handles_nested_reports_and_missing_elements():
    rows = [r for _, r in records.xml_records(ACCESS_XML)]
    assert len(rows) == 2
    assert "Salaries, Wages" in rows[0] and "Salaries, Wages" not in rows[1]
    nested = list(records.xml_records(NESTED_XML))
    assert [tag for tag, _ in nested] == ["G LICENCE NUMBER", "G LICENCE NUMBER"]


def test_xml_records_refuses_a_dtd():
    body = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x><r><f>&a;</f></r></x>'
    with pytest.raises(Exception, match="DTD"):
        list(records.xml_records(body))


def test_parse_dataset_page_releases_captions_and_split_links():
    page = pages.parse_dataset_page(DATASET_PAGE, REL_SLUG)
    assert [f.release for f in page.files] == ["current", "2024-08-27", "2023-10-06"]
    assert page.files[0].caption == "Table 1: the reliability table."
    assert page.last_updated is not None and page.last_updated.isoformat() == "2026-04-30"
    assert page.fr_path == "/fr/donnees-ouvertes/fiabilite"
    assert page.file_types == ["XML"]


def test_parse_hop_page_labels_bare_xml_links():
    html = (
        "<main><a href='https://www.oeb.ca/_html/costawards/costawards_case.php?yr=2019'>Intervenor "
        "Cost Award Report: by Case</a><a href='https://www.oeb.ca/_html/costawards/data/"
        "section30_cases_2019.xml'>.xml</a><a href='https://elsewhere.example/x.xml'>other</a></main>"
    )
    files = pages.parse_hop_page(html, "https://www.oeb.ca/x")
    assert [(f.name, f.caption) for f in files] == [
        ("section30_cases_2019.xml", "Intervenor Cost Award Report: by Case")
    ]


async def test_list_datasets_follows_pager_and_adds_yearbook(httpx_mock):
    httpx_mock.add_response(
        url=f"{constants.LISTING_URL}?page=0",
        text=_listing(_row(REL_SLUG, "Reliability", "Reliability.", "Annually"), next_page=True),
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=f"{constants.LISTING_URL}?page=1",
        text=_listing(
            _row("applications-oeb", "Applications before the OEB", "Active applications.", "Daily")
        ),
    )
    httpx_mock.add_response(url=constants.DATASET_URL.format(slug=REL_SLUG), text=DATASET_PAGE)
    httpx_mock.add_response(
        url=constants.DATASET_URL.format(slug="applications-oeb"),
        text=DATASET_PAGE.replace("2.1.4.2", "apps").replace(
            "https://www.oeb.ca/fr/donnees-ouvertes/fiabilite", "https://www.oeb.ca/fr/x"
        ),
    )
    result = await tools.oeb_list_datasets()
    assert [d.slug for d in result.datasets] == [
        REL_SLUG,
        "applications-oeb",
        constants.YEARBOOK_SLUG,
    ]
    rel = result.datasets[0]
    assert (rel.current_files, rel.archived_files, rel.readable) == (1, 2, True)
    assert "Open Government Licence – Ontario" in (result.provenance.licence or "")
    filtered = await tools.oeb_list_datasets("applications")
    assert [d.slug for d in filtered.datasets] == ["applications-oeb"]


async def test_an_empty_listing_page_is_an_error_and_not_cached(httpx_mock):
    page_zero = f"{constants.LISTING_URL}?page=0"
    httpx_mock.add_response(url=page_zero, text=_listing(""))
    with pytest.raises(UpstreamError, match="showed no datasets"):
        await client._listing_rows("en")
    # The degraded page was not stored: the next call reads the listing again.
    httpx_mock.add_response(url=page_zero, text=_listing(_row(REL_SLUG, "Reliability", "R.", "x")))
    rows = await client._listing_rows("en")
    assert [r.slug for r in rows] == [REL_SLUG]


async def test_a_pager_that_never_ends_is_an_error_and_not_cached(httpx_mock, monkeypatch):
    monkeypatch.setattr(constants, "MAX_LISTING_PAGES", 2)
    httpx_mock.add_response(
        url=LISTING,
        text=_listing(_row(REL_SLUG, "Reliability", "R.", "x"), next_page=True),
        is_reusable=True,
    )
    for _ in range(2):
        with pytest.raises(UpstreamError, match="partial catalogue"):
            await client._listing_rows("en")
    # 2 pages per call, and the second call did not find the first one's rows cached.
    assert len(httpx_mock.get_requests()) == 4


async def test_a_page_without_yearbook_links_gives_no_files_and_is_not_cached(httpx_mock):
    page_zero = f"{constants.LISTING_URL}?page=0"
    httpx_mock.add_response(url=page_zero, text=_listing("", yearbook=False))
    assert (await client._yearbook_page("en")).files == []
    httpx_mock.add_response(url=page_zero, text=_listing(""))
    page = await client._yearbook_page("en")
    assert [f.name for f in page.files] == ["yearbook-System-Reliability-2021.xlsx"]


async def test_french_titles_come_from_the_french_listing(httpx_mock):
    _mock_catalogue(httpx_mock)
    httpx_mock.add_response(
        url=LISTING_FR,
        text=_listing(
            _row(
                "fiabilite",
                "Indicateurs de fiabilité du système",
                "Fiabilité.",
                "Chaque année",
                "/fr/donnees-ouvertes/",
            ),
            yearbook=False,
        ),
        is_reusable=True,
    )
    result = await tools.oeb_list_datasets("fiabilité", lang="fr")
    assert result.datasets[0].title == "Indicateurs de fiabilité du système"
    assert result.datasets[0].update_frequency == "Chaque année"
    assert "Licence du gouvernement ouvert" in (result.provenance.licence or "")


async def test_query_filters_distributor_year_and_fields(httpx_mock):
    _mock_catalogue(httpx_mock)
    httpx_mock.add_response(url=REL_URL, content=ACCESS_XML)
    result = await tools.oeb_query_dataset(
        "system reliability", distributor="hydro ottawa", year=2024, fields=["SAIDI"]
    )
    assert result.columns == [
        "Current Company Name",
        "Historical Company Name",
        "Year",
        "Total SAIDI",
    ]
    assert result.rows == [
        {
            "Current Company Name": "Hydro Ottawa Limited",
            "Historical Company Name": "Hydro Ottawa Limited",
            "Year": 2024,
            "Total SAIDI": 0.031,
        }
    ]
    assert result.matched_distributors == ["Hydro Ottawa Limited"]


async def test_query_rejects_a_year_that_would_match_by_prefix(httpx_mock):
    # year is matched by prefix (2024 finds 2024-25), so 202 would match 2020-2029.
    for year in (202, 20, 0, 21000, -2024):
        with pytest.raises(InvalidInput, match="four-digit year between 1900 and 2100"):
            await client.query_dataset(REL_SLUG, year=year)
    with pytest.raises(InvalidInput, match="année à quatre chiffres entre 1900 et 2100"):
        await client.query_dataset(REL_SLUG, year=202, lang="fr")
    assert httpx_mock.get_requests() == []


async def test_query_matches_historical_names_and_where(httpx_mock):
    _mock_catalogue(httpx_mock)
    httpx_mock.add_response(url=REL_URL, content=ACCESS_XML)
    result = await tools.oeb_query_dataset(
        REL_SLUG, distributor="PowerStream", where={"cause of interruption": "tree contacts"}
    )
    assert result.total_matched == 1 and result.rows[0]["Year"] == 2016


async def test_query_an_archived_release(httpx_mock):
    _mock_catalogue(httpx_mock)
    httpx_mock.add_response(url=OLD_URL, content=ACCESS_XML)
    result = await tools.oeb_query_dataset(REL_SLUG, release="2024-08-27")
    assert result.file.release == "2024-08-27" and result.total_matched == 2


async def test_unknown_column_lists_the_columns(httpx_mock):
    _mock_catalogue(httpx_mock)
    httpx_mock.add_response(url=REL_URL, content=ACCESS_XML)
    with pytest.raises(InvalidInput, match="Total SAIDI"):
        await tools.oeb_query_dataset(REL_SLUG, where={"colour": "blue"})


async def test_describe_reports_fields_years_and_companies(httpx_mock):
    _mock_catalogue(httpx_mock)
    httpx_mock.add_response(url=REL_URL, content=ACCESS_XML)
    detail = await tools.oeb_describe_dataset(REL_SLUG)
    assert detail.record_count == 2
    assert detail.years == ["2016", "2024"]
    assert "PowerStream Inc." in detail.distributors
    saidi = next(f for f in detail.fields if f.name == "Total SAIDI")
    assert saidi.numeric and saidi.filled == 2
    wages = next(f for f in detail.fields if f.name == "Salaries, Wages")
    assert wages.filled == 1


async def test_an_html_error_page_instead_of_xml_is_an_upstream_error(httpx_mock):
    _mock_catalogue(httpx_mock)
    httpx_mock.add_response(url=REL_URL, content=b"\n\nSorry, maintenance")
    with pytest.raises(UpstreamError, match="not XML"):
        await tools.oeb_query_dataset(REL_SLUG)


async def test_unknown_dataset_is_not_found(httpx_mock):
    _mock_catalogue(httpx_mock)
    with pytest.raises(NotFound):
        await tools.oeb_describe_dataset("pipeline tolls")


async def test_rates_label_fields_from_the_data_keys(httpx_mock):
    spec = constants.RATE_TABLES["electricity_residential"]
    bill = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?><BillDataTable>
    <BillDataRow><Dist>Toronto Hydro-Electric System Limited</Dist><Class>RESIDENTIAL</Class><YEAR>2026</YEAR><SC>42.36</SC><GA_RR_NONRPP>0.0036</GA_RR_NONRPP><VC/></BillDataRow>
    <BillDataRow><Dist>Hydro Ottawa Limited</Dist><Class>RESIDENTIAL</Class><YEAR>2026</YEAR><SC>30.1</SC></BillDataRow>
    </BillDataTable>"""
    keys = _xlsx(
        [
            ["dataname", "description", "value/format"],
            ["<SC>", "monthly fixed charge", "cents/kWh"],
            ["<GA_RR_NONRPP>", "Global adjustment rate rider", "cents/kWh"],
        ],
        "Electricity",
    )
    httpx_mock.add_response(url=spec["url"], content=bill)
    httpx_mock.add_response(url=spec["keys"], content=keys)
    result = await tools.oeb_rates("electricity_residential", distributor="toronto hydro")
    assert result.total_matched == 1 and result.rows[0]["SC"] == 42.36
    fields = {f.name: f for f in result.fields}
    assert fields["GA RR NONRPP"].description == "Global adjustment rate rider"
    assert result.rows[0]["VC"] is None


async def test_rpp_history_reads_the_sheet_with_dates(httpx_mock):
    from datetime import date

    spec = constants.RATE_TABLES["rpp_time_of_use"]
    workbook = Workbook()
    first = workbook.active
    assert first is not None
    first.title = "Time-of-Use"
    first.append(
        ["Effective date", "Off-Peak price \n(¢ per kWh)", "Mid-Peak price", "On-Peak price"]
    )
    first.append([date(2025, 11, 1), 9.8, 15.7, 20.3])
    workbook.create_sheet("Tiered").append(["Effective date", "Lower", "Threshold", "Higher"])
    out = io.BytesIO()
    workbook.save(out)
    httpx_mock.add_response(url=spec["url"], content=out.getvalue())
    result = await tools.oeb_rates("rpp_time_of_use")
    assert result.rows == [
        {
            "Effective date": "2025-11-01",
            "Off-Peak price (¢ per kWh)": 9.8,
            "Mid-Peak price": 15.7,
            "On-Peak price": 20.3,
        }
    ]
    with pytest.raises(InvalidInput):
        await tools.oeb_rates("rpp_tiered", distributor="Toronto Hydro")


async def test_xlsx_header_below_title_rows(httpx_mock):
    body = _xlsx(
        [
            ["2025 Rates Database"],
            ["This database does not include regulatory charges."],
            [],
            ["Company Name", "Effective_date", "Service Classification", "RateRider_Value"],
            ["Hydro One Networks Inc.", "2025-01-01", "RESIDENTIAL", "0.22"],
        ],
        "Export",
    )
    rows = list(records.xlsx_records(body, "Export"))
    assert rows == [
        {
            "Company Name": "Hydro One Networks Inc.",
            "Effective_date": "2025-01-01",
            "Service Classification": "RESIDENTIAL",
            "RateRider_Value": 0.22,
        }
    ]


def test_select_file_by_year_in_name_not_position():
    files = client._files(
        pages.DatasetPage(
            slug="s",
            title="t",
            description="",
            file_types=[],
            update_frequency=None,
            last_updated=None,
            fr_path=None,
            files=[
                pages.PageFile(
                    url=f"https://www.oeb.ca/{y}-Rates.xlsx",
                    name=f"{y}-Rates.xlsx",
                    caption=None,
                    release="current",
                    format="xlsx",
                )
                for y in (2025, 2024)
            ],
        )
    )
    assert client._select_file(files, "2024", None, "en").name == "2024-Rates.xlsx"
    assert client._select_file(files, "2", None, "en").name == "2024-Rates.xlsx"


def test_docstrings_have_use_for_and_bilingual_keywords():
    for fn in (
        tools.oeb_list_datasets,
        tools.oeb_describe_dataset,
        tools.oeb_query_dataset,
        tools.oeb_rates,
    ):
        doc = fn.__doc__ or ""
        assert "Use for:" in doc and "Keywords:" in doc and "Mots-clés :" in doc
        english = doc.split("Keywords:")[1].split("Mots-clés :")[0]
        french = doc.split("Mots-clés :")[1]
        assert len([k for k in english.split(",") if k.strip()]) >= 8
        assert len([k for k in french.split(",") if k.strip()]) >= 8


def _mock_french_listing(httpx_mock) -> None:
    httpx_mock.add_response(
        url=LISTING_FR,
        text=_listing(
            _row(
                "fiabilite",
                "Indicateurs de fiabilité du système",
                "Fiabilité.",
                "Chaque année",
                "/fr/donnees-ouvertes/",
            ),
            yearbook=False,
        ),
        is_reusable=True,
    )


async def test_bad_rate_table_in_french():
    with pytest.raises(InvalidInput, match="Entrée invalide") as excinfo:
        await client.get_rates("water", lang="fr")
    assert "table doit être l'une de" in str(excinfo.value)


async def test_unknown_column_in_french(httpx_mock):
    _mock_catalogue(httpx_mock)
    _mock_french_listing(httpx_mock)
    httpx_mock.add_response(url=REL_URL, content=ACCESS_XML)
    with pytest.raises(InvalidInput, match="aucune colonne ne correspond") as excinfo:
        await tools.oeb_query_dataset(REL_SLUG, where={"colour": "blue"}, lang="fr")
    assert str(excinfo.value).startswith("Entrée invalide")
    assert "Total SAIDI" in str(excinfo.value)


async def test_query_provenance_in_french(httpx_mock):
    _mock_catalogue(httpx_mock)
    _mock_french_listing(httpx_mock)
    httpx_mock.add_response(url=REL_URL, content=ACCESS_XML)
    result = await tools.oeb_query_dataset(REL_SLUG, max_rows=5, lang="fr")
    assert result.provenance.licence is not None
    assert "Licence du gouvernement ouvert – Ontario" in result.provenance.licence
    assert result.provenance.limits is not None
    assert result.provenance.limits.startswith("Les 5 premières lignes correspondantes.")


async def test_query_provenance_english_unchanged(httpx_mock):
    _mock_catalogue(httpx_mock)
    httpx_mock.add_response(url=REL_URL, content=ACCESS_XML)
    result = await tools.oeb_query_dataset(REL_SLUG, max_rows=5)
    assert result.provenance.licence == constants.LICENCE
    assert result.provenance.limits == (
        "First 5 matching rows. Blank values the distributors left were published as zeros "
        "in many RRR files (as the dataset pages state)."
    )


def _release_files() -> list[OebFile]:
    def page_file(name: str, release: str) -> pages.PageFile:
        return pages.PageFile(
            url=f"https://www.oeb.ca/{name}",
            name=name,
            caption=None,
            release=release,
            format="xml",
        )

    return client._files(
        pages.DatasetPage(
            slug="s",
            title="t",
            description="",
            file_types=[],
            update_frequency=None,
            last_updated=None,
            fr_path=None,
            files=[
                page_file("current-a.xml", "current"),
                page_file("current-b.xml", "current"),
                page_file("old-a.xml", "2023-04-30"),
                page_file("old-b.xml", "2023-04-30"),
            ],
        )
    )


def test_select_file_position_indexes_the_release_filtered_pool():
    files = _release_files()
    # "1" with a release is that release's first file, not the page's first.
    assert client._select_file(files, "1", "2023-04-30", "en").name == "old-a.xml"
    assert client._select_file(files, "2", "2023-04-30", "en").name == "old-b.xml"
    # Without a release the position still counts over the whole page.
    assert client._select_file(files, "3", None, "en").name == "old-a.xml"


def test_select_file_rejects_position_zero_and_past_the_end():
    files = _release_files()
    with pytest.raises(InvalidInput, match="start at 1"):
        client._select_file(files, "0", None, "en")
    with pytest.raises(InvalidInput, match="start at 1"):
        client._select_file(files, "0", "2023-04-30", "en")
    # Two files in the release: position 3 exists on the page but not there.
    with pytest.raises(InvalidInput, match="positions 1 to 2"):
        client._select_file(files, "3", "2023-04-30", "en")
    with pytest.raises(InvalidInput, match="positions 1 à 2"):
        client._select_file(files, "3", "2023-04-30", "fr")
    with pytest.raises(InvalidInput, match="positions 1 to 4"):
        client._select_file(files, "9", None, "en")


async def test_query_release_with_file_position_reads_that_release(httpx_mock):
    _mock_catalogue(httpx_mock)
    httpx_mock.add_response(url=OLD_URL, content=ACCESS_XML)
    result = await tools.oeb_query_dataset(REL_SLUG, file="1", release="2024-08-27")
    assert result.file.release == "2024-08-27"
    assert unquote(result.file.url) == unquote(OLD_URL)


def test_to_cell_keeps_identifiers_as_strings():
    # Zero padding and very long digit runs are identifiers, not amounts.
    assert records.to_cell("000510") == "000510"
    assert records.to_cell("-007") == "-007"
    assert records.to_cell("00") == "00"
    assert records.to_cell("12345678901234567890") == "12345678901234567890"
    # Plain numbers still convert, including a lone zero and decimals.
    assert records.to_cell("0") == 0
    assert records.to_cell("510") == 510
    assert records.to_cell("0.5") == 0.5
    assert records.to_cell("-12") == -12
    assert records.to_cell("123456789012345") == 123456789012345


def _declared_a1(body: bytes) -> bytes:
    """The same workbook with its sheet's <dimension> cut to A1, as one writer leaves it."""
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(body)) as source,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = re.sub(rb'<dimension ref="[^"]*"', b'<dimension ref="A1"', data)
            target.writestr(item, data)
    return out.getvalue()


XLSX_URL = (
    "https://www.oeb.ca/documents/opendata/rrr/2024-2/ED 2.1.4.2 System Reliability Indicators.xlsx"
)


def _workbook_a1() -> bytes:
    body = _declared_a1(
        _xlsx(
            [
                ["Company Name", "Year", "Total SAIDI"],
                ["Hydro Ottawa Limited", 2024, 0.031],
                ["Alectra Utilities Corporation", 2024, 0.81],
            ],
            "Export",
        )
    )
    declared = zipfile.ZipFile(io.BytesIO(body)).read("xl/worksheets/sheet1.xml")
    assert b'<dimension ref="A1"' in declared
    return body


def test_xlsx_records_reads_a_sheet_that_declares_its_size_as_a1():
    # Confirmed live on other agencies' workbooks (shared/xlsx_sheets.fix_dimensions): a
    # sheet declaring just A1 made openpyxl yield one row, so a whole sheet read as empty.
    rows = list(records.xlsx_records(_workbook_a1(), "Export"))
    assert [r["Company Name"] for r in rows] == [
        "Hydro Ottawa Limited",
        "Alectra Utilities Corporation",
    ]


async def test_describe_and_query_read_an_xlsx_declared_as_a1(httpx_mock):
    httpx_mock.add_response(
        url=LISTING,
        text=_listing(_row(REL_SLUG, "Reliability", "Reliability.", "Annually")),
        is_reusable=True,
    )
    # The dataset page links a workbook where the shared page links XML.
    httpx_mock.add_response(
        url=constants.DATASET_URL.format(slug=REL_SLUG),
        text=DATASET_PAGE.replace("Indicators.xml", "Indicators.xlsx"),
        is_reusable=True,
    )
    httpx_mock.add_response(url=client.request_url(XLSX_URL), content=_workbook_a1())
    detail = await tools.oeb_describe_dataset(REL_SLUG)
    assert detail.record_count == 2 and detail.years == ["2024"]
    result = await tools.oeb_query_dataset(REL_SLUG, distributor="alectra", year=2024)
    assert result.total_matched == 1 and result.rows[0]["Total SAIDI"] == 0.81


# Oracle Reports groups nested two deep: the parent's own fields (NUM, NAME) sit before
# its LIST_G_B, the child records share one set of fields (ADDR, NAME), and the second
# G_A has no children at all.
NESTED_GROUPS_XML = b"""<?xml version="1.0" encoding="UTF-8"?><REPORT><LIST_G_A>
<G_A><NUM>ED-1</NUM><NAME>Alectra</NAME><LIST_G_B>
<G_B><ADDR>1 Main</ADDR><NAME>Depot</NAME></G_B>
<G_B><ADDR>2 Side</ADDR><NAME>Annex</NAME></G_B>
</LIST_G_B></G_A>
<G_A><NUM>ED-2</NUM><NAME>Hydro Two</NAME></G_A>
</LIST_G_A></REPORT>"""


def test_xml_records_carry_a_parent_groups_fields_onto_its_child_records():
    # Once a child record was read inside <G_A>, the parent's own NUM and NAME were
    # dropped, so the addresses came back with no licence they belonged to.
    rows = list(records.xml_records(NESTED_GROUPS_XML))
    assert rows == [
        # The child's own NAME keeps the plain name; the parent's takes its tag as a prefix.
        ("G B", {"NUM": "ED-1", "G A NAME": "Alectra", "ADDR": "1 Main", "NAME": "Depot"}),
        ("G B", {"NUM": "ED-1", "G A NAME": "Alectra", "ADDR": "2 Side", "NAME": "Annex"}),
        ("G A", {"NUM": "ED-2", "NAME": "Hydro Two"}),
    ]


def test_a_column_never_changes_meaning_between_rows_of_one_record_tag():
    # A field Access leaves out of one row (an empty value) must not let the parent's NAME
    # take its place: once the records of a tag have used NAME, the parent's is prefixed.
    body = (
        b"<R><LIST_G_A><G_A><NUM>1</NUM><NAME>Alectra</NAME><LIST_G_B>"
        b"<G_B><ADDR>1 Main</ADDR><NAME>Depot</NAME></G_B><G_B><ADDR>2 Side</ADDR></G_B>"
        b"</LIST_G_B></G_A></LIST_G_A></R>"
    )
    assert [r for _, r in records.xml_records(body)] == [
        {"NUM": 1, "G A NAME": "Alectra", "ADDR": "1 Main", "NAME": "Depot"},
        {"NUM": 1, "G A NAME": "Alectra", "ADDR": "2 Side"},
    ]


def test_a_leaf_directly_under_the_document_root_is_not_carried():
    # The root's own leaves are report parameters (a run year), not data of the groups.
    body = (
        b"<R><P_RUN>2026</P_RUN><LIST_G_A><G_A><NUM>1</NUM><LIST_G_B>"
        b"<G_B><X>1</X></G_B></LIST_G_B></G_A></LIST_G_A></R>"
    )
    assert [r for _, r in records.xml_records(body)] == [{"NUM": 1, "X": 1}]


def test_xml_records_carry_fields_through_three_levels():
    body = (
        b"<R><LIST_G_A><G_A><NUM>ED-1</NUM><LIST_G_B><G_B><SITE>North</SITE><LIST_G_C>"
        b"<G_C><METER>M1</METER></G_C><G_C><METER>M2</METER></G_C></LIST_G_C></G_B></LIST_G_B>"
        b"</G_A></LIST_G_A></R>"
    )
    assert [r for _, r in records.xml_records(body)] == [
        {"NUM": "ED-1", "SITE": "North", "METER": "M1"},
        {"NUM": "ED-1", "SITE": "North", "METER": "M2"},
    ]


# iterparse reads 16 KB at a time and builds the tree of the whole chunk before it hands back
# events, so when a record ends its parents already hold what was written after it: the next
# record (started, no children yet, so it looked like an empty leaf field) and the parent's
# fields that follow the nested list. Bodies are far over 16 KB so every kind of chunk edge
# occurs, and every record must have exactly the columns it should.
RELIABILITY_TAG = "ED_x0020_2142_x0020_System_x0020_Reliability_x0020_Indicators"


def _flat_body(rows: int = 5000, tag: str = "ED_x0020_Row") -> bytes:
    row = (
        f"<{tag}><Company_Name>Hydro One</Company_Name><Year>2024</Year><SAIDI>1.5</SAIDI></{tag}>"
    )
    return f'<?xml version="1.0"?><dataroot xmlns:od="urn:x">{row * rows}</dataroot>'.encode()


def test_a_large_flat_file_keeps_exactly_the_columns_of_each_record():
    body = _flat_body()
    assert len(body) > 16 * 1024 * 20
    found = list(records.xml_records(body))
    assert len(found) == 5000
    assert {tag for tag, _ in found} == {"ED Row"}
    assert {tuple(record) for _, record in found} == {("Company Name", "Year", "SAIDI")}


def test_a_large_nested_file_keeps_exactly_the_columns_of_each_record():
    group = (
        "<G_A><NUM>ED-{n}</NUM><LIST_G_B><G_B><X>1</X></G_B><G_B><X>2</X></G_B></LIST_G_B>"
        "<CS_TOTAL>5</CS_TOTAL></G_A>"
    )
    groups = "".join(group.format(n=n) for n in range(2000))
    body = f"<REPORT><LIST_G_A>{groups}</LIST_G_A></REPORT>".encode()
    assert len(body) > 16 * 1024 * 5
    found = list(records.xml_records(body))
    assert len(found) == 4000
    # A field written after the nested list (CS_TOTAL) is never carried, wherever a chunk ends.
    assert {tuple(record) for _, record in found} == {("NUM", "X")}
    assert [record["NUM"] for _, record in found[:4]] == ["ED-0", "ED-0", "ED-1", "ED-1"]


def test_a_large_flat_file_does_not_hide_an_unknown_column_name():
    # The stray column was named after the record tag; where and fields match by substring,
    # so "reliability" looked like a known column.
    body = _flat_body(3000, RELIABILITY_TAG)
    scan = client._query_scan(body, "xml", None, None, None, {"reliability": "x"}, [], 10)
    assert scan["columns"] == ["Company Name", "Year", "SAIDI"]
    assert scan["unknown_where"] == ["reliability"]


@pytest.mark.parametrize(
    ("column", "value", "found"),
    [
        ("Loss Factor", "1.5", [1.5]),
        ("Loss Factor", "1,5", [1.5]),
        ("Loss Factor", "15", [15]),
        ("Change", "5", [5]),
        ("Change", "-5", [-5]),
        ("Customers", "12500", ["12,500"]),
        ("Code", "0015", ["0015"]),
        ("Name", "hydro one", ["Hydro One"]),
    ],
)
def test_where_compares_numbers_as_numbers(column, value, found):
    # Punctuation was dropped from both sides, so 1.5 matched 15 and 5 matched -5.
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Name", "Loss Factor", "Change", "Customers", "Code"])
    sheet.append(["Hydro One", 1.5, -5, "12,500", "0015"])
    sheet.append(["Alectra", 15, 5, "125", "15"])
    out = io.BytesIO()
    book.save(out)
    scan = client._query_scan(
        out.getvalue(), "xlsx", sheet.title, None, None, {column: value}, [], 10
    )
    assert scan["total"] == 1
    assert [row[column] for row in scan["rows"]] == found


async def test_query_finds_child_records_by_their_parent_groups_company(httpx_mock):
    _mock_catalogue(httpx_mock)
    nested = NESTED_GROUPS_XML.replace(
        b"<NAME>Alectra</NAME>", b"<LICENCE_NAME>Alectra</LICENCE_NAME>"
    )
    httpx_mock.add_response(url=REL_URL, content=nested)
    result = await tools.oeb_query_dataset(REL_SLUG, distributor="alectra")
    assert [r["ADDR"] for r in result.rows] == ["1 Main", "2 Side"]
    assert result.matched_distributors == ["Alectra"]


async def test_query_with_a_distributor_that_matches_nothing_still_sees_the_year_column(
    httpx_mock,
):
    # The year column was only noticed on rows that already matched the distributor,
    # so a name matching no row said "This file has no year column", which is false.
    _mock_catalogue(httpx_mock)
    httpx_mock.add_response(url=REL_URL, content=ACCESS_XML)
    result = await tools.oeb_query_dataset(REL_SLUG, distributor="Foo Hydro", year=2024)
    assert result.total_matched == 0 and result.rows == []


async def test_a_dataset_page_with_no_files_is_an_error_and_not_cached(httpx_mock):
    url = constants.DATASET_URL.format(slug=REL_SLUG)
    maintenance = "<html><body><main><h1>We will be back soon</h1></main></body></html>"
    httpx_mock.add_response(url=url, text=maintenance)
    with pytest.raises(UpstreamError, match="lists no files"):
        await client._dataset_page(REL_SLUG, "en")
    # The maintenance page was not stored: the next call reads the page again.
    httpx_mock.add_response(url=url, text=DATASET_PAGE)
    page = await client._dataset_page(REL_SLUG, "en")
    assert len(page.files) == 3


async def test_list_datasets_survives_one_dataset_page_without_files(httpx_mock):
    # One bad page must not fail the whole catalogue: it is listed unreadable, and
    # read again on the next call (the yearbook page is handled the same way).
    httpx_mock.add_response(
        url=f"{constants.LISTING_URL}?page=0",
        text=_listing(
            _row(REL_SLUG, "Reliability", "Reliability.", "Annually")
            + _row("applications-oeb", "Applications", "Active.", "Daily")
        ),
        is_reusable=True,
    )
    httpx_mock.add_response(url=constants.DATASET_URL.format(slug=REL_SLUG), text=DATASET_PAGE)
    httpx_mock.add_response(
        url=constants.DATASET_URL.format(slug="applications-oeb"),
        text="<html><body><main>maintenance</main></body></html>",
    )
    result = await tools.oeb_list_datasets()
    by_slug = {d.slug: d for d in result.datasets}
    assert by_slug[REL_SLUG].readable and not by_slug["applications-oeb"].readable
    assert by_slug["applications-oeb"].title == "Applications"
