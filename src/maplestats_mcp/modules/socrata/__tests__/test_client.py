from __future__ import annotations

import re
from typing import get_args

import httpx
import pytest

from maplestats_mcp.modules.socrata import client, constants
from maplestats_mcp.modules.socrata.schemas import PortalKey
from maplestats_mcp.shared.errors import NotFound, UpstreamError

_CATALOG_URL = "https://api.us.socrata.com/api/catalog/v1"
PORTAL = "ns"
DOMAIN = constants.PORTALS[PORTAL].domain

_SEARCH_RESULT = {
    "resource": {
        "id": "3nka-59nz",
        "name": "Crown Land",
        "description": "A spatial dataset of all Crown lands in Nova Scotia.",
        "lens_view_type": "tabular",
        "updatedAt": "2026-09-05T11:31:13.000Z",
        "download_count": 9011,
    },
    "classification": {
        "domain_category": "Lands, Forests and Wildlife",
        "domain_tags": ["crown land", "natural resources"],
    },
    "permalink": "https://data.novascotia.ca/d/3nka-59nz",
    "link": "https://data.novascotia.ca/Lands-Forests-and-Wildlife/Crown-Land/3nka-59nz",
}

_VIEW = {
    "id": "3nka-59nz",
    "name": "Crown Land",
    "description": "A spatial dataset of all Crown lands in Nova Scotia.",
    "category": "Lands, Forests and Wildlife",
    "attribution": None,
    "license": {
        "name": "Nova Scotia Open Government Licence",
        "termsLink": "http://novascotia.ca/opendata/licence.asp",
    },
    "tags": ["crown land", "natural resources"],
    "columns": [
        {"name": "DNR_ID", "fieldName": "dnr_id", "dataTypeName": "number", "description": ""},
    ],
    "createdAt": 1670000000,
    "rowsUpdatedAt": 1788607873,
    "publicationDate": 1673028953,
    "downloadCount": 9011,
    "viewCount": 216790,
}


async def test_search_parses_socrata_catalog_fields(httpx_mock):
    httpx_mock.add_response(
        url=(
            f"{_CATALOG_URL}?domains={DOMAIN}&search_context={DOMAIN}"
            "&only=datasets&limit=10&offset=0&q=crown"
        ),
        json={"results": [_SEARCH_RESULT], "resultSetSize": 1},
    )
    result = await client.search_datasets(PORTAL, "crown")
    assert result.total_count == 1
    assert result.datasets[0].id == "3nka-59nz"
    assert result.datasets[0].category == "Lands, Forests and Wildlife"
    assert result.datasets[0].tags == ["crown land", "natural resources"]
    assert result.datasets[0].landing_page_url.endswith("Crown-Land/3nka-59nz")


def _with_data_date(day: str) -> dict:
    resource = {**_SEARCH_RESULT["resource"], "data_updated_at": f"{day}T10:00:00.000Z"}
    return {**_SEARCH_RESULT, "resource": resource}


def _search_url(query: str) -> str:
    return (
        f"{_CATALOG_URL}?domains={DOMAIN}&search_context={DOMAIN}"
        f"&only=datasets&limit=10&offset=0&q={query}"
    )


async def test_search_says_when_every_match_holds_old_data(httpx_mock):
    # Issue #265: Edmonton's "rent" search found only 2009-2016 tables; the metadata
    # date was one migration date for all of them, the rows' date was not.
    httpx_mock.add_response(
        url=_search_url("rent"),
        json={
            "results": [_with_data_date("2016-09-02"), _with_data_date("2011-09-08")],
            "resultSetSize": 2,
        },
    )
    result = await client.search_datasets(PORTAL, "rent")
    assert result.datasets[0].data_updated_at is not None
    assert result.datasets[0].data_updated_at.year == 2016
    assert any("last updated in 2016" in c for c in result.provenance.caveats)


async def test_get_dataset_maps_view_metadata(httpx_mock):
    httpx_mock.add_response(
        url=f"https://{DOMAIN}/api/views/3nka-59nz.json",
        json=_VIEW,
    )
    result = await client.get_dataset(PORTAL, "3nka-59nz")
    assert result.license_name == "Nova Scotia Open Government Licence"
    assert result.columns[0].field_name == "dnr_id"
    assert result.rows_updated_at is not None
    assert result.rows_updated_at.year == 2026
    assert result.csv_download_url.endswith("/rows.csv?accessType=DOWNLOAD")


