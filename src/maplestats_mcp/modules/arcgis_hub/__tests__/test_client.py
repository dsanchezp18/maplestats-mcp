from __future__ import annotations

import re
from typing import get_args

import pytest

from maplestats_mcp.modules.arcgis_hub import client, constants
from maplestats_mcp.modules.arcgis_hub.schemas import PortalKey
from maplestats_mcp.shared.arcgis import LayerNotQueryable
from maplestats_mcp.shared.errors import InvalidInput, NotFound, UpstreamError, UpstreamUnavailable

PORTAL = "ottawa"
_MISSING = "0123456789abcdef0123456789abcdef"
_COLLECTION_URL = "https://open.ottawa.ca/api/search/v1/collections/all"
_DATASET_URL = "https://open.ottawa.ca/api/search/v1/collections/dataset"

_SEARCH_FEATURE = {
    "id": "14cca5b087f74d2d9eadc018c261d1b3",
    "type": "Feature",
    "geometry": None,
    "properties": {
        "id": "14cca5b087f74d2d9eadc018c261d1b3",
        "title": "2025 Contracts Awarded greater than 25,000 Jan - Jun",
        "snippet": "Contracts Equal To or Greater Than $25,000 Awarded Under Delegation of Authority.",
        "type": "Feature Service",
        "tags": ["Contracts", "Ottawa"],
        "categories": [],
        "owner": "open.ouvert@ottawa.ca",
        "modified": 1788275291000,
        "numViews": 76,
    },
}

_ITEM_DETAIL_FEATURE = {
    "id": "14cca5b087f74d2d9eadc018c261d1b3_0",
    "type": "Feature",
    "geometry": None,
    "properties": {
        "id": "14cca5b087f74d2d9eadc018c261d1b3",
        "title": "2025 Contracts Awarded greater than 25,000 Jan - Jun",
        "description": "Contracts Equal To or Greater Than $25,000 Awarded Under Delegation of Authority.",
        "type": "Feature Service",
        "tags": ["Contracts", "Ottawa"],
        "categories": [],
        "owner": "open.ouvert@ottawa.ca",
        "licenseInfo": "<p><a href='https://ottawa.ca/en/city-hall/open-data'>Ottawa Open Data</a></p>",
        "created": 1788191722000,
        "modified": 1788275291000,
        "numViews": 76,
        "spatialReference": "102100",
        "url": "https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/2025_Contracts_Awarded_greater_than_25000_Jan_-_Jun/FeatureServer",
    },
}


_SUPPORTED_ALL = "Unsupported file format. Supported file formats are csv, shapefile, geojson, kml"


def _formats_probe(
    httpx_mock, item_id: str, layer: int, message: str = _SUPPORTED_ALL, portal: str = PORTAL
) -> None:
    """The download API's answer to an unknown format, which lists the ones it accepts."""
    httpx_mock.add_response(
        url=f"https://{constants.PORTALS[portal].domain}/api/download/v1/items/{item_id}/_?layers={layer}",
        status_code=400,
        json={"message": message, "error": "Bad Request", "statusCode": 400},
    )


async def test_search_parses_hub_search_fields(httpx_mock):
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items?limit=10&startindex=1&q=test",
        json={"features": [_SEARCH_FEATURE], "numberMatched": 36, "numberReturned": 1},
    )
    result = await client.search_datasets(PORTAL, "test")
    assert result.total_count == 36
    assert result.items[0].id == "14cca5b087f74d2d9eadc018c261d1b3"
    assert result.items[0].item_type == "Feature Service"
    assert result.items[0].landing_page_url.endswith("/datasets/14cca5b087f74d2d9eadc018c261d1b3")


async def test_full_ottawa_catalogue_is_the_default_and_cached_separately(httpx_mock):
    for collection, count in [(_DATASET_URL, 36), (_COLLECTION_URL, 92)]:
        httpx_mock.add_response(
            url=f"{collection}/items?limit=10&startindex=1",
            json={"features": [_SEARCH_FEATURE], "numberMatched": count},
        )
    catalogue = await client.search_datasets(PORTAL)
    datasets = await client.search_datasets(PORTAL, include_all=False)
    cached = await client.search_datasets(PORTAL)
    assert catalogue.total_count == cached.total_count == 92
    assert datasets.total_count == 36
    assert catalogue.provenance.url == f"{_COLLECTION_URL}/items"
    assert cached.provenance.cached


async def test_search_offset_converts_to_one_based_startindex(httpx_mock):
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items?limit=5&startindex=11&tags=Open+Data&type=Feature+Service",
        json={"features": [], "numberMatched": 0, "numberReturned": 0},
    )
    result = await client.search_datasets(
        PORTAL, tag="Open Data", item_type="Feature Service", limit=5, offset=10
    )
    assert result.returned_count == 0


