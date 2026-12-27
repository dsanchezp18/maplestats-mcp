"""Error mapping shared by the portal-family helpers (CKAN, Socrata, Opendatasoft, ArcGIS Hub).

The four helpers used to keep their own status mapping and their own copy of the
French network-error text. A 429 that outlasted the retries was InvalidInput
("rejected the request") in three of them and UpstreamUnavailable in ArcGIS and
WFS; each now follows the same rule (shared/upstream_text.is_unavailable_status)
and takes its network-error wording from upstream_text.network_error.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from maplestats_mcp.shared import arcgis, ckan, opendatasoft, socrata
from maplestats_mcp.shared.errors import (
    InvalidInput,
    UpstreamError,
    UpstreamUnavailable,
)

_CKAN = ckan.CkanConfig(
    source="ckan-test",
    base_url="https://example.invalid/api/3/action/",
    rate_limit_per_second=100.0,
    rate_limit_capacity=100.0,
)
_SOCRATA = socrata.SocrataConfig(
    source="socrata-test",
    domain="data.example.invalid",
    rate_limit_per_second=100.0,
    rate_limit_capacity=100.0,
)
_ODS = opendatasoft.OpendatasoftConfig(
    source="ods-test",
    domain="data.example.invalid",
    rate_limit_per_second=100.0,
    rate_limit_capacity=100.0,
)
_ARCGIS = arcgis.ArcGISHubConfig(
    source="arcgis-test",
    domain="hub.example.invalid",
    rate_limit_per_second=100.0,
    rate_limit_capacity=100.0,
)

Call = Callable[[str], Awaitable[Any]]


async def _ckan(lang: str) -> Any:
    return await ckan.action(_CKAN, "package_search", lang=lang)


async def _socrata(lang: str) -> Any:
    return await socrata.catalog_search(_SOCRATA, query="x", lang=lang)


async def _ods(lang: str) -> Any:
    return await opendatasoft.search_datasets(_ODS, query="x", lang=lang)


async def _arcgis(lang: str) -> Any:
    return await arcgis.search_items(_ARCGIS, query="x", lang=lang)


PORTALS = [
    pytest.param(_ckan, id="ckan"),
    pytest.param(_socrata, id="socrata"),
    pytest.param(_ods, id="opendatasoft"),
    pytest.param(_arcgis, id="arcgis"),
]


@pytest.mark.parametrize("call", PORTALS)
async def test_5xx_stays_upstream_error(httpx_mock, call: Call):
    # Same as ArcGIS Hub and WFS before this change: only a 429 and a 4xx that names
    # the server's own pool failing are read as "unavailable".
    httpx_mock.add_response(status_code=500, json={"message": "boom"}, is_reusable=True)
    with pytest.raises(UpstreamError, match="HTTP 500") as caught:
        await call("en")
    assert not isinstance(caught.value, UpstreamUnavailable)


_REST_URL = "https://services.example.com/arcgis/rest/services/Parks/FeatureServer"


@pytest.mark.parametrize(
    "service_url",
    [
        "http://services.example.com/arcgis/rest/services/Parks/FeatureServer",
        "https:///arcgis/rest/services/Parks/FeatureServer",
        "https://user:secret@services.example.com/arcgis/rest/services/Parks/FeatureServer",
        "https://localhost/arcgis/rest/services/Parks/FeatureServer",
        "https://gis.localhost/arcgis/rest/services/Parks/FeatureServer",
        "https://127.0.0.1/arcgis/rest/services/Parks/FeatureServer",
        "https://[::1]/arcgis/rest/services/Parks/FeatureServer",
        "https://evil.example.com/other?next=/rest/services/",
        "https://evil.example.com/other#/rest/services/",
        "https://services.example.com:notaport/arcgis/rest/services/Parks/FeatureServer",
    ],
    ids=[
        "http",
        "no-host",
        "credentials",
        "localhost",
        "dot-localhost",
        "ipv4",
        "ipv6",
        "marker-in-query",
        "marker-in-fragment",
        "bad-port",
    ],
)
async def test_service_url_guard_rejects_before_any_request(httpx_mock, service_url: str):
    with pytest.raises(InvalidInput, match="public host"):
        await arcgis.get_service_info(_ARCGIS, service_url)
    with pytest.raises(InvalidInput, match="hôte public"):
        await arcgis.query_layer(_ARCGIS, service_url, 0, lang="fr")
    assert httpx_mock.get_requests() == []


async def test_service_url_guard_accepts_a_public_https_rest_endpoint(httpx_mock):
    httpx_mock.add_response(url=f"{_REST_URL}?f=json", json={"layers": []})
    body = await arcgis.get_service_info(_ARCGIS, _REST_URL)
    assert body == {"layers": []}
