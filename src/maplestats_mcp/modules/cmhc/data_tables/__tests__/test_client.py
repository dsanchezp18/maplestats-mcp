"""Tests for cmhc.data_tables' client.py, shaped around the real
www.cmhc-schl.gc.ca "Data Tables" quirks confirmed live this session
(see client.py's module docstring): the default download link already
present in a static hidden input, no `selected` option on the edition/
geography <select>s (first option is the default), and the
GetFileDetails resolver API's exact request/response shape.
"""

from __future__ import annotations

import pytest

from maplestats_mcp.modules.cmhc.data_tables import client, constants
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError
from maplestats_mcp.shared.i18n import reset_call_lang, set_call_lang

_LISTING_HTML = """
<html><body>
<ul>
<li><a href="/professionals/housing-markets-data-and-research/housing-data/data-tables/rental-market/urban-rental-market-survey-data-vacancy-rates">Vacancy  Rates</a></li>
<li><a href="/professionals/housing-markets-data-and-research/housing-data/data-tables/rental-market/urban-rental-market-survey-data-vacancy-rates">Vacancy  Rates (again)</a></li>
<li><a href="/professionals/housing-markets-data-and-research/housing-data/data-tables/rental-market/average-apartment-rents-vacant-occupied">Average Apartment Rents (Vacant &amp; Occupied)</a></li>
<li><a href="/professionals/housing-markets-data-and-research/housing-data/data-tables/household-characteristics/households-type-tenure">Households by Type and Tenure</a></li>
</ul>
</body></html>
"""

_DETAIL_HTML = """
<html><body>
<h1>Urban Rental Market Survey Data: Vacancy Rates</h1>
<div class="pdf-landing">
<p>Vacancy rates for rental townhomes and apartments in urban centres with at least 10,000 people.</p>
</div>
<dl>
<dt>Document Type:</dt><dd id="DocumentTag">Excel</dd>
<dt>Date Published:</dt><dd id="DatePublishedTag">April 17, 2024</dd>
</dl>
<input type="hidden" id="DataSource" name="DataSource" value="/sitecore/content/CMHC/Sites/Main/Home/professionals/housing-markets-data-and-research/housing-data/data-tables/rental-market/urban-rental-market-survey-data-vacancy-rates" />
<input type="hidden" id="document-url" name="document-url" value="https://assets.cmhc-schl.gc.ca/sites/cmhc/.../urban-rental-market-survey-data-vacancy-rates-2023-en.xlsx?rev=3ae15c68" />
<select id="pdf_geo" name="pdf_geo">
<option value="{9EE6E91C-4719-412C-909E-A4B27F3FB16E}">Canada</option>
</select>
<select id="pdf_edition" name="pdf_edition">
<option value="{43CC6A09-EF7F-40D4-9CBB-3C3B1C6FBB41}">October 2023</option>
<option value="{C624D5A4-62BC-4724-BBC7-D86E975CDEA2}">October 2022</option>
</select>
</body></html>
"""

_GET_FILE_DETAILS_JSON = {
    "FileName": "",
    "Author": "CMHC",
    "DatePublished": "March 2, 2023",
    "IdNumber": "",
    "Thumbnail": "https://assets.cmhc-schl.gc.ca/sites/cmhc/shared/images/default_excel_doc.png",
    "ProductType": None,
    "DocumentUrl": (
        "https://assets.cmhc-schl.gc.ca/sites/cmhc/.../urban-rental-market-survey-data-"
        "vacancy-rates-2022-en.xlsx?rev=c42a7e1c"
    ),
}


async def test_list_tables_dedupes_and_filters_by_category(httpx_mock):
    httpx_mock.add_response(
        url=f"{constants.BASE_URL}{constants.DATA_TABLES_PATH}/rental-market",
        text=_LISTING_HTML,
    )
    result = await client.list_tables("rental-market")
    assert result.total_count == 2
    # Doubled spaces in upstream titles are collapsed.
    assert "Vacancy Rates" in {t.title for t in result.tables}
    slugs = {t.slug for t in result.tables}
    assert slugs == {
        "urban-rental-market-survey-data-vacancy-rates",
        "average-apartment-rents-vacant-occupied",
    }