async def test_get_dataset_maps_item_detail_and_download_links(httpx_mock):
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/14cca5b087f74d2d9eadc018c261d1b3",
        json=_ITEM_DETAIL_FEATURE,
    )
    # Download links carry the service's own first layer id: Cochrane's "Parks"
    # (layer 18) answers layers=0 with HTTP 404 (live 2026-09-27).
    httpx_mock.add_response(
        url=f"{_ITEM_DETAIL_FEATURE['properties']['url']}?f=json",
        json={"layers": [{"id": 18, "name": "Parks"}], "tables": []},
    )
    _formats_probe(httpx_mock, "14cca5b087f74d2d9eadc018c261d1b3", 18)
    result = await client.get_dataset(PORTAL, "14cca5b087f74d2d9eadc018c261d1b3")
    assert result.id == "14cca5b087f74d2d9eadc018c261d1b3"
    assert result.service_url is not None
    assert result.service_url.endswith(("FeatureServer", "MapServer/129"))
    assert [link.format for link in result.download_urls] == ["csv", "shapefile", "geojson", "kml"]
    assert all(link.url.endswith("?layers=18") for link in result.download_urls)
    # The detail's id carries a layer suffix ("_0" here), which the download API
    # rejects; links use the bare item id.
    assert result.download_urls[0].url.endswith(
        "/items/14cca5b087f74d2d9eadc018c261d1b3/csv?layers=18"
    )
    assert result.created_at is not None


async def test_layer_level_item_downloads_use_bare_id_and_its_layer(httpx_mock):
    # Hub ids of layer-level items end in "_<layer id>" (Cochrane "Parks",
    # 93d9602d6f7a40beae96106397ee3a83_18, live 2026-09-27); no service lookup needed.
    feature = {
        **_ITEM_DETAIL_FEATURE,
        "properties": {
            **_ITEM_DETAIL_FEATURE["properties"],
            "id": "93d9602d6f7a40beae96106397ee3a83_18",
        },
    }
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/93d9602d6f7a40beae96106397ee3a83_18", json=feature
    )
    _formats_probe(httpx_mock, "93d9602d6f7a40beae96106397ee3a83", 18)
    result = await client.get_dataset(PORTAL, "93d9602d6f7a40beae96106397ee3a83_18")
    assert result.id == "93d9602d6f7a40beae96106397ee3a83_18"
    assert result.download_urls[0].url == (
        f"https://{constants.PORTALS[PORTAL].domain}/api/download/v1/items/"
        "93d9602d6f7a40beae96106397ee3a83/csv?layers=18"
    )


async def test_kamloops_photo_grid_does_not_publish_dead_exports(httpx_mock):
    """Live 2026-11-16: all four generated exports for layer 33 returned 404."""
    portal = "kamloops"
    item_id = "7fc821f079f0412d8be217bce854ecc2"
    base = f"https://{constants.PORTALS[portal].domain}/api/search/v1/collections/dataset"
    feature = {
        "id": f"{item_id}_33",
        "type": "Feature",
        "geometry": None,
        "properties": {
            "id": f"{item_id}_33",
            "title": "Photo Grid",
            "type": "Feature Layer",
            "url": "https://maps.kamloops.ca/arcgis/rest/services/"
            "OpenData/OpenDataAdminCad/MapServer/33",
        },
    }
    httpx_mock.add_response(url=f"{base}/items/{item_id}", json=feature)
    detail = await client.get_dataset(portal, item_id)
    assert detail.download_urls == []
    assert "HTTP 404" in (detail.provenance.limits or "")
    assert detail.service_url is not None and detail.service_url.endswith("/33")


async def test_query_feature_layer_returns_attributes(httpx_mock):
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/14cca5b087f74d2d9eadc018c261d1b3",
        json=_ITEM_DETAIL_FEATURE,
    )
    service_url = "https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/2025_Contracts_Awarded_greater_than_25000_Jan_-_Jun/FeatureServer"
    httpx_mock.add_response(url=f"{service_url}?f=json", json={"layers": [{"id": 0}], "tables": []})
    httpx_mock.add_response(
        url=(
            f"{service_url}/0/query?where=1%3D1&outFields=%2A&f=json"
            "&resultRecordCount=10&resultOffset=0&returnGeometry=false"
        ),
        json={
            "features": [{"attributes": {"ObjectId": 1}}],
            "exceededTransferLimit": False,
        },
    )
    result = await client.query_feature_layer(PORTAL, "14cca5b087f74d2d9eadc018c261d1b3")
    assert result.returned_count == 1
    assert result.rows[0]["ObjectId"] == 1
    assert result.exceeded_transfer_limit is False


async def _query_page(httpx_mock, *, rows: int, limit: int, offset: int, exceeded: bool, lang="en"):
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/14cca5b087f74d2d9eadc018c261d1b3",
        json=_ITEM_DETAIL_FEATURE,
    )
    service_url = "https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/2025_Contracts_Awarded_greater_than_25000_Jan_-_Jun/FeatureServer"
    httpx_mock.add_response(url=f"{service_url}?f=json", json={"layers": [{"id": 0}], "tables": []})
    httpx_mock.add_response(
        url=(
            f"{service_url}/0/query?where=1%3D1&outFields=%2A&f=json"
            f"&resultRecordCount={limit}&resultOffset={offset}&returnGeometry=false"
        ),
        json={
            "features": [{"attributes": {"ObjectId": i}} for i in range(rows)],
            "exceededTransferLimit": exceeded,
        },
    )
    return await client.query_feature_layer(
        PORTAL, "14cca5b087f74d2d9eadc018c261d1b3", limit=limit, offset=offset, lang=lang
    )