async def test_query_dataset_rows_passes_soql_params(httpx_mock):
    httpx_mock.add_response(
        url=(
            f"https://{DOMAIN}/resource/44ah-ugrd.json"
            "?%24select=region%2Cyear&%24where=year%3D%272023-24%27&%24limit=5&%24offset=0"
        ),
        json=[{"region": "CBRM", "year": "2023-24"}],
    )
    result = await client.query_dataset_rows(
        PORTAL, "44ah-ugrd", select="region,year", where="year='2023-24'", limit=5
    )
    assert result.returned_count == 1
    assert result.rows[0]["region"] == "CBRM"


async def test_a_later_page_with_no_order_sorts_by_the_row_id(httpx_mock):
    # SODA gives no stable order without $order, so page 2 could repeat or skip rows of page 1.
    httpx_mock.add_response(
        url=httpx.URL(
            f"https://{DOMAIN}/resource/44ah-ugrd.json",
            params={"$limit": 5, "$offset": 5, "$order": ":id"},
        ),
        json=[{"region": "CBRM"}],
    )
    result = await client.query_dataset_rows(PORTAL, "44ah-ugrd", limit=5, offset=5)
    assert result.returned_count == 1
    assert result.order is None
    limits = result.provenance.limits or ""
    # True to what is sent: only the later page is ordered, so stable paging needs `order`.
    assert "this later page is ordered by :id" in limits and "pass `order` on every page" in limits
    assert httpx_mock.get_request().url.params["$order"] == ":id"


async def test_a_first_page_and_a_caller_order_are_sent_as_given(httpx_mock):
    httpx_mock.add_response(json=[], is_reusable=True)
    await client.query_dataset_rows(PORTAL, "44ah-ugrd", limit=5)
    await client.query_dataset_rows(PORTAL, "44ah-ugrd", limit=5, offset=5, order="year DESC")
    first, second = httpx_mock.get_requests()
    assert "$order" not in first.url.params
    assert second.url.params["$order"] == "year DESC"


async def test_an_aggregate_query_keeps_no_default_order(httpx_mock):
    # An aggregate has no row id to sort by; SoQL would refuse the query.
    httpx_mock.add_response(json=[], is_reusable=True)
    await client.query_dataset_rows(
        PORTAL, "44ah-ugrd", select="region, count(*)", group="region", offset=5
    )
    await client.query_dataset_rows(PORTAL, "44ah-ugrd", select="count(*)", offset=5)
    # SoQL is likely to refuse an ORDER BY outside a DISTINCT select list.
    await client.query_dataset_rows(PORTAL, "44ah-ugrd", select="DISTINCT region", offset=5)
    await client.query_dataset_rows(PORTAL, "44ah-ugrd", select="distinct region, year", offset=5)
    assert all("$order" not in r.url.params for r in httpx_mock.get_requests())
    assert len(httpx_mock.get_requests()) == 4


async def test_a_non_list_answer_is_an_upstream_error_not_zero_rows(httpx_mock):
    httpx_mock.add_response(json={"message": "maintenance"})
    with pytest.raises(UpstreamError, match="not the list of rows"):
        await client.query_dataset_rows(PORTAL, "44ah-ugrd")
    httpx_mock.add_response(json={"message": "maintenance"})
    with pytest.raises(UpstreamError, match="aucune ligne ne peut"):
        await client.query_dataset_rows(PORTAL, "44ah-ugrd", limit=6, lang="fr")


async def test_list_categories_and_tags(httpx_mock):
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/domain_categories?domains={DOMAIN}",
        json={"results": [{"domain_category": "Health and Wellness", "count": 194}]},
    )
    categories = await client.list_categories(PORTAL)
    assert categories.categories[0].dataset_count == 194

    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/domain_tags?domains={DOMAIN}",
        json={"results": [{"domain_tag": "air quality", "count": 102}]},
    )
    tags = await client.list_tags(PORTAL)
    assert tags.tags[0].tag == "air quality"


async def test_html_404_body_is_reduced_to_its_title(httpx_mock):
    # Socrata domains answer some 404s with a whole HTML page (live 2026-10-03).
    page = "<!DOCTYPE html><html><head><title>Page not found</title></head><body>" + "x" * 5000
    httpx_mock.add_response(
        url=f"https://{DOMAIN}/api/views/zzzz-9999.json", status_code=404, text=page
    )
    with pytest.raises(NotFound) as caught:
        await client.get_dataset(PORTAL, "zzzz-9999")
    assert "Page not found" in str(caught.value) and "<" not in str(caught.value)