async def test_get_table_parses_detail_page(httpx_mock):
    httpx_mock.add_response(
        url=(
            f"{constants.BASE_URL}{constants.DATA_TABLES_PATH}/rental-market/"
            "urban-rental-market-survey-data-vacancy-rates"
        ),
        text=_DETAIL_HTML,
    )
    result = await client.get_table(
        "rental-market", "urban-rental-market-survey-data-vacancy-rates"
    )
    assert result.title == "Urban Rental Market Survey Data: Vacancy Rates"
    assert "Vacancy rates for rental" in result.description
    assert result.data_source is not None
    assert result.data_source.endswith("urban-rental-market-survey-data-vacancy-rates")
    assert result.document_type == "Excel"
    assert result.date_published == "April 17, 2024"
    assert [g.name for g in result.geographies] == ["Canada"]
    assert [e.label for e in result.editions] == ["October 2023", "October 2022"]
    # Confirmed live: the default download link is already in the static HTML.
    assert result.default_download_url is not None
    assert result.default_download_url.endswith("-2023-en.xlsx?rev=3ae15c68")


async def test_get_download_url_resolves_default_edition(httpx_mock):
    httpx_mock.add_response(
        url=(
            f"{constants.BASE_URL}{constants.DATA_TABLES_PATH}/rental-market/"
            "urban-rental-market-survey-data-vacancy-rates"
        ),
        text=_DETAIL_HTML,
    )
    httpx_mock.add_response(
        url=(
            f"{constants.GET_FILE_DETAILS_URL}?cityId=%7B9EE6E91C-4719-412C-909E-A4B27F3FB16E%7D"
            "&edition=%7B43CC6A09-EF7F-40D4-9CBB-3C3B1C6FBB41%7D"
            "&dataSource=%2Fsitecore%2Fcontent%2FCMHC%2FSites%2FMain%2FHome%2Fprofessionals"
            "%2Fhousing-markets-data-and-research%2Fhousing-data%2Fdata-tables%2Frental-market"
            "%2Furban-rental-market-survey-data-vacancy-rates"
            "&contextLanguage=en"
        ),
        json=_GET_FILE_DETAILS_JSON,
    )
    result = await client.get_download_url(
        "rental-market", "urban-rental-market-survey-data-vacancy-rates"
    )
    assert result.geography_id == "{9EE6E91C-4719-412C-909E-A4B27F3FB16E}"
    assert result.edition_id == "{43CC6A09-EF7F-40D4-9CBB-3C3B1C6FBB41}"
    assert result.document_url.endswith("-2022-en.xlsx?rev=c42a7e1c")
    assert result.author == "CMHC"
    # FileName is empty upstream; it comes from the URL instead.
    assert result.file_name == "urban-rental-market-survey-data-vacancy-rates-2022-en.xlsx"


async def test_get_download_url_rejects_unknown_edition_id(httpx_mock):
    httpx_mock.add_response(
        url=(
            f"{constants.BASE_URL}{constants.DATA_TABLES_PATH}/rental-market/"
            "urban-rental-market-survey-data-vacancy-rates"
        ),
        text=_DETAIL_HTML,
    )
    with pytest.raises(InvalidInput, match="edition_id"):
        await client.get_download_url(
            "rental-market",
            "urban-rental-market-survey-data-vacancy-rates",
            edition_id="{NOT-A-REAL-EDITION}",
        )


async def test_get_download_url_raises_not_found_on_empty_response(httpx_mock):
    """Confirmed live: GetFileDetails returns a bare JSON empty string
    ("") rather than an object when it has nothing to resolve."""
    httpx_mock.add_response(
        url=(
            f"{constants.BASE_URL}{constants.DATA_TABLES_PATH}/rental-market/"
            "urban-rental-market-survey-data-vacancy-rates"
        ),
        text=_DETAIL_HTML,
    )
    httpx_mock.add_response(
        url=(
            f"{constants.GET_FILE_DETAILS_URL}?cityId=%7B9EE6E91C-4719-412C-909E-A4B27F3FB16E%7D"
            "&edition=%7BC624D5A4-62BC-4724-BBC7-D86E975CDEA2%7D"
            "&dataSource=%2Fsitecore%2Fcontent%2FCMHC%2FSites%2FMain%2FHome%2Fprofessionals"
            "%2Fhousing-markets-data-and-research%2Fhousing-data%2Fdata-tables%2Frental-market"
            "%2Furban-rental-market-survey-data-vacancy-rates"
            "&contextLanguage=en"
        ),
        json="",
    )
    with pytest.raises(NotFound):
        await client.get_download_url(
            "rental-market",
            "urban-rental-market-survey-data-vacancy-rates",
            edition_id="{C624D5A4-62BC-4724-BBC7-D86E975CDEA2}",
        )