async def test_full_page_with_the_flag_says_more_rows_remain_not_the_transfer_limit(httpx_mock):
    # ArcGIS sets exceededTransferLimit whenever more rows exist past a page that
    # resultRecordCount cut, so a page of exactly `limit` rows carries it too. That is
    # "more rows remain", not the layer's own cap, and the next offset is the useful part.
    result = await _query_page(httpx_mock, rows=2, limit=2, offset=4, exceeded=True)
    limits = result.provenance.limits or ""
    assert "more rows remain" in limits and "offset=6" in limits
    assert "transfer limit" not in limits
    assert result.exceeded_transfer_limit is True


async def test_short_page_with_the_flag_names_the_layers_transfer_limit(httpx_mock):
    result = await _query_page(httpx_mock, rows=1, limit=2, offset=4, exceeded=True)
    limits = result.provenance.limits or ""
    assert "transfer limit" in limits and "offset=5" in limits
    assert "more rows remain" not in limits


async def test_page_without_the_flag_has_no_more_rows_note(httpx_mock):
    result = await _query_page(httpx_mock, rows=2, limit=2, offset=0, exceeded=False)
    limits = result.provenance.limits or ""
    assert "more rows remain" not in limits and "transfer limit" not in limits


async def test_more_rows_note_in_french(httpx_mock):
    full = await _query_page(httpx_mock, rows=2, limit=2, offset=4, exceeded=True, lang="fr")
    assert "il reste des lignes" in (full.provenance.limits or "")
    assert "offset=6" in (full.provenance.limits or "")


async def test_query_feature_layer_without_service_url_raises_invalid_input(httpx_mock):
    csv_item = {
        "id": "abc1230000000000000000000000abcd_0",
        "type": "Feature",
        "geometry": None,
        "properties": {
            "id": "abc1230000000000000000000000abcd",
            "title": "A plain CSV dataset",
            "type": "CSV",
            "tags": [],
            "categories": [],
        },
    }
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/abc1230000000000000000000000abcd", json=csv_item
    )
    with pytest.raises(InvalidInput, match="no queryable"):
        await client.query_feature_layer(PORTAL, "abc1230000000000000000000000abcd")


@pytest.mark.parametrize(("lang", "words"), [("en", "web page or an app"), ("fr", "page web")])
async def test_querying_an_app_names_its_page(httpx_mock, lang, words):
    # Red Deer and Fredericton list web maps first (live 2026-12-23); the old message
    # sent callers to download links that an app does not have.
    item_id = "e9e6f231c0da4f2f876199bf0c3d9963"
    page = "https://example.com/apps/viewer"
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/{item_id}",
        json={
            "id": item_id,
            "type": "Feature",
            "geometry": None,
            "properties": {"id": item_id, "type": "Web Mapping Application", "url": page},
        },
    )
    with pytest.raises(InvalidInput, match=words) as caught:
        await client.query_feature_layer(PORTAL, item_id, lang=lang)
    assert page in str(caught.value) and "download_urls" not in str(caught.value)


async def test_feature_service_embedded_error_becomes_invalid_input(httpx_mock):
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/14cca5b087f74d2d9eadc018c261d1b3",
        json=_ITEM_DETAIL_FEATURE,
    )
    service_url = "https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/2025_Contracts_Awarded_greater_than_25000_Jan_-_Jun/FeatureServer"
    httpx_mock.add_response(url=f"{service_url}?f=json", json={"layers": [{"id": 0}], "tables": []})
    httpx_mock.add_response(
        url=(
            f"{service_url}/0/query?where=garbage%3D%3D&outFields=%2A&f=json"
            "&resultRecordCount=10&resultOffset=0&returnGeometry=false"
        ),
        json={"error": {"code": 400, "message": "Invalid query.", "details": ["bad where"]}},
    )
    with pytest.raises(InvalidInput):
        await client.query_feature_layer(
            PORTAL, "14cca5b087f74d2d9eadc018c261d1b3", where="garbage=="
        )


async def test_token_required_service_is_not_queryable(httpx_mock):
    # Hub lists some secured layers publicly; their service root answers an
    # embedded 499 (Red Deer, live 2026-09-26).
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/14cca5b087f74d2d9eadc018c261d1b3",
        json=_ITEM_DETAIL_FEATURE,
    )
    service_url = "https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/2025_Contracts_Awarded_greater_than_25000_Jan_-_Jun/FeatureServer"
    # A failed read is never cached.
    httpx_mock.add_response(
        url=f"{service_url}?f=json",
        json={"error": {"code": 499, "message": "Token Required", "details": []}},
        is_reusable=True,
    )
    with pytest.raises(LayerNotQueryable, match="needs an ArcGIS login"):
        await client.query_feature_layer(PORTAL, "14cca5b087f74d2d9eadc018c261d1b3")