def test_portal_key_literal_matches_registry():
    assert set(get_args(PortalKey)) == set(constants.PORTALS)


@pytest.mark.parametrize("portal", sorted(constants.PORTALS))
async def test_every_portal_queries_its_own_domain(httpx_mock, portal):
    domain = constants.PORTALS[portal].domain
    httpx_mock.add_response(
        url=f"https://{domain}/resource/abcd-1234.json?%24limit=10&%24offset=0",
        json=[{"a": 1}],
    )
    result = await client.query_dataset_rows(portal, "abcd-1234")
    assert result.portal == portal
    assert result.provenance.source == f"socrata-{portal}"


# Live answers from data.calgary.ca (building permits, c2es-76ed), 2026-11-09.
_CALGARY = constants.PORTALS["calgary"].domain
_CALGARY_GROUPED = [
    {"permittype": "Residential Improvement Project", "n": "11390"},
    {"permittype": "Single Construction Permit", "n": "6047"},
    {"permittype": "Commercial / Multi Family Project", "n": "4375"},
    {"permittype": "Demolition", "n": "906"},
]


async def test_group_and_having_reach_socrata_as_soql_clauses(httpx_mock):
    where = "issueddate between '2025-01-01T00:00:00' and '2025-12-31T23:59:59'"
    httpx_mock.add_response(
        url=httpx.URL(
            f"https://{_CALGARY}/resource/c2es-76ed.json",
            params={
                "$limit": 50,
                "$offset": 0,
                "$select": "permittype, count(*) AS n",
                "$where": where,
                "$group": "permittype",
                "$having": "count(*) > 100",
                "$order": "n DESC",
            },
        ),
        json=_CALGARY_GROUPED,
    )
    result = await client.query_dataset_rows(
        "calgary",
        "c2es-76ed",
        select="permittype, count(*) AS n",
        where=where,
        group="permittype",
        having="count(*) > 100",
        order="n DESC",
        limit=50,
    )
    assert result.rows[0] == {"permittype": "Residential Improvement Project", "n": "11390"}
    assert result.group == "permittype" and result.having == "count(*) > 100"
    assert "$group" in (result.provenance.limits or "")


# data.bts.gov, the one United States portal (answers cut from live responses, 2026-11-29).
_BTS = constants.PORTALS["bts"].domain
_BTS_VIEW = {
    "id": "keg4-3bc2",
    "name": "Border Crossing Entry Data",
    "description": "Summary statistics for inbound crossings at the U.S.-Canada and the "
    "U.S.-Mexico border at the port level.",
    "category": "Research and Statistics",
    "attribution": "U.S. Department of Homeland Security, Customs and Border Protection",
    # No termsLink on this dataset: the licence has a name only.
    "license": {"name": "Public Domain"},
    "licenseId": "PUBLIC_DOMAIN",
    "tags": ["ports", "trucks", "canada", "mexico"],
    "columns": [
        {"name": "Port Name", "fieldName": "port_name", "dataTypeName": "text"},
        {"name": "Border", "fieldName": "border", "dataTypeName": "text"},
        {"name": "Date", "fieldName": "date", "dataTypeName": "calendar_date"},
        {"name": "Measure", "fieldName": "measure", "dataTypeName": "text"},
        {"name": "Value", "fieldName": "value", "dataTypeName": "number"},
    ],
    "rowsUpdatedAt": 1795465685,
}


def test_the_united_states_portal_says_so_in_both_languages():
    en = {p.portal: p for p in client.list_portals("en").portals}
    fr = {p.portal: p for p in client.list_portals("fr").portals}
    note_en, note_fr = en["bts"].note or "", fr["bts"].note or ""
    assert note_en.startswith("United States federal portal, not a Canadian source")
    assert note_fr.startswith("Portail fédéral des États-Unis, et non une source canadienne")
    assert "keg4-3bc2" in note_en and "keg4-3bc2" in note_fr
    # The Canadian portals carry no note, as before.
    assert en["calgary"].note is None and fr["nb"].note is None