# The single-file report template, trimmed from the live page
# household-characteristics/home-equity-net-worth-tenure-canada-provinces
# (2026-10-03): no #DataSource, no selects, a hidden #document-id.
_REPORT_PATH = (
    f"{constants.DATA_TABLES_PATH}/household-characteristics/"
    "home-equity-net-worth-tenure-canada-provinces"
)
_REPORT_HTML = """
<html><head>
<link rel='alternate' hreflang='en' href='https://www.cmhc-schl.gc.ca/professionals/x' />
<link rel='alternate' hreflang='fr' href='https://www.cmhc-schl.gc.ca/professionnels/avoir-foncier' />
</head><body>
<h1 id="publicationname" class="font-bold">Home Equity and Net Worth by Tenure: Canada and  Provinces</h1>
<input id="document-id" name="document-id" type="hidden" value="2850a1fa-f31c-4d27-a6fd-75de56e2cecb" />
<div class="pdf-landing"><div>
<p>Home equity and net worth data for all homeowners, renters and for all households.</p>
<dl><dt>Author:</dt><dd>CMHC</dd><dt>Document Type:</dt><dd>Excel</dd>
<dt>Date Published:</dt><dd>March 31, 2018</dd></dl>
<div class="button-panel"><a href="#" id="report-download"
 onclick="dl_Downloads('March 31, 2018', this);">Download</a></div>
</div></div>
</body></html>
"""
_REPORT_FILE = (
    "https://assets.cmhc-schl.gc.ca/sf/project/cmhc/pubsandreports/excel/"
    "table_23_homeequity_net_worth_canada_provinces_en_w.xls?rev=840c74ea"
)


_HC_BASE = f"{constants.DATA_TABLES_PATH}/household-characteristics"
_HC_LISTING = f"""<ul>
<li><a href="{_HC_BASE}/home-equity-net-worth-tenure-canada-provinces">Home Equity and Net Worth</a></li>
<li><a href="{_HC_BASE}/household-count-size">Household Count and Size</a></li>
<li><a href="{_HC_BASE}/no-french-twin">English Only Table</a></li>
</ul>"""


async def test_malformed_sitemap_raises_upstream_error(httpx_mock):
    httpx_mock.add_response(url=f"{constants.BASE_URL}{_HC_BASE}", text=_HC_LISTING)
    httpx_mock.add_response(url=constants.SITEMAP_URL, text="<urlset><url>")
    with pytest.raises(UpstreamError, match="is not valid XML"):
        await client.list_tables("household-characteristics", lang="fr")
    # Failures are not cached, so the French wording needs its own response.
    httpx_mock.add_response(url=constants.SITEMAP_URL, text="not xml")
    token = set_call_lang("fr")
    try:
        with pytest.raises(UpstreamError, match="n'est pas un XML valide"):
            await client.list_tables("household-characteristics", lang="fr")
    finally:
        reset_call_lang(token)


# ---- Answers that are not an answer (review fixes, 2026-11) -------------------------


@pytest.mark.parametrize(
    "body",
    [b"null", b'{"message": "Service unavailable"}', b"[]"],
    ids=["null", "object", "list"],
)
async def test_report_file_answer_that_is_not_a_string_is_not_cached(httpx_mock, body):
    """GetReportFileUrl answers a JSON string. Anything else was turned into "" and cached
    for 24 h, so get_download_url said "no published file" all that time."""
    httpx_mock.add_response(url=f"{constants.BASE_URL}{_REPORT_PATH}", text=_REPORT_HTML)
    file_url = (
        f"{constants.GET_REPORT_FILE_URL}?documentId=2850a1fa-f31c-4d27-a6fd-75de56e2cecb"
        "&contextLanguage=en"
    )
    httpx_mock.add_response(url=file_url, content=body)
    with pytest.raises(UpstreamError, match="not a file link"):
        await client.get_download_url(
            "household-characteristics", "home-equity-net-worth-tenure-canada-provinces"
        )
    httpx_mock.add_response(url=file_url, json=_REPORT_FILE)
    link = await client.get_download_url(
        "household-characteristics", "home-equity-net-worth-tenure-canada-provinces"
    )
    assert link.document_url == _REPORT_FILE


async def test_report_file_empty_string_still_means_no_published_file(httpx_mock):
    # The documented answer for a document with no file: a JSON string, "" (constants.py).
    httpx_mock.add_response(url=f"{constants.BASE_URL}{_REPORT_PATH}", text=_REPORT_HTML)
    httpx_mock.add_response(
        url=(
            f"{constants.GET_REPORT_FILE_URL}?documentId=2850a1fa-f31c-4d27-a6fd-75de56e2cecb"
            "&contextLanguage=en"
        ),
        json="",
    )
    with pytest.raises(NotFound, match="no published file"):
        await client.get_download_url(
            "household-characteristics", "home-equity-net-worth-tenure-canada-provinces"
        )