async def test_submit_only_layer_is_not_queryable_not_invalid_input(httpx_mock):
    # A Survey123 form layer (capabilities "Create,Editing") answers any query
    # with this 400 (Red Deer, live 2026-09-26): the request was fine.
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/14cca5b087f74d2d9eadc018c261d1b3",
        json=_ITEM_DETAIL_FEATURE,
    )
    service_url = "https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/2025_Contracts_Awarded_greater_than_25000_Jan_-_Jun/FeatureServer"
    httpx_mock.add_response(url=f"{service_url}?f=json", json={"layers": [{"id": 0}], "tables": []})
    httpx_mock.add_response(
        url=(
            f"{service_url}/0/query?where=1%3D1&outFields=%2A&f=json"
            "&resultRecordCount=10&resultOffset=0&returnGeometry=false"
        ),
        json={
            "error": {"code": 400, "message": "", "details": ["This operation is not supported."]}
        },
    )
    with pytest.raises(LayerNotQueryable, match="does not allow queries"):
        await client.query_feature_layer(PORTAL, "14cca5b087f74d2d9eadc018c261d1b3")


async def test_default_layer_index_falls_back_to_table_id(httpx_mock):
    """A hosted table (no geometry) can sit at a non-zero id.

    Confirmed live against a Prince Edward Island item whose service
    reports an empty `layers` list and its one queryable table at id
    2 -- `layer_index=None` must resolve to that id, not assume 0.
    """
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/14cca5b087f74d2d9eadc018c261d1b3",
        json=_ITEM_DETAIL_FEATURE,
    )
    service_url = "https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/2025_Contracts_Awarded_greater_than_25000_Jan_-_Jun/FeatureServer"
    httpx_mock.add_response(
        url=f"{service_url}?f=json",
        json={"layers": [], "tables": [{"id": 2, "name": "Some_Table"}]},
    )
    httpx_mock.add_response(
        url=(
            f"{service_url}/2/query?where=1%3D1&outFields=%2A&f=json"
            "&resultRecordCount=10&resultOffset=0&returnGeometry=false"
        ),
        json={"features": [{"attributes": {"ObjectId": 1}}], "exceededTransferLimit": False},
    )
    result = await client.query_feature_layer(PORTAL, "14cca5b087f74d2d9eadc018c261d1b3")
    assert result.layer_index == 2


async def test_invalid_input_and_not_found_are_typed(httpx_mock):
    with pytest.raises(InvalidInput):
        await client.search_datasets(PORTAL, "x", limit=0)
    with pytest.raises(InvalidInput):
        await client.get_dataset(PORTAL, " ")
    with pytest.raises(InvalidInput):
        await client.query_feature_layer(PORTAL, _MISSING, limit=0)

    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/{_MISSING}",
        status_code=404,
        json={
            "message": "Cannot find item with recordId unknown in collection Data",
            "error": "Not Found",
            "statusCode": 404,
        },
    )
    with pytest.raises(NotFound):
        await client.get_dataset(PORTAL, _MISSING)


async def test_detail_of_an_app_is_read_from_the_whole_catalogue(httpx_mock):
    """An app found by a whole-catalogue search answers 404 in the "dataset" collection."""
    collections = f"https://{constants.PORTALS['sk'].domain}/api/search/v1/collections"
    whole = f"{collections}/all/items/{_MISSING}"
    httpx_mock.add_response(url=f"{collections}/dataset/items/{_MISSING}", status_code=404)
    httpx_mock.add_response(
        url=whole, json=_detail(_MISSING, "Dashboard", "https://example.com/dashboard")
    )
    detail = await client.get_dataset("sk", _MISSING)
    assert detail.item_type == "Dashboard"
    assert detail.provenance.url == whole


async def test_an_item_in_neither_collection_is_not_found(httpx_mock):
    collections = f"https://{constants.PORTALS['sk'].domain}/api/search/v1/collections"
    for name in ("dataset", "all"):
        httpx_mock.add_response(url=f"{collections}/{name}/items/{_MISSING}", status_code=404)
    with pytest.raises(NotFound):
        await client.get_dataset("sk", _MISSING)


async def test_over_limit_search_raises_invalid_input_with_list_message(httpx_mock):
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items?limit=100&startindex=1",
        status_code=400,
        json={
            "message": ["searchOptions.limit must not be greater than 20000"],
            "error": "Bad Request",
            "statusCode": 400,
        },
    )
    with pytest.raises(InvalidInput):
        await client.search_datasets(PORTAL, limit=100)


async def test_upstream_5xx_becomes_upstream_error(httpx_mock):
    # 500 is retried up to 3 attempts by shared/http.py before this client
    # sees the final failure, so the mock needs a response for each attempt.
    for _ in range(3):
        httpx_mock.add_response(
            url=f"{_COLLECTION_URL}/items/{_MISSING}",
            status_code=500,
            json={"message": "internal error", "error": "Internal Server Error", "statusCode": 500},
        )
    with pytest.raises(UpstreamError):
        await client.get_dataset(PORTAL, _MISSING)