async def test_bts_dataset_keeps_a_licence_that_has_a_name_but_no_link(httpx_mock):
    httpx_mock.add_response(url=f"https://{_BTS}/api/views/keg4-3bc2.json", json=_BTS_VIEW)
    detail = await client.get_dataset("bts", "keg4-3bc2")
    assert detail.license_name == "Public Domain"
    assert detail.license_url is None
    assert (
        detail.attribution == "U.S. Department of Homeland Security, Customs and Border Protection"
    )
    assert detail.rows_updated_at is not None and detail.rows_updated_at.year == 2026
    assert [c.field_name for c in detail.columns][:2] == ["port_name", "border"]
    assert detail.query_url == f"https://{_BTS}/resource/keg4-3bc2.json"


async def test_bts_border_filter_and_monthly_sum_reach_socrata(httpx_mock):
    where = "border='US-Canada Border' AND measure='Trucks' AND date >= '2026-08-01'"
    httpx_mock.add_response(
        url=httpx.URL(
            f"https://{_BTS}/resource/keg4-3bc2.json",
            params={
                "$limit": "12",
                "$offset": "0",
                "$select": "date, sum(value) AS crossings",
                "$where": where,
                "$group": "date",
                "$order": "date DESC",
            },
        ),
        json=[
            {"date": "2026-10-01T00:00:00.000", "crossings": "447781"},
            {"date": "2026-09-01T00:00:00.000", "crossings": "449121"},
            {"date": "2026-08-01T00:00:00.000", "crossings": "456254"},
        ],
    )
    result = await client.query_dataset_rows(
        "bts",
        "keg4-3bc2",
        select="date, sum(value) AS crossings",
        where=where,
        group="date",
        order="date DESC",
        limit=12,
    )
    assert result.rows[0] == {"date": "2026-10-01T00:00:00.000", "crossings": "447781"}
    assert result.provenance.source == "socrata-bts"


@pytest.mark.parametrize("lang", ["en", "fr"])
async def test_every_bts_result_says_it_is_a_united_states_source(httpx_mock, lang):
    # Only socrata_list_portals carried the portal's note, so a search, dataset or rows
    # result for data.bts.gov read like a Canadian one: nothing said that the border
    # counts are entries into the United States only.
    domain = constants.PORTALS["bts"].domain
    httpx_mock.add_response(
        url=re.compile(re.escape(_CATALOG_URL) + r"\?domains="),
        json={"results": [_SEARCH_RESULT], "resultSetSize": 1},
    )
    httpx_mock.add_response(url=f"https://{domain}/api/views/keg4-3bc2.json", json=_BTS_VIEW)
    httpx_mock.add_response(
        url=re.compile(re.escape(f"https://{domain}/resource/keg4-3bc2.json")),
        json=[{"date": "2026-10-01T00:00:00.000", "crossings": "447781"}],
    )
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/domain_categories?domains={domain}",
        json={"results": [{"domain_category": "Research and Statistics", "count": 12}]},
    )
    httpx_mock.add_response(
        url=f"{_CATALOG_URL}/domain_tags?domains={domain}",
        json={"results": [{"domain_tag": "ports", "count": 3}]},
    )
    results = [
        await client.search_datasets("bts", "border", lang=lang),
        await client.get_dataset("bts", "keg4-3bc2", lang=lang),
        await client.query_dataset_rows(
            "bts", "keg4-3bc2", select="date, sum(value) AS crossings", group="date", lang=lang
        ),
        await client.list_categories("bts", lang=lang),
        await client.list_tags("bts", lang=lang),
    ]
    phrases = {
        "en": ("United States source, not a Canadian one", "entries into the United States only"),
        "fr": ("Source des États-Unis, et non canadienne", "ne portent que sur les entrées"),
    }[lang]
    for result in results:
        caveats = " ".join(result.provenance.caveats)
        assert all(phrase in caveats for phrase in phrases), type(result).__name__


@pytest.mark.parametrize("select", ["sum(value), count(*)", "(sum(value)), 1*count(*)"])
async def test_aggregates_alone_are_sent_without_a_group(httpx_mock, select):
    # Legitimate: a grand total. Live on data.bts.gov: [{"sum_value": "11711365117",
    # "count": "277772"}].
    httpx_mock.add_response(json=[{"sum_value": "11711365117", "count": "277772"}])
    result = await client.query_dataset_rows("bts", "keg4-3bc2", select=select)
    assert result.rows == [{"sum_value": "11711365117", "count": "277772"}]
    assert httpx_mock.get_requests()[0].url.params["$select"] == select