def test_portal_key_literal_matches_registry():
    assert set(get_args(PortalKey)) == set(constants.PORTALS)
    assert len(get_args(PortalKey)) == len(constants.PORTALS)
    # The Saskatchewan GeoHub portal was removed on 2026-10-03 and added back on
    # 2026-11-03; the City and the Region of Waterloo stay two portals.
    assert "sk" in constants.PORTALS
    assert constants.PORTALS["waterloo"].domain != constants.PORTALS["waterloo_region"].domain


async def test_unknown_portal_raises_invalid_input():
    with pytest.raises(InvalidInput):
        await client.search_datasets("atlantis")


def test_list_portals_localizes_names():
    en = client.list_portals("en")
    fr = client.list_portals("fr")
    assert len(en.portals) == len(constants.PORTALS)
    ottawa_fr = next(p for p in fr.portals if p.portal == "ottawa")
    assert ottawa_fr.name == "Données ouvertes de la Ville d'Ottawa"


@pytest.mark.parametrize("portal", sorted(constants.PORTALS))
async def test_every_portal_searches_its_own_domain(httpx_mock, portal):
    info = constants.PORTALS[portal]
    domain = info.domain
    # The default search covers the whole catalogue: the "all" collection, no type filter.
    collection = "all"
    type_filter = ""
    httpx_mock.add_response(
        url=(
            f"https://{domain}/api/search/v1/collections/{collection}/items"
            f"?limit=10&startindex=1{type_filter}"
        ),
        json={"features": [_SEARCH_FEATURE], "numberMatched": 1},
    )
    result = await client.search_datasets(portal)
    assert result.portal == portal
    assert result.provenance.source == constants.rate_limit_source(portal)
    assert result.items[0].landing_page_url.startswith(f"https://{domain}/datasets/")


async def test_default_layer_index_uses_service_urls_own_trailing_layer_id(httpx_mock):
    """Durham's catalogue items point at one specific layer of one large,
    200+-layer shared MapServer (Durham_OpenData) rather than at a
    single-purpose service. Confirmed live 2026-09-19: the item's
    `properties.url` already ends in `/129`, and layer 0 of that same
    service is an unrelated dataset. No `?f=json` mock is registered on
    purpose: if `default_layer_index` ever regresses to listing the root
    again, this test fails on an unmatched request instead of silently
    querying the wrong layer.
    """
    domain = constants.PORTALS["durham"].domain
    layer_url = (
        "https://maps.durham.ca/arcgis/rest/services/Open_Data/Durham_OpenData/MapServer/129"
    )
    item = {
        "id": "f56de642442e4b41985557b54254a70c_129",
        "type": "Feature",
        "geometry": None,
        "properties": {
            "id": "f56de642442e4b41985557b54254a70c",
            "title": "Forcemain",
            "type": "Feature Service",
            "url": layer_url,
        },
    }
    httpx_mock.add_response(
        url=f"https://{domain}/api/search/v1/collections/dataset/items/f56de642442e4b41985557b54254a70c",
        json=item,
    )
    base = layer_url.rsplit("/", 1)[0]
    httpx_mock.add_response(
        url=(
            f"{base}/129/query?where=1%3D1&outFields=%2A&f=json"
            "&resultRecordCount=10&resultOffset=0&returnGeometry=false"
        ),
        json={
            "features": [{"attributes": {"ObjectId": 1, "AssetType": "Forcemain"}}],
            "exceededTransferLimit": False,
        },
    )
    result = await client.query_feature_layer("durham", "f56de642442e4b41985557b54254a70c")
    assert result.layer_index == 129
    assert result.rows[0]["AssetType"] == "Forcemain"


async def test_portal_without_working_downloads_gives_no_links(httpx_mock):
    # Red Deer's download API answers HTTP 500 "domain record not found" for
    # every item (live 2026-09-27); no service lookup is made for it either.
    domain = constants.PORTALS["red_deer"].domain
    httpx_mock.add_response(
        url=f"https://{domain}/api/search/v1/collections/dataset/items/14cca5b087f74d2d9eadc018c261d1b3",
        json=_ITEM_DETAIL_FEATURE,
    )
    result = await client.get_dataset("red_deer", "14cca5b087f74d2d9eadc018c261d1b3")
    assert result.download_urls == [] and result.service_url is not None
    assert "answers an error for every item" in (result.provenance.limits or "")


def _detail(item_id: str, item_type: str, url: str | None) -> dict:
    props = {"id": item_id, "title": "An item", "type": item_type, "tags": [], "categories": []}
    if url:
        props["url"] = url
    return {"id": item_id, "type": "Feature", "geometry": None, "properties": props}


async def test_file_item_gets_one_stored_file_link(httpx_mock):
    # Manitoba's File Geodatabase items answer the download API with HTTP 500;
    # the item's /data resource redirects to the file (live 2026-10-03).
    item_id = "0f7bc05a7c694714aca4abf79a15efa8"
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/{item_id}", json=_detail(item_id, "File Geodatabase", None)
    )
    result = await client.get_dataset(PORTAL, item_id)
    assert [(link.format, link.url) for link in result.download_urls] == [
        ("filegdb", f"https://www.arcgis.com/sharing/rest/content/items/{item_id}/data")
    ]


async def test_csv_collection_item_link_is_a_zip(httpx_mock):
    item_id = "f6b1b5c8b68845b8afefdd1110c6d906"
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/{item_id}", json=_detail(item_id, "CSV Collection", None)
    )
    result = await client.get_dataset(PORTAL, item_id)
    assert [link.format for link in result.download_urls] == ["zip"]


async def test_image_service_has_no_links_and_no_layer_lookup(httpx_mock):
    # Burnaby's orthophoto ImageServer took about 90 s and then failed the layer
    # lookup (live 2026-10-03); no request beyond the item detail is made.
    item_id = "005809859fd349e3868b79ddf9a15544"
    url = "https://webmap.burnaby.ca/arcgis/rest/services/OpenData/Burnaby_SID_2016/ImageServer"
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/{item_id}",
        json=_detail(item_id, "Image Service", url),
        is_reusable=True,
    )
    result = await client.get_dataset(PORTAL, item_id)
    assert result.download_urls == [] and result.service_url == url
    with pytest.raises(InvalidInput, match="Image Service"):
        await client.query_feature_layer(PORTAL, item_id)


async def test_links_follow_the_formats_the_download_api_lists(httpx_mock):
    # Surrey's plan layers export only filegdb, geojson and kml; their csv and
    # shapefile links answered HTTP 400 (live 2026-10-03).
    item_id = "d440a761c86c4cb98e6597e8e107915c"
    url = "https://services5.arcgis.com/YRpe0VKTJytZSSIB/arcgis/rest/services/Plan/FeatureServer/0"
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/{item_id}", json=_detail(item_id, "Feature Layer", url)
    )
    _formats_probe(
        httpx_mock,
        item_id,
        0,
        "Unsupported file format. Supported file formats are filegdb, geojson, kml",
    )
    result = await client.get_dataset(PORTAL, item_id)
    assert [link.format for link in result.download_urls] == ["geojson", "kml", "filegdb"]


async def test_broken_download_api_gives_no_links(httpx_mock):
    item_id = "d440a761c86c4cb98e6597e8e107915c"
    url = "https://services5.arcgis.com/YRpe0VKTJytZSSIB/arcgis/rest/services/Plan/FeatureServer/0"
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/{item_id}", json=_detail(item_id, "Feature Layer", url)
    )
    for _ in range(3):
        httpx_mock.add_response(
            url=f"https://{constants.PORTALS[PORTAL].domain}/api/download/v1/items/{item_id}/_?layers=0",
            status_code=500,
            json={"message": "domain record not found"},
        )
    result = await client.get_dataset(PORTAL, item_id)
    assert result.download_urls == []
    # Said, not left to read as an item with no downloads.
    assert "(download API)" in (result.provenance.limits or "")


async def test_failed_layer_lookup_still_returns_the_detail(httpx_mock):
    # Orangeville's cc70cff5... points at a service that answers an embedded
    # 400 "Invalid URL" (live 2026-10-03); the metadata must still come back.
    item_id = "cc70cff5589147c5b3c6b8f31c15bddb"
    url = "https://services3.arcgis.com/pCmV4YWmyIH9CmGq/arcgis/rest/services/Facility_Site_Point/FeatureServer"
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/{item_id}", json=_detail(item_id, "Feature Service", url)
    )
    httpx_mock.add_response(
        url=f"{url}?f=json",
        json={"error": {"code": 400, "message": "Invalid URL", "details": ["Invalid URL"]}},
    )
    result = await client.get_dataset(PORTAL, item_id)
    assert result.title == "An item" and result.download_urls == []
    assert "(layer list)" in (result.provenance.limits or "")


@pytest.mark.parametrize("bad", ["../../../collections", "x?f=html", "abc", "ABCDEF" * 6])
async def test_item_ids_that_are_not_hub_ids_are_rejected(bad):
    with pytest.raises(InvalidInput, match="32 hex digits"):
        await client.get_dataset(PORTAL, bad)
    with pytest.raises(InvalidInput, match="32 hex digits"):
        await client.query_feature_layer(PORTAL, bad)


async def test_negative_layer_index_is_rejected():
    with pytest.raises(InvalidInput, match="layer_index"):
        await client.query_feature_layer(PORTAL, _MISSING, layer_index=-1)


async def test_search_past_the_ten_thousand_window_is_rejected():
    # Upstream answers HTTP 500 "Result window is too large" (live 2026-10-03).
    with pytest.raises(InvalidInput, match="10000"):
        await client.search_datasets(PORTAL, offset=9_995, limit=10)


async def test_network_failure_names_the_exception(httpx_mock):
    import httpx

    for _ in range(3):
        httpx_mock.add_exception(httpx.ConnectError("connection reset by peer"))
    with pytest.raises(UpstreamUnavailable, match="ConnectError"):
        await client.search_datasets(PORTAL)


async def test_non_json_answer_is_an_upstream_error(httpx_mock):
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items?limit=10&startindex=1",
        text="<html><title>Maintenance</title></html>",
    )
    with pytest.raises(UpstreamError, match="did not return JSON"):
        await client.search_datasets(PORTAL)


async def test_cloudflare_challenge_on_download_api_still_returns_the_detail(httpx_mock):
    # The links are optional: a bot challenge on the download API (raised as a
    # CloudflareChallenge, which is not an httpx error) must not fail get_dataset.
    item_id = "d440a761c86c4cb98e6597e8e107915c"
    url = "https://services5.arcgis.com/YRpe0VKTJytZSSIB/arcgis/rest/services/Plan/FeatureServer/0"
    httpx_mock.add_response(
        url=f"{_COLLECTION_URL}/items/{item_id}", json=_detail(item_id, "Feature Layer", url)
    )
    httpx_mock.add_response(
        url=f"https://{constants.PORTALS[PORTAL].domain}/api/download/v1/items/{item_id}/_?layers=0",
        status_code=403,
        headers={"cf-mitigated": "challenge"},
        text="<html>Just a moment...</html>",
    )
    result = await client.get_dataset(PORTAL, item_id)
    assert result.title == "An item"
    assert result.download_urls == []
    assert result.service_url == url


# Prince Edward County, Ontario (open-data-pec.hub.arcgis.com), live 2026-11-29: the site
# has no "dataset" collection (HTTP 404 'Collection with id "dataset" not found'), and its
# "all" collection lists 5 Feature Services beside 2 Hub Pages and 1 PDF.
_PEC = "prince_edward_county"
_PEC_ITEMS = f"https://{constants.PORTALS[_PEC].domain}/api/search/v1/collections/all/items"
_PEC_WARDS = {
    "id": "890edf50c1ff4d0c8d641e085ed033ee",
    "type": "Feature",
    "geometry": None,
    "properties": {
        "id": "890edf50c1ff4d0c8d641e085ed033ee",
        "title": "Current Voting Ward Boundaries",
        "type": "Feature Service",
        "tags": ["Prince Edward County"],
        "owner": "gispublisher_PEC",
        "modified": 1793134378000,
        "licenseInfo": (
            "<p><i><strong>Use of this dataset is subject to the Open Government Licence – "
            "The Corporation of the County of Prince Edward, Version 1.0.</strong></i></p>"
        ),
    },
}
_PEC_LICENCE_PDF = {
    "id": "e3c463f8beaf4e9fa8edae6ecb7e98b0",
    "type": "Feature",
    "geometry": None,
    "properties": {
        "id": "e3c463f8beaf4e9fa8edae6ecb7e98b0",
        "title": "Open Data License",
        "type": "PDF",
        "owner": "gispublisher_PEC",
        "url": None,
    },
}


async def test_prince_edward_county_searches_the_all_collection_for_layers(httpx_mock):
    httpx_mock.add_response(
        url=f"{_PEC_ITEMS}?limit=10&startindex=1",
        json={"features": [_PEC_WARDS], "numberMatched": 5},
    )
    result = await client.search_datasets(_PEC)
    assert result.total_count == 5
    assert result.items[0].title == "Current Voting Ward Boundaries"
    assert result.provenance.source == "arcgis-prince-edward-county"
    assert result.provenance.url == _PEC_ITEMS


async def test_prince_edward_county_other_item_types_stay_reachable(httpx_mock):
    # A type filter must still reach the licence PDF from a caller who asks for it.
    httpx_mock.add_response(
        url=f"{_PEC_ITEMS}?limit=10&startindex=1&type=PDF",
        json={"features": [_PEC_LICENCE_PDF], "numberMatched": 1},
    )
    result = await client.search_datasets(_PEC, item_type="PDF")
    assert [item.item_type for item in result.items] == ["PDF"]


def test_prince_edward_county_is_not_prince_edward_island():
    en = {p.portal: p for p in client.list_portals("en").portals}
    fr = {p.portal: p for p in client.list_portals("fr").portals}
    assert constants.PORTALS[_PEC].domain != constants.PORTALS["pe"].domain
    note_en, note_fr = en[_PEC].note or "", fr[_PEC].note or ""
    assert "not the province of Prince Edward Island" in note_en
    assert "Île-du-Prince-Édouard" in note_fr
    licence_page = "https://open-data-pec.hub.arcgis.com/pages/open-data-license"
    assert licence_page in note_en and licence_page in note_fr


def test_every_portal_note_has_a_french_text():
    noted = {key for key, info in constants.PORTALS.items() if info.note}
    assert noted <= set(constants.NOTES_FR), noted - set(constants.NOTES_FR)


async def test_coquitlam_searches_the_all_collection(httpx_mock):
    # data.coquitlam.ca dropped its "dataset" collection (404, checked 2026-11-30); a
    # search there failed with NotFound until the portal was moved to "all".
    items = "https://data.coquitlam.ca/api/search/v1/collections/all/items"
    httpx_mock.add_response(
        url=f"{items}?limit=10&startindex=1",
        json={"features": [], "numberMatched": 0},
    )
    result = await client.search_datasets("coquitlam")
    assert result.provenance.url == items


# --- Newfoundland and Labrador (payloads trimmed from the live answers of 2026-12-23) ---

_NL_ITEMS = "https://geohub-gnl.hub.arcgis.com/api/search/v1/collections/all/items"
_NL_SERVICES = "https://services8.arcgis.com/aCyQID5qQcyrJMm2/arcgis/rest/services"
_NL_WILDFIRE = "a49c85097a604b99b5766e1fd7f8919d"
_NL_PROTECTED = "00334d53ecf04512b9c901f311a03dcd"
_NL_ECOREGIONS = "12239edf583e46feb52f83bc6ae48c64"
_NL_LICENCE_HTML = (
    "This dataset is licensed under the Newfoundland and Labrador <a "
    "href='https://opendata.gov.nl.ca/public/opendata/page/?page-id=licence'>"
    "Open Government Licence</a>."
)


async def test_nl_items_carry_their_own_licence_or_none(httpx_mock):
    for item_id, service, licence in (
        (_NL_WILDFIRE, "FFA_Wildfire", _NL_LICENCE_HTML),
        (_NL_ECOREGIONS, "EcoRegions", ""),
    ):
        url = f"{_NL_SERVICES}/{service}/FeatureServer"
        payload = _detail(item_id, "Feature Service", url)
        payload["properties"]["licenseInfo"] = licence
        httpx_mock.add_response(url=f"{_NL_ITEMS}/{item_id}", json=payload)
        httpx_mock.add_response(url=f"{url}?f=json", json={"layers": [{"id": 1}], "tables": []})
        _formats_probe(httpx_mock, item_id, 1, portal="nl_geohub")
    licensed = await client.get_dataset("nl_geohub", _NL_WILDFIRE)
    unlicensed = await client.get_dataset("nl_geohub", _NL_ECOREGIONS)
    assert "page-id=licence" in (licensed.license_info or "")
    assert unlicensed.license_info is None
    # Neither answer calls the platform's data open: the licence is each item's own.
    for detail in (licensed, unlicensed):
        assert "differ by dataset" in (detail.provenance.licence or "")
        assert detail.provenance.commercial_use == "varies"


@pytest.mark.parametrize("portal", ["nl_geohub", "nl_water"])
async def test_nl_search_can_still_be_narrowed_to_datasets(httpx_mock, portal):
    # Search and detail read the "all" collection (an app found by search answered 404 in
    # "dataset", live 2026-12-23); include_all=False goes to "dataset".
    domain = constants.PORTALS[portal].domain
    httpx_mock.add_response(
        url=f"https://{domain}/api/search/v1/collections/dataset/items?limit=10&startindex=1",
        json={"features": [], "numberMatched": 25},
    )
    assert (await client.search_datasets(portal, include_all=False)).total_count == 25


async def test_nl_wildfire_attributes_are_returned_as_published(httpx_mock):
    url = f"{_NL_SERVICES}/FFA_Wildfire/FeatureServer"
    httpx_mock.add_response(
        url=f"{_NL_ITEMS}/{_NL_WILDFIRE}",
        json=_detail(_NL_WILDFIRE, "Feature Service", url),
    )
    record = {
        "attributes": {"FIREID": "2025-161", "LATITUDE": 53.6199, "LONGITUDE": 47.3924},
        "geometry": {"x": -5968939.2447999995, "y": 6006364.206500001},
    }
    httpx_mock.add_response(
        url=re.compile(re.escape(f"{url}/1/query") + r"\?.*"), json={"features": [record]}
    )
    result = await client.query_feature_layer(
        "nl_geohub", _NL_WILDFIRE, layer_index=1, return_geometry=True
    )
    assert result.rows == [{**record["attributes"], "_geometry": record["geometry"]}]


@pytest.mark.parametrize("item_id", [_NL_PROTECTED, f"{_NL_PROTECTED}_0"])
async def test_an_item_whose_terms_forbid_copies_has_no_rows(item_id):
    # No upstream call is mocked, so a request would fail the test.
    with pytest.raises(InvalidInput, match="third party"):
        await client.query_feature_layer("nl_geohub", item_id)
    with pytest.raises(InvalidInput, match="à un tiers"):
        await client.query_feature_layer("nl_geohub", item_id, lang="fr")


def test_nl_notes_name_the_licence_the_exceptions_and_the_longitudes():
    for lang, no_open, sign in (
        ("en", "do not treat", "minus sign"),
        ("fr", "ne les considérez pas", "signe moins"),
    ):
        notes = {p.portal: p.note or "" for p in client.list_portals(lang).portals}
        assert "page-id=licence" in notes["nl_geohub"] and "page-id=licence" in notes["nl_water"]
        assert no_open in notes["nl_geohub"] and sign in notes["nl_geohub"]
